"""Offline tests: the LLM is replaced by a stub, so no quota is used.

The package refuses to import without LLM_MODEL, so give it a placeholder:
    PowerShell: $env:LLM_MODEL="test-model"; python -m unittest pr_previewer_agents.test_parallel_review -v
"""

import asyncio
import logging
import os
import unittest
import warnings
from dataclasses import dataclass, field
from unittest import mock

from google.adk.models import BaseLlm, Gemini
from google.adk.models.llm_response import LlmResponse
from google.genai import errors, types
from pydantic import ValidationError

from pr_previewer_agents.agent import BranchGuard, describe_error, parallel_reviewers
from pr_previewer_agents.code_quality_agent import code_quality_agent
from pr_previewer_agents.diff_format import number_diff_lines
from pr_previewer_agents.execution import review_diff, review_diff_with_one_agent
from pr_previewer_agents.model_config import llm_model, llm_model_id
from pr_previewer_agents.performance_agent import performance_agent
from pr_previewer_agents.schemas import (
    AgentStatus,
    CodeQualityReport,
    ErrorCode,
    PerformanceReport,
    SecurityReport,
)
from pr_previewer_agents.security_agent import security_agent

REVIEWERS = [security_agent, performance_agent, code_quality_agent]
DIFF = "diff --git a/app.py b/app.py\n@@ -1 +1 @@\n-old()\n+new()\n"
EMPTY_REPORT = '{"findings": []}'
INVALID_REPORT = '{"findings": [{"title": "missing every other field"}]}'


def quota_error() -> errors.ClientError:
    return errors.ClientError(
        429, {"error": {"code": 429, "message": "Resource exhausted", "status": "RESOURCE_EXHAUSTED"}}
    )


@dataclass
class CallTracker:
    expected_calls: int = 3
    instructions: dict[str, str] = field(default_factory=dict)
    all_started: asyncio.Event = field(default_factory=asyncio.Event)
    calls: list[tuple[str, str]] = field(default_factory=list)


class StubModel(BaseLlm):
    """Fake LLM: waits until every expected reviewer has called it, then answers or raises."""

    reviewer: str
    tracker: CallTracker
    reply: str | Exception = EMPTY_REPORT

    async def generate_content_async(self, llm_request, stream=False):
        user_text = "\n".join(
            part.text or ""
            for content in llm_request.contents
            if content.role == "user"
            for part in content.parts
        )
        self.tracker.calls.append((self.reviewer, user_text))
        self.tracker.instructions[self.reviewer] = str(llm_request.config.system_instruction)
        if len(self.tracker.calls) == self.tracker.expected_calls:
            self.tracker.all_started.set()
        await asyncio.wait_for(self.tracker.all_started.wait(), timeout=3)
        if isinstance(self.reply, Exception):
            raise self.reply
        yield LlmResponse(
            content=types.Content(role="model", parts=[types.Part(text=self.reply)]),
            turn_complete=True,
        )


