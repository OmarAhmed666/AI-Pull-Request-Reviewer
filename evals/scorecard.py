"""Case-level scorecard, the way the reference project (Ahmed3280/PR_Reviewer) measures.

Usage (from the repository root), no LLM calls:
    python -m evals.scorecard evals/results/<run_evals file>.json \
        [--system evals/results/system-A.json evals/results/system-B.json]

The method, and how it differs from evals.scoring:
  - each agent is judged only on its own cases;
  - a case counts once: a planted case is "caught" if the agent reports at least
    one finding of an accepted category (line numbers are not checked);
  - a false positive is a clean case with any finding; extra or wrong findings on
    a planted case are not counted at all;
  - precision = caught / (caught + clean cases flagged).
The reference finds "caught" by keywords in free text; our agents return
structured findings, so the category is used instead.

It is a lenient measure. Always read it next to the strict one, which this
report prints for the same answers.
"""

import argparse
import json
from pathlib import Path
from types import SimpleNamespace

from .run_evals import SUITES
from .scoring import Counts, metrics, score_case

REPORT = Path(__file__).with_name("reports") / "scorecard.md"


def case_level(agent: str, rows: list[dict]) -> dict:
    """Count caught, missed and flagged-clean cases for one agent's own run."""
    cases = {case.id: case for case in SUITES[agent]}
    caught = missed = flagged = clean = 0
    for row in rows:
        case = cases[row["id"]]
        findings = row.get("findings", [])  # a failed call has none: a planted case is then missed
        if case.is_clean:
            clean += 1
            flagged += bool(findings)
            continue
        accepted = {category for label in case.labels() for category in label.categories}
        if any(f["category"] in accepted for f in findings):
            caught += 1
        else:
            missed += 1
    return {"caught": caught, "missed": missed, "flagged": flagged, "clean": clean}


def ratios(caught: int, missed: int, flagged: int, clean: int) -> dict:
    precision = caught / (caught + flagged) if caught + flagged else None
    recall = caught / (caught + missed) if caught + missed else None
    f1 = 2 * precision * recall / (precision + recall) if precision and recall else None
    return {"precision": precision, "recall": recall, "f1": f1, "fp_rate": flagged / clean if clean else None}


def percent(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.1%}"


def table(headers: list[str], rows: list[list]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    return "\n".join(lines + ["| " + " | ".join(str(c) for c in row) + " |" for row in rows])


def strict_own_cases(data: dict) -> Counts:
    total = Counts()
    for agent, result in data["agents"].items():
        cases = {case.id: case for case in SUITES[agent]}
        for row in result["cases"]:
            findings = [SimpleNamespace(**f) for f in row.get("findings", [])]
            total += score_case(findings, cases[row["id"]].labels(), check_lines=True)
    return total


def strict_system(paths: list[Path]) -> Counts:
    from .system_report import load_reviews, system_metrics

    m = system_metrics(load_reviews(paths, {}))
    return Counts(m["tp"], m["fp"], m["fn"])


def scorecard(path: Path, system: list[Path]) -> str:
    data = json.loads(path.read_text(encoding="utf-8"))
    rows, total = [], {"caught": 0, "missed": 0, "flagged": 0, "clean": 0}
    for agent, result in data["agents"].items():
        counts = case_level(agent, result["cases"])
        for key in total:
            total[key] += counts[key]
        r = ratios(**counts)
        rows.append([agent, len(result["cases"]), counts["caught"], counts["missed"],
                     f"{counts['flagged']} / {counts['clean']}",
                     percent(r["precision"]), percent(r["recall"]), percent(r["f1"])])
    overall = ratios(**total)
    rows.append(["**overall**", sum(len(a["cases"]) for a in data["agents"].values()), total["caught"],
                 total["missed"], f"{total['flagged']} / {total['clean']}",
                 percent(overall["precision"]), percent(overall["recall"]), percent(overall["f1"])])

    def strict_row(label: str, counts: Counts) -> list:
        m = metrics(counts, 0, 0)
        return [label, percent(m["precision"]), percent(m["recall"]), percent(m["f1"])]

    rulers = [
        ["1. Reference method (table above)", percent(overall["precision"]),
         percent(overall["recall"]), percent(overall["f1"])],
        strict_row("2. Strict, each agent on its own cases", strict_own_cases(data)),
    ]
    if system:
        rulers.append(strict_row("3. Strict, all agents on every case", strict_system(system)))

    return f"""# Scorecard (reference method)

Source: `{path.name}`, model `{data['model']}`, {data['llm_calls']} LLM calls.

{table(["Agent", "Cases", "Caught", "Missed", "Clean cases flagged", "Precision", "Recall", "F1"], rows)}

Overall false-positive rate: {percent(overall['fp_rate'])} of clean cases.

## The same agents, three ways of measuring

{table(["Measure", "Precision", "Recall", "F1"], rulers)}

- **Reference method:** one point per case. Extra or wrong comments on a case with a planted bug are free.
- **Strict, own cases:** every comment is checked (file, line, category); each wrong or repeated one counts.
- **Strict, whole system:** the same check, with all three agents reviewing every case, as on a real pull request.

The lower rows are not a worse reviewer. They count mistakes the first row cannot see.
"""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("individual", type=Path, help="a run_evals result file")
    parser.add_argument("--system", nargs="+", type=Path, default=[], help="system-*.json result files")
    args = parser.parse_args()
    text = scorecard(args.individual, args.system)
    REPORT.parent.mkdir(exist_ok=True)
    REPORT.write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
