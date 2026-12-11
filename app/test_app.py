"""Offline tests for the web service: fake GitHub, fake models.

    PowerShell: $env:LLM_MODEL="test-model"; python -m unittest app.test_app -v
"""

import logging
import os
import unittest
import warnings
from unittest import mock

import httpx
from fastapi.testclient import TestClient

from pr_previewer_agents.agent import REVIEWERS
from pr_previewer_agents.test_parallel_review import EMPTY_REPORT, CallTracker, StubModel, quota_error

from .github import FetchError, parse_pr_url, prepare_diff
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
        self.assertEqual(len(self.requests), 1)  # the diff is fetched once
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


if __name__ == "__main__":
    unittest.main()