class ParallelReviewTests(unittest.IsolatedAsyncioTestCase):
    def use_stubs(self, *replies, expected_calls: int = 3) -> CallTracker:
        tracker = CallTracker(expected_calls=expected_calls)
        originals = [agent.model for agent in REVIEWERS]
        for agent, reply in zip(REVIEWERS, replies):
            agent.model = StubModel(model="stub", reviewer=agent.name, tracker=tracker, reply=reply)
        self.addCleanup(lambda: [setattr(a, "model", m) for a, m in zip(REVIEWERS, originals)])
        return tracker

    async def review(self):
        logging.disable(logging.WARNING)  # expected failure tracebacks would clutter the output
        self.addCleanup(logging.disable, logging.NOTSET)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            return await review_diff(DIFF)

    # --- schemas and wiring ---

    def test_scope_specific_report_schemas_validate_and_reject_other_scopes(self):
        shared_finding = {
            "file": "app.py",
            "start_line": 4,
            "end_line": 4,
            "evidence": "dangerous_call(user_input)",
            "severity": "medium",
            "confidence": "high",
            "title": "Example finding",
            "explanation": "The changed code introduces a concrete issue.",
            "suggestion": "Use a safer implementation.",
        }
        security = SecurityReport.model_validate(
            {"findings": [{**shared_finding, "category": "unsafe_input"}]}
        )
        performance = PerformanceReport.model_validate(
            {"findings": [{**shared_finding, "category": "io_in_loop"}]}
        )
        quality = CodeQualityReport.model_validate(
            {"findings": [{**shared_finding, "category": "maintainability"}]}
        )

        self.assertEqual(security.findings[0].category.value, "unsafe_input")
        self.assertEqual(performance.findings[0].category.value, "io_in_loop")
        self.assertEqual(quality.findings[0].category.value, "maintainability")
        for report_type in (SecurityReport, PerformanceReport, CodeQualityReport):
            self.assertEqual(report_type.model_validate({"findings": []}).findings, [])

        with self.assertRaises(ValidationError):
            SecurityReport.model_validate(
                {"findings": [{**shared_finding, "category": "io_in_loop"}]}
            )

    def test_each_reviewer_is_guarded_independent_and_has_its_own_schema_and_key(self):
        expected = [
            ("security_report", SecurityReport),
            ("performance_report", PerformanceReport),
            ("code_quality_report", CodeQualityReport),
        ]
        guards = parallel_reviewers.sub_agents
        self.assertTrue(all(isinstance(guard, BranchGuard) for guard in guards))
        self.assertEqual([guard.sub_agents for guard in guards], [[a] for a in REVIEWERS])
        for agent, (output_key, schema) in zip(REVIEWERS, expected):
            self.assertEqual(agent.output_key, output_key)
            self.assertIs(agent.output_schema, schema)
            self.assertEqual(agent.tools, [])
            self.assertEqual(agent.sub_agents, [])

    # --- parallel execution ---

    async def test_three_agents_run_in_parallel_and_collect_valid_reports(self):
        tracker = self.use_stubs(EMPTY_REPORT, EMPTY_REPORT, EMPTY_REPORT)

        results = await self.review()

        self.assertCountEqual([name for name, _ in tracker.calls], [a.name for a in REVIEWERS])
        self.assertEqual({received for _, received in tracker.calls}, {number_diff_lines(DIFF)})
        self.assertEqual(list(results), ["security", "performance", "code_quality"])
        for result, schema in zip(results.values(), (SecurityReport, PerformanceReport, CodeQualityReport)):
            self.assertEqual(result.status, AgentStatus.OK)
            self.assertIsInstance(result.report, schema)
            self.assertEqual(result.report.findings, [])
            self.assertIsNone(result.error)

    async def test_one_failing_agent_does_not_hide_the_others(self):
        self.use_stubs(quota_error(), INVALID_REPORT, EMPTY_REPORT)

        results = await self.review()

        security, performance, quality = results.values()
        self.assertEqual(security.status, AgentStatus.ERROR)
        self.assertEqual(security.error.code, ErrorCode.QUOTA_EXHAUSTED)
        self.assertIsNone(security.report)
        self.assertEqual(performance.status, AgentStatus.ERROR)
        self.assertEqual(performance.error.code, ErrorCode.INVALID_OUTPUT)
        self.assertEqual(quality.status, AgentStatus.OK)
        self.assertIsInstance(quality.report, CodeQualityReport)

    async def test_all_agents_failing_still_returns_three_entries(self):
        self.use_stubs(RuntimeError("boom"), RuntimeError("boom"), RuntimeError("boom"))

        results = await self.review()

        self.assertEqual(len(results), 3)
        for result in results.values():
            self.assertEqual(result.status, AgentStatus.ERROR)
            self.assertEqual(result.error.code, ErrorCode.INTERNAL_ERROR)
            self.assertIn("boom", result.error.message)

    async def test_one_agent_can_run_alone_for_evals(self):
        tracker = self.use_stubs(EMPTY_REPORT, quota_error(), EMPTY_REPORT, expected_calls=1)
        logging.disable(logging.WARNING)
        self.addCleanup(logging.disable, logging.NOTSET)

        security = await review_diff_with_one_agent("security", DIFF)
        performance = await review_diff_with_one_agent("performance", DIFF)

        self.assertEqual([name for name, _ in tracker.calls], ["SecurityReviewer", "PerformanceReviewer"])
        self.assertEqual(security.status, AgentStatus.OK)
        self.assertIsInstance(security.report, SecurityReport)
        self.assertEqual(performance.error.code, ErrorCode.QUOTA_EXHAUSTED)
        # The original reviewers stay attached to the parallel group.
        self.assertIs(security_agent.parent_agent, parallel_reviewers.sub_agents[0])

    async def test_static_hints_reach_only_performance_and_code_quality(self):
        tracker = self.use_stubs(EMPTY_REPORT, EMPTY_REPORT, EMPTY_REPORT)
        diff = (
            "diff --git a/jobs.py b/jobs.py\n--- /dev/null\n+++ b/jobs.py\n@@ -0,0 +1,5 @@\n"
            "+def run(job):\n+    try:\n+        job()\n+    except:\n+        pass\n"
        )
        await review_diff(diff)

        self.assertIn("jobs.py:4 [ruff E722]", tracker.instructions["CodeQualityReviewer"])
        self.assertIn("No tool hints on the added lines", tracker.instructions["PerformanceReviewer"])
        self.assertNotIn("STATIC ANALYSIS HINTS", tracker.instructions["SecurityReviewer"])

    # --- error mapping and model policy ---

    def test_quota_errors_are_told_apart_from_other_api_errors(self):
        server_error = errors.ServerError(
            503, {"error": {"code": 503, "message": "Overloaded", "status": "UNAVAILABLE"}}
        )
        self.assertEqual(describe_error(quota_error())["code"], "quota_exhausted")
        self.assertEqual(describe_error(server_error)["code"], "model_error")
        self.assertIn("503", describe_error(server_error)["message"])

    def test_llm_model_requires_an_explicit_pinned_id(self):
        with mock.patch("pr_previewer_agents.model_config.load_dotenv"):
            with mock.patch.dict(os.environ, {"LLM_MODEL": "  "}):
                with self.assertRaisesRegex(RuntimeError, "not set"):
                    llm_model_id()
            with mock.patch.dict(os.environ, {"LLM_MODEL": "gemini-flash-latest"}):
                with self.assertRaisesRegex(RuntimeError, "alias"):
                    llm_model_id()
            with mock.patch.dict(os.environ, {"LLM_MODEL": "some-pinned-model"}):
                self.assertEqual(llm_model_id(), "some-pinned-model")

    def test_model_retries_transient_errors_once_and_never_retries_429(self):
        with mock.patch("pr_previewer_agents.model_config.load_dotenv"):
            with mock.patch.dict(os.environ, {"LLM_MODEL": "some-pinned-model"}):
                model = llm_model()
        self.assertIsInstance(model, Gemini)
        self.assertEqual(model.model, "some-pinned-model")
        self.assertEqual(model.retry_options.attempts, 2)
        self.assertNotIn(429, model.retry_options.http_status_codes)
        self.assertIn(503, model.retry_options.http_status_codes)


