"""Offline tests for the web service: fake GitHub, fake models.

    PowerShell: $env:LLM_MODEL="test-model"; python -m unittest app.test_app -v
"""

import asyncio
import logging
import os
import unittest
import warnings
from unittest import mock

import httpx
from fastapi.testclient import TestClient

from pr_previewer_agents.agent import REVIEWERS
from pr_previewer_agents.static_analysis import python_files_in_diff
from pr_previewer_agents.test_parallel_review import EMPTY_REPORT, CallTracker, StubModel, quota_error

from .github import FetchError, fetch_sources, parse_pr_url, prepare_diff
from .limits import HOUR, LimitExceeded, UsageLimiter, visitor_id
from .main import app, http_client

PR = "https://github.com/octo/demo/pull/7"


def section(path: str, body: str = "+x = 1\n") -> str:
    return f"diff --git a/{path} b/{path}\n--- a/{path}\n+++ b/{path}\n@@ -0,0 +1 @@\n{body}"


class UrlAndDiffTests(unittest.TestCase):
    def test_only_public_github_pull_request_links_are_accepted(self):
        self.assertEqual(parse_pr_url(f"  {PR}/files?w=1 ").url, PR)
        for bad in (
            "http://github.com/o/r/pull/1", "https://gitlab.com/o/r/pull/1", "https://github.com.evil.com/o/r/pull/1",
            "https://github.com@evil.com/o/r/pull/1", "https://github.com/o/../pull/1", "https://github.com/o/r/pull/0",
            "https://github.com/o/r/issues/1", "file:///etc/passwd",
        ):
            with self.subTest(url=bad), self.assertRaises(FetchError):
                parse_pr_url(bad)

    def test_lock_generated_and_binary_files_are_skipped(self):
        diff = (section("app.py") + section("package-lock.json") + section("static/x.min.js")
                + section("dist/out.js") + "diff --git a/logo.png b/logo.png\nBinary files a/logo.png and b/logo.png differ\n")
        prepared = prepare_diff(diff)
        self.assertEqual(prepared.files, ["app.py"])
        self.assertEqual(prepared.skipped, ["package-lock.json", "static/x.min.js", "dist/out.js", "logo.png"])
        self.assertFalse(prepared.truncated)

    def test_the_size_cap_keeps_whole_files_and_says_what_was_left_out(self):
        small, big = section("a.py"), section("b.py", "+y = 2\n" * 100)
        prepared = prepare_diff(small + big + section("c.py"), cap=len(small) * 2 + 10)
        self.assertEqual((prepared.files, prepared.left_out, prepared.truncated), (["a.py", "c.py"], ["b.py"], True))
        huge = prepare_diff(big, cap=120)  # one file larger than the cap: its beginning is reviewed
        self.assertTrue(huge.truncated)
        self.assertLessEqual(len(huge.text), 120)
        self.assertTrue(huge.text.endswith("\n"))


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.requests: list[httpx.Request] = []
        self.diff = section("app.py")
        self.diff_status, self.diff_headers, self.private = 200, {}, False
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        warnings.simplefilter("ignore", DeprecationWarning)
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("GITHUB_TOKEN", None)
        for name in ("REVIEWS_PER_VISITOR_PER_HOUR", "REVIEWS_PER_DAY", "MAX_CONCURRENT_REVIEWS", "TRUSTED_PROXY_COUNT"):
            os.environ.pop(name, None)
        limits = mock.patch("app.main.limiter", UsageLimiter())  # every test starts with empty counters
        limits.start()
        self.addCleanup(limits.stop)

        def github(request: httpx.Request) -> httpx.Response:
            self.requests.append(request)
            if "/pulls/" in request.url.path:
                return httpx.Response(self.diff_status, text=self.diff, headers=self.diff_headers)
            return httpx.Response(200, json={"private": self.private})

        async def fake_client():
            async with httpx.AsyncClient(transport=httpx.MockTransport(github)) as client:
                yield client

        app.dependency_overrides[http_client] = fake_client
        self.addCleanup(app.dependency_overrides.clear)
        self.web = TestClient(app)
        self.tracker = self.use_stubs(EMPTY_REPORT, EMPTY_REPORT, EMPTY_REPORT)

    def use_stubs(self, *replies) -> CallTracker:
        tracker = CallTracker()
        originals = [agent.model for agent in REVIEWERS]
        for agent, reply in zip(REVIEWERS, replies):
            agent.model = StubModel(model="stub", reviewer=agent.name, tracker=tracker, reply=reply)
        self.addCleanup(lambda: [setattr(a, "model", m) for a, m in zip(REVIEWERS, originals)])
        return tracker

    def post(self, url=PR):
        return self.web.post("/api/review", json={"pr_url": url})

    def test_health_and_page_with_security_headers(self):
        self.assertEqual(self.web.get("/health").json(), {"status": "ok"})
        page = self.web.get("/")
        self.assertIn("AI Pull Request Reviewer", page.text)
        self.assertIn("default-src 'self'", page.headers["content-security-policy"])
        for name in ("app.js", "style.css"):
            self.assertEqual(self.web.get(f"/static/{name}").status_code, 200)
        self.assertNotIn("innerHTML =", self.web.get("/static/app.js").text)

    def test_a_review_returns_three_independent_entries_and_shows_quota_errors(self):
        tracker = self.use_stubs(EMPTY_REPORT, quota_error(), EMPTY_REPORT)
        data = self.post().json()

        self.assertEqual(len(tracker.calls), 3)  # one call each, the 429 is not retried
        self.assertEqual((data["pr"]["repo"], data["reviewed_files"], data["truncated"]), ("octo/demo", ["app.py"], False))
        self.assertEqual([data[k]["status"] for k in ("security", "performance", "code_quality")], ["ok", "error", "ok"])
        self.assertEqual(data["performance"]["error"]["code"], "quota_exhausted")
        self.assertNotIn("score", data)
        diffs = [r for r in self.requests if r.headers["accept"].endswith("diff")]
        self.assertEqual(len(diffs), 1)  # the diff is fetched once
        self.assertNotIn("authorization", self.requests[0].headers)

    def test_nothing_reviewable_spends_no_quota(self):
        self.diff = section("yarn.lock")
        response = self.post()
        self.assertEqual(response.status_code, 422)
        self.assertEqual(self.tracker.calls, [])

    def test_errors_are_explained(self):
        self.assertEqual(self.post("https://example.com/x").status_code, 400)
        self.assertEqual(self.requests, [])
        self.diff_status = 404
        self.assertEqual(self.post().status_code, 404)
        self.diff_status, self.diff_headers = 403, {"x-ratelimit-remaining": "0"}
        self.assertEqual(self.post().status_code, 503)
        self.assertEqual(self.tracker.calls, [])

    def test_a_server_token_never_exposes_a_private_repository(self):
        os.environ["GITHUB_TOKEN"] = "server-token"
        self.private = True
        self.assertEqual(self.post().status_code, 404)
        self.assertFalse([r for r in self.requests if "/pulls/" in r.url.path])
        self.assertEqual(self.tracker.calls, [])

    def test_a_visitor_over_the_limit_gets_a_clear_429_and_no_model_call(self):
        os.environ["REVIEWS_PER_VISITOR_PER_HOUR"] = "1"
        # Requests that never reach the model do not use up the allowance.
        self.assertEqual(self.post("https://example.com/x").status_code, 400)
        self.diff = section("yarn.lock")
        self.assertEqual(self.post().status_code, 422)
        self.diff = section("app.py")

        self.assertEqual(self.post().status_code, 200)
        self.assertEqual(len(self.tracker.calls), 3)
        second = self.post()
        self.assertEqual(second.status_code, 429)
        self.assertIn("1 reviews per hour", second.json()["detail"])
        self.assertGreaterEqual(int(second.headers["retry-after"]), 1)
        self.assertEqual(len(self.tracker.calls), 3)  # the refused review made no model call

    def test_the_daily_limit_applies_to_everyone(self):
        os.environ["REVIEWS_PER_DAY"] = "2"
        os.environ["TRUSTED_PROXY_COUNT"] = "1"
        for visitor in ("1.1.1.1", "2.2.2.2"):
            self.assertEqual(self.web.post("/api/review", json={"pr_url": PR}, headers={"x-forwarded-for": visitor}).status_code, 200)
        third = self.web.post("/api/review", json={"pr_url": PR}, headers={"x-forwarded-for": "3.3.3.3"})
        self.assertEqual(third.status_code, 429)
        self.assertIn("daily review limit", third.json()["detail"])
        self.assertEqual(len(self.tracker.calls), 6)


