"""Offline checks for the system evaluation (stub model, no LLM calls).

    PowerShell: $env:LLM_MODEL="test-model"; python -m unittest evals.test_system_eval -v
"""

import json
import logging
import re
import tempfile
import unittest
import warnings
from pathlib import Path

from google.adk.models.llm_response import LlmResponse
from google.genai import types

from pr_previewer_agents.agent import REVIEWERS
from pr_previewer_agents.diff_format import number_diff_lines
from pr_previewer_agents.test_parallel_review import EMPTY_REPORT, CallTracker, StubModel, quota_error

from . import cases_holdout
from .run_system_eval import review_case
from .system_labels import BORDERLINE, CROSS_LABELS
from .system_report import (
    CASES,
    duplicate_false_positives,
    extra_labels,
    scope_of,
    score_review,
    system_metrics,
    system_report,
)


class UsageStub(StubModel):
    async def generate_content_async(self, llm_request, stream=False):
        async for response in super().generate_content_async(llm_request, stream):
            yield LlmResponse(
                content=response.content,
                turn_complete=True,
                usage_metadata=types.GenerateContentResponseUsageMetadata(
                    prompt_token_count=10, candidates_token_count=2, total_token_count=12
                ),
            )


def reply(category: str, line: int, file: str) -> str:
    return json.dumps({"findings": [{
        "file": file, "start_line": line, "end_line": line, "evidence": "x", "severity": "high",
        "confidence": "high", "title": f"{category} finding", "explanation": "e", "suggestion": "s",
        "category": category,
    }]})


class CrossLabelTests(unittest.TestCase):
    def test_labels_point_at_added_lines_and_never_repeat_the_cases_own_scope(self):
        for table in (CROSS_LABELS, BORDERLINE):
            for case_id in table:
                suite, case = CASES[case_id]
                added = {int(n) for n in re.findall(r"^\s*(\d+) \|\+", number_diff_lines(case.diff), re.M)}
                for label in extra_labels(case, table):
                    with self.subTest(case=case_id, label=label):
                        for line in range(label.start_line, label.end_line + 1):
                            self.assertIn(line, added)
                        scope = scope_of(label)  # all categories belong to one enum
                        if table is CROSS_LABELS:
                            self.assertNotEqual(scope, suite)


class HoldoutTests(unittest.TestCase):
    def test_held_out_labels_point_at_added_lines_with_valid_categories(self):
        ids = [case.id for case in cases_holdout.CASES]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertGreaterEqual(sum(case.is_clean for case in cases_holdout.CASES), 5)
        for case in cases_holdout.CASES:
            added = {int(n) for n in re.findall(r"^\s*(\d+) \|\+", number_diff_lines(case.diff), re.M)}
            for label in case.labels():
                with self.subTest(case=case.id, label=label):
                    scope_of(label)  # raises for an unknown category
                    for line in range(label.start_line, label.end_line + 1):
                        self.assertIn(line, added)


class SystemRunTests(unittest.IsolatedAsyncioTestCase):
    async def run_case(self, case_id: str, *replies) -> dict:
        tracker = CallTracker()
        originals = [agent.model for agent in REVIEWERS]
        for agent, answer in zip(REVIEWERS, replies):
            agent.model = UsageStub(model="stub", reviewer=agent.name, tracker=tracker, reply=answer)
        self.addCleanup(lambda: [setattr(a, "model", m) for a, m in zip(REVIEWERS, originals)])
        logging.disable(logging.WARNING)
        self.addCleanup(logging.disable, logging.NOTSET)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            return await review_case(CASES[case_id][1])

    async def test_one_case_through_the_real_parallel_path_is_recorded_and_scored(self):
        path = "users/lookup.py"
        row = await self.run_case(
            "cq_trap_sql_injection_only",
            reply("sql_injection", 3, path), quota_error(), reply("naming", 3, path),
        )

        self.assertEqual({n: e["status"] for n, e in row["agents"].items()},
                         {"security": "ok", "performance": "error", "code_quality": "ok"})
        self.assertEqual([len(e["calls"]) for e in row["agents"].values()], [1, 1, 1])
        self.assertEqual(row["agents"]["security"]["calls"][0]["total_tokens"], 12)
        self.assertTrue(row["agents"]["performance"]["calls"][0]["failed"])
        self.assertGreater(row["wall_seconds"], 0)

        review = score_review(row, "run1", completed=True, judgments={})
        m = system_metrics([review])
        self.assertEqual((m["tp"], m["fp"], m["fn"]), (1, 1, 0))
        self.assertEqual([p["judgment"] for p in review["pairs"]], ["unjudged"])
        self.assertEqual(duplicate_false_positives(review), (0, 0))

        judged = score_review(row, "run1", completed=True, judgments={review["pairs"][0]["key"]: "same"})
        self.assertEqual(duplicate_false_positives(judged), (1, 1))
        self.assertEqual(system_metrics([judged])["tp"], 1)  # a duplicate adds no true positive

        # With only the existing labels this trap case expects nothing, so both are false positives.
        original = score_review(row, "run1", completed=False, judgments={})
        self.assertEqual((system_metrics([original])["tp"], system_metrics([original])["fp"]), (0, 2))

    async def test_the_scope_check_removes_a_sync_blocking_call_and_records_it(self):
        row = await self.run_case(
            "new_clean_health_check",
            EMPTY_REPORT, reply("blocking_call", 5, "ops/health.py"), EMPTY_REPORT,
        )
        performance = row["agents"]["performance"]
        self.assertEqual(performance["findings"], [])
        self.assertEqual(performance["suppressed"][0]["finding"]["category"], "blocking_call")

        review = score_review(row, "run1", completed=True, judgments={})
        self.assertEqual((review["suppressed"], review["suppressed_true"]), (1, 0))
        self.assertEqual(system_metrics([review])["fp"], 0)

    async def test_a_failed_agents_expected_issues_count_as_misses(self):
        row = await self.run_case("sec_trap_n_plus_one_only", EMPTY_REPORT, quota_error(), EMPTY_REPORT)
        review = score_review(row, "run1", completed=True, judgments={})

        self.assertEqual(system_metrics([review])["fn"], 1)
        self.assertEqual(system_metrics([review], completed_runs_only=True)["fn"], 0)

        data = {
            "started_at": "t", "model": "stub", "cases_planned": 1, "stopped_on_quota": True,
            "configuration": {"git_commit": "abc", "instruction_sha256": {}}, "cases": [row],
        }
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "system-test.json"
            file.write_text(json.dumps(data), encoding="utf-8")
            text = system_report([file])
        self.assertIn("quota_exhausted x1", text)
        self.assertIn("MISS `sec_trap_n_plus_one_only`", text)


if __name__ == "__main__":
    unittest.main()