class DiffNumberingTests(unittest.TestCase):
    def test_added_and_context_lines_get_new_file_numbers_and_removed_lines_none(self):
        diff = (
            "diff --git a/a.py b/a.py\n--- a/a.py\n+++ b/a.py\n"
            "@@ -4,3 +4,4 @@ def x():\n"
            " def greet(name):\n-    return 'Hello'\n+    return 'Hello ' + name\n+    # done\n\n"
            "@@ -20 +21 @@\n-old\n+new\n\\ No newline at end of file\n"
        )
        self.assertEqual(
            number_diff_lines(diff).splitlines()[3:],
            [
                "@@ -4,3 +4,4 @@ def x():",
                "    4 | def greet(name):",
                "      |-    return 'Hello'",
                "    5 |+    return 'Hello ' + name",
                "    6 |+    # done",
                "    7 |",
                "@@ -20 +21 @@",
                "      |-old",
                "   21 |+new",
                "\\ No newline at end of file",
            ],
        )

    def test_file_headers_are_never_numbered_even_after_a_hunk(self):
        diff = (
            "diff --git a/a.py b/a.py\n--- a/a.py\n+++ b/a.py\n@@ -1 +1 @@\n-x\n+y\n"
            "--- a/b.py\n+++ b/b.py\n@@ -0,0 +1,2 @@\n+--- looks like a header\n++++ also code\n"
        )
        lines = number_diff_lines(diff).splitlines()
        self.assertIn("--- a/b.py", lines)
        self.assertIn("+++ b/b.py", lines)
        self.assertIn("    1 |+--- looks like a header", lines)
        self.assertIn("    2 |++++ also code", lines)