class FullFileTests(unittest.TestCase):
    FULL = "async def f():\n    a = 1\n    time.sleep(a)\n"
    DIFF = "diff --git a/m.py b/m.py\n--- a/m.py\n+++ b/m.py\n@@ -3 +3 @@\n-    pass\n+    time.sleep(a)\n"

    def test_the_full_file_completes_the_view_only_when_it_matches_the_diff(self):
        view, = python_files_in_diff(self.DIFF, {"m.py": self.FULL})
        self.assertEqual((len(view.lines), view.added), (3, {3}))
        stale, = python_files_in_diff(self.DIFF, {"m.py": "something = 'else'\n"})
        self.assertEqual(list(stale.lines), [3])

    def test_files_come_from_the_head_commit_and_failures_are_left_out(self):
        seen = []

        def github(request):
            seen.append(request)
            if request.url.host == "api.github.com":
                head = {"sha": "abc", "repo": {"full_name": "fork/demo", "private": False}}
                return httpx.Response(200, json={"head": head})
            return httpx.Response(200 if request.url.path.endswith("/m.py") else 404, text=self.FULL)

        async def run():
            async with httpx.AsyncClient(transport=httpx.MockTransport(github)) as client:
                return await fetch_sources(client, parse_pr_url(PR), ["m.py", "gone.py", "../x.py", "a.js"])

        with mock.patch.dict(os.environ, {"GITHUB_TOKEN": "server-token"}):
            self.assertEqual(asyncio.run(run()), {"m.py": self.FULL})
        self.assertEqual(len(seen), 3)
        self.assertIn("https://raw.githubusercontent.com/fork/demo/abc/m.py", [str(r.url) for r in seen])
        self.assertFalse([r for r in seen[1:] if "authorization" in r.headers])


