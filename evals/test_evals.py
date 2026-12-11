"""Offline checks for the eval dataset and scoring (no LLM calls).

    PowerShell: $env:LLM_MODEL="test-model"; python -m unittest evals.test_evals -v
"""

import re
import unittest
from types import SimpleNamespace

from pr_previewer_agents.diff_format import number_diff_lines
from pr_previewer_agents.schemas import (
    CodeQualityCategory,
    PerformanceCategory,
    SecurityCategory,
    SecurityFinding,
)

from .dataset import Label
from .run_evals import SUITES
from .scorecard import case_level, ratios
from .scoring import Counts, metrics, score_case

CATEGORY_ENUMS = {
    "security": SecurityCategory,
    "performance": PerformanceCategory,
    "code_quality": CodeQualityCategory,
}


def finding(category="sql_injection", start=10, end=None, file="app.py") -> SecurityFinding:
    return SecurityFinding(
        file=file, start_line=start, end_line=end, evidence="x", severity="high",
        confidence="high", title="t", explanation="e", suggestion="s", category=category,
    )


class DatasetTests(unittest.TestCase):
    def test_every_suite_has_planted_and_clean_cases_with_unique_ids(self):
        ids = [case.id for cases in SUITES.values() for case in cases]
        self.assertEqual(len(ids), len(set(ids)))
        for agent, cases in SUITES.items():
            with self.subTest(agent=agent):
                self.assertGreaterEqual(sum(not c.is_clean for c in cases), 5)
                self.assertGreaterEqual(sum(c.is_clean for c in cases), 3)

    def test_labels_use_valid_categories_and_point_at_added_numbered_lines(self):
        for agent, cases in SUITES.items():
            valid = {c.value for c in CATEGORY_ENUMS[agent]}
            for case in cases:
                with self.subTest(case=case.id):
                    numbered = number_diff_lines(case.diff)
                    added = {
                        int(m.group(1))
                        for m in re.finditer(r"^\s*(\d+) \|\+", numbered, flags=re.MULTILINE)
                    }
                    for label in case.labels():
                        self.assertEqual(label.file, case.path)
                        self.assertLessEqual(set(label.categories), valid)
                        for line in range(label.start_line, label.end_line + 1):
                            self.assertIn(line, added, f"line {line} is not an added line")

    def test_diff_numbers_match_the_new_file(self):
        for cases in SUITES.values():
            for case in cases:
                after_lines = case.after.splitlines()
                for m in re.finditer(r"^\s*(\d+) \|[+ ](.*)$", number_diff_lines(case.diff), flags=re.MULTILINE):
                    self.assertEqual(after_lines[int(m.group(1)) - 1], m.group(2), case.id)


class ScoringTests(unittest.TestCase):
    label = Label("app.py", 10, 12, ("sql_injection", "unsafe_input"))

    def test_match_needs_file_category_and_overlapping_lines(self):
        self.assertEqual(score_case([finding(start=11)], [self.label], check_lines=True), Counts(1, 0, 0))
        self.assertEqual(score_case([finding(start=13)], [self.label], check_lines=True), Counts(1, 0, 0))  # tolerance 1
        self.assertEqual(score_case([finding(start=20)], [self.label], check_lines=True), Counts(0, 1, 1))
        self.assertEqual(score_case([finding(category="unsafe_input")], [self.label], check_lines=True), Counts(1, 0, 0))
        self.assertEqual(score_case([finding(category="hardcoded_secret")], [self.label], check_lines=True), Counts(0, 1, 1))
        self.assertEqual(score_case([finding(file="b/app.py")], [self.label], check_lines=True), Counts(1, 0, 0))
        self.assertEqual(score_case([finding(file="other.py")], [self.label], check_lines=True), Counts(0, 1, 1))

    def test_missing_lines_fail_strict_but_pass_loose(self):
        self.assertEqual(score_case([finding(start=None)], [self.label], check_lines=True), Counts(0, 1, 1))
        self.assertEqual(score_case([finding(start=None)], [self.label], check_lines=False), Counts(1, 0, 0))

    def test_a_label_is_matched_once_and_duplicates_count_as_false_positives(self):
        self.assertEqual(score_case([finding(), finding()], [self.label], check_lines=True), Counts(1, 1, 0))
        self.assertEqual(score_case([finding()], [], check_lines=True), Counts(0, 1, 0))

    def test_matching_is_optimal_not_greedy(self):
        # The first finding fits both labels; a greedy first-fit gives it the first label
        # and leaves the second finding unmatched.
        labels = [Label("a.py", 2, 3, ("naming", "readability")), Label("a.py", 1, 4, ("naming",))]
        findings = [
            SimpleNamespace(file="a.py", start_line=2, end_line=2, category=category)
            for category in ("naming", "readability")
        ]
        self.assertEqual(score_case(findings, labels, check_lines=True), Counts(2, 0, 0))

    def test_case_level_scorecard_gives_one_point_per_case_and_ignores_extras(self):
        planted = next(c for c in SUITES["security"] if not c.is_clean)
        clean = next(c for c in SUITES["security"] if c.is_clean)
        right = {"category": planted.labels()[0].categories[0]}
        extra = {"category": "other_security"}
        rows = [{"id": planted.id, "findings": [right, extra, extra]}, {"id": clean.id, "findings": [extra, extra]}]
        counts = case_level("security", rows)
        self.assertEqual(counts, {"caught": 1, "missed": 0, "flagged": 1, "clean": 1})
        self.assertEqual(ratios(**counts)["precision"], 0.5)  # the two extra findings cost nothing

    def test_metrics(self):
        self.assertEqual(
            metrics(Counts(tp=3, fp=1, fn=1), clean_cases=4, clean_cases_flagged=1),
            {"tp": 3, "fp": 1, "fn": 1, "precision": 0.75, "recall": 0.75, "f1": 0.75,
             "false_discovery_rate": 0.25, "false_positive_rate": 0.25},
        )
        self.assertEqual(
            metrics(Counts(), clean_cases=0, clean_cases_flagged=0),
            {"tp": 0, "fp": 0, "fn": 0, "precision": None, "recall": None, "f1": None,
             "false_discovery_rate": None, "false_positive_rate": None},
        )
        self.assertEqual(metrics(Counts(tp=0, fp=2, fn=3), 1, 1)["f1"], 0.0)
        self.assertEqual(metrics(Counts(tp=7, fp=4, fn=0), 5, 4)["f1"], 0.778)  # 14 / 18 from counts


if __name__ == "__main__":
    unittest.main()