class StaticAnalysisTests(unittest.TestCase):
    def test_only_added_lines_of_python_files_get_hints_with_real_line_numbers(self):
        from pr_previewer_agents.static_analysis import python_files_in_diff, static_hints

        diff = (
            "diff --git a/svc.py b/svc.py\n--- a/svc.py\n+++ b/svc.py\n@@ -10,4 +10,7 @@\n"
            " def load(path):\n"
            "     unused_before = 1\n"
            "+    unused_new = 2\n"
            "     try:\n"
            "         return open(path).read()\n"
            "+    except:\n"
            "+        return None\n"
            "diff --git a/README.md b/README.md\n--- a/README.md\n+++ b/README.md\n@@ -1 +1 @@\n-a\n+b\n"
        )
        [view] = python_files_in_diff(diff)
        self.assertEqual((view.path, sorted(view.added)), ("svc.py", [12, 15, 16]))

        quality = static_hints(diff)["code_quality_static_analysis"]
        self.assertIn("svc.py:12 [ruff F841]", quality)
        self.assertIn("svc.py:15 [ruff E722]", quality)
        self.assertEqual(quality.count("svc.py:15"), 1)
        self.assertNotIn("unused_before", quality)  # unchanged line: no hint

    def test_unparseable_fragment_is_skipped_with_a_note(self):
        from pr_previewer_agents.static_analysis import static_hints

        diff = (
            "diff --git a/x.py b/x.py\n--- a/x.py\n+++ b/x.py\n@@ -40,2 +40,3 @@\n"
            "         if ok:\n+            go()\n             stop()\n"
        )
        self.assertIn("x.py: skipped", static_hints(diff)["performance_static_analysis"])


class ScopeCheckTests(unittest.TestCase):
    def finding(self, category="blocking_call", line=3):
        return PerformanceReport.model_validate({"findings": [{
            "file": "jobs.py", "start_line": line, "end_line": line, "evidence": "x", "severity": "high",
            "confidence": "high", "title": "t", "explanation": "e", "suggestion": "s", "category": category,
        }]}).findings

    def new_file(self, *lines):
        body = "".join(f"+{line}\n" for line in lines)
        return f"diff --git a/jobs.py b/jobs.py\n--- /dev/null\n+++ b/jobs.py\n@@ -0,0 +1,{len(lines)} @@\n{body}"

    def test_blocking_call_is_removed_only_when_the_code_is_certainly_not_async(self):
        from pr_previewer_agents.scope_check import split_out_of_scope

        sync = self.new_file("import time", "def wait():", "    time.sleep(1)")
        asynchronous = self.new_file("import time", "async def wait():", "    time.sleep(1)")
        # The enclosing header is not in the diff: line 41 might be inside an unseen async function.
        partial = (
            "diff --git a/jobs.py b/jobs.py\n--- a/jobs.py\n+++ b/jobs.py\n"
            "@@ -1,2 +1,2 @@\n def first():\n     pass\n@@ -41,1 +41,1 @@\n-    old()\n+    time.sleep(1)\n"
        )

        kept, removed = split_out_of_scope("performance", self.finding(), sync)
        self.assertEqual((len(kept), len(removed)), (0, 1))
        for diff, line in ((asynchronous, 3), (partial, 41)):
            kept, removed = split_out_of_scope("performance", self.finding(line=line), diff)
            self.assertEqual((len(kept), len(removed)), (1, 0))
        # Other categories and other reviewers are never touched.
        self.assertEqual(len(split_out_of_scope("performance", self.finding("io_in_loop"), sync)[0]), 1)
        self.assertEqual(len(split_out_of_scope("security", self.finding(), sync)[0]), 1)


class SkillTests(unittest.TestCase):
    def test_each_reviewer_instruction_contains_its_preloaded_skill(self):
        from pr_previewer_agents.skills_loader import skill_instructions

        for agent, skill in (
            (security_agent, "security-review"),
            (performance_agent, "complexity-analysis"),
            (code_quality_agent, "clean-code"),
        ):
            with self.subTest(skill=skill):
                text = skill_instructions(skill)
                self.assertIn("MUST NOT FLAG", text)
                self.assertIn("CALIBRATION EXAMPLES", text)  # references/ are included
                self.assertIn(text, agent.instruction)
                self.assertEqual(agent.tools, [])  # preloaded, no load_skill tool call


if __name__ == "__main__":
    unittest.main()