class LimiterTests(unittest.TestCase):
    def setUp(self):
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        for name in ("REVIEWS_PER_VISITOR_PER_HOUR", "REVIEWS_PER_DAY", "MAX_CONCURRENT_REVIEWS", "TRUSTED_PROXY_COUNT"):
            os.environ.pop(name, None)
        self.now = 1000.0
        self.limiter = UsageLimiter(clock=lambda: self.now)

    def use(self, visitor):
        with self.limiter.reserve(visitor):
            pass

    def test_five_reviews_an_hour_per_visitor_then_the_wait_is_explained(self):
        for _ in range(5):
            self.use("a")
        with self.assertRaises(LimitExceeded) as caught:
            self.use("a")
        self.assertEqual(caught.exception.retry_after, HOUR)
        self.assertIn("5 reviews per hour", caught.exception.message)
        self.use("b")  # another visitor is not affected
        self.now += HOUR
        self.use("a")  # the hour has passed

    def test_a_refused_request_is_not_counted(self):
        os.environ["REVIEWS_PER_VISITOR_PER_HOUR"] = "1"
        os.environ["REVIEWS_PER_DAY"] = "2"
        self.use("a")
        for _ in range(10):
            with self.assertRaises(LimitExceeded):
                self.use("a")
        self.use("b")  # the daily count is still 1 after the refusals, so one more fits

    def test_the_daily_limit_covers_all_visitors_and_frees_after_a_day(self):
        os.environ["REVIEWS_PER_DAY"] = "3"
        for visitor in ("a", "b", "c"):
            self.use(visitor)
        with self.assertRaises(LimitExceeded) as caught:
            self.use("d")
        self.assertEqual(caught.exception.retry_after, 24 * HOUR)
        self.now += 24 * HOUR
        self.use("d")

    def test_only_two_reviews_run_at_once_and_a_slot_is_freed_even_after_an_error(self):
        with self.limiter.reserve("a"), self.limiter.reserve("b"):
            with self.assertRaises(LimitExceeded) as caught:
                self.use("c")
            self.assertIn("still running", caught.exception.message)
        with self.assertRaises(RuntimeError), self.limiter.reserve("a"):
            raise RuntimeError("the review crashed")
        self.use("c")
        with self.limiter.reserve("d"), self.limiter.reserve("e"):  # both slots free again
            pass

    def test_invalid_settings_fall_back_to_the_defaults(self):
        os.environ["REVIEWS_PER_VISITOR_PER_HOUR"] = "many"
        os.environ["REVIEWS_PER_DAY"] = "-4"
        for _ in range(5):
            self.use("a")
        with self.assertRaises(LimitExceeded):
            self.use("a")

    def test_the_visitor_address_ignores_what_the_visitor_wrote_in_the_proxy_header(self):
        from types import SimpleNamespace

        def request(header=None):
            return SimpleNamespace(client=SimpleNamespace(host="10.0.0.1"), headers={"x-forwarded-for": header} if header else {})

        self.assertEqual(visitor_id(request("1.1.1.1, 2.2.2.2")), "10.0.0.1")  # no proxy trusted by default
        os.environ["TRUSTED_PROXY_COUNT"] = "1"
        # the visitor sent "9.9.9.9"; the proxy appended the address it really saw
        self.assertEqual(visitor_id(request("9.9.9.9, 2.2.2.2")), "2.2.2.2")
        os.environ["TRUSTED_PROXY_COUNT"] = "2"
        self.assertEqual(visitor_id(request("1.1.1.1, 2.2.2.2")), "1.1.1.1")
        os.environ["TRUSTED_PROXY_COUNT"] = "3"
        self.assertEqual(visitor_id(request("1.1.1.1, 2.2.2.2")), "10.0.0.1")  # header too short: fall back
        self.assertEqual(visitor_id(request()), "10.0.0.1")


if __name__ == "__main__":
    unittest.main()
