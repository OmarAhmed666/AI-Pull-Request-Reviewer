"""Run each reviewer alone on its labeled cases and report precision, recall, F1, FP rate.

Usage (from the repository root, with pr_previewer_agents/.env configured):
    python -m evals.run_evals                      # all three agents (30 LLM calls)
    python -m evals.run_evals security --delay 8   # one agent, slower pacing
    python -m evals.run_evals --case sec_sql_fstring
    python -m evals.run_evals --rescore evals/results/<file>.json   # 0 LLM calls

One LLM call per case (each reviewer runs alone, not the 3-agent review).
The run stops at the first 429 and saves what it has: free quota is never retried.
--rescore re-scores saved findings against the current labels, e.g. after a label fix.
"""

import argparse
import asyncio
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from pr_previewer_agents.execution import review_diff_with_one_agent
from pr_previewer_agents.model_config import llm_model_id
from pr_previewer_agents.schemas import ErrorCode

from . import cases_code_quality, cases_performance, cases_security
from .dataset import EvalCase
from .scoring import Counts, metrics, score_case

SUITES: dict[str, list[EvalCase]] = {
    "security": cases_security.CASES,
    "performance": cases_performance.CASES,
    "code_quality": cases_code_quality.CASES,
}
RESULTS_DIR = Path(__file__).with_name("results")


async def run(agents: list[str], case_id: str | None, delay: float) -> dict:
    """Call the model once per case and record raw findings or errors (no scoring)."""
    report: dict = {
        "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "model": llm_model_id(),
        "llm_calls": 0,
        "stopped_on_quota": False,
        "agents": {},
    }
    for agent in agents:
        cases = [c for c in SUITES[agent] if case_id in (None, c.id)]
        if not cases:
            continue
        rows = report["agents"].setdefault(agent, {"cases": []})["cases"]
        print(f"running {agent}: {len(cases)} cases")
        for case in cases:
            if report["llm_calls"]:
                await asyncio.sleep(delay)
            started = time.perf_counter()
            result = await review_diff_with_one_agent(agent, case.diff)
            report["llm_calls"] += 1
            row = {"id": case.id, "seconds": round(time.perf_counter() - started, 1)}
            if result.error is not None:
                row["error"] = result.error.model_dump(mode="json")
            else:
                row["findings"] = [f.model_dump(mode="json") for f in result.report.findings]
            rows.append(row)
            if result.error is not None and result.error.code == ErrorCode.QUOTA_EXHAUSTED:
                report["stopped_on_quota"] = True
                print("Free quota or rate limit reached. Stopping; results so far are saved.")
                return report
    return report


def score(report: dict) -> dict:
    """Score every recorded case against the current labels and print a table per agent."""
    for agent, data in report["agents"].items():
        cases_by_id = {case.id: case for case in SUITES[agent]}
        strict = loose = Counts()
        clean = clean_flagged = errored = scored = 0
        print(f"\n=== {agent} ===")
        print(f"{'case':44} {'exp':>3} {'got':>3}  strict TP/FP/FN  result")
        for row in data["cases"]:
            if "error" in row:
                errored += row["error"]["code"] != ErrorCode.QUOTA_EXHAUSTED
                print(f"{row['id']:44} {'':>3} {'':>3}  {'':15}  ERROR {row['error']['code']}")
                continue
            case = cases_by_id[row["id"]]
            labels = case.labels()
            findings = [SimpleNamespace(**f) for f in row["findings"]]
            s = score_case(findings, labels, check_lines=True)
            strict += s
            loose += score_case(findings, labels, check_lines=False)
            scored += 1
            if case.is_clean:
                clean += 1
                clean_flagged += bool(findings)
            row["expected"] = [vars(label) for label in labels]
            row["strict"] = {"tp": s.tp, "fp": s.fp, "fn": s.fn}
            verdict = "ok" if s.fp == 0 and s.fn == 0 else "MISS" if s.fn else "EXTRA"
            print(f"{row['id']:44} {len(labels):>3} {len(findings):>3}  {s.tp:>6}/{s.fp}/{s.fn:<6}  {verdict}")
        data.update(
            cases_scored=scored,
            cases_errored=errored,
            strict=metrics(strict, clean, clean_flagged),
            loose_no_lines=metrics(loose, clean, clean_flagged),
        )
    return report


def print_summary(report: dict) -> None:
    fmt = lambda v: "-" if v is None else f"{v:.2f}"
    print(f"\nModel {report['model']} | LLM calls used: {report['llm_calls']}")
    print(f"{'agent':13} {'scope':8} {'precision':>9} {'recall':>7} {'F1':>6} {'FP rate':>8}")
    for agent, data in report["agents"].items():
        for scope in ("strict", "loose_no_lines"):
            m = data[scope]
            print(
                f"{agent:13} {scope.split('_')[0]:8} {fmt(m['precision']):>9} {fmt(m['recall']):>7} "
                f"{fmt(m['f1']):>6} {fmt(m['false_positive_rate']):>8}"
            )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("agents", nargs="*", help=f"any of {', '.join(SUITES)} (default: all)")
    parser.add_argument("--case", help="run only the case with this id")
    parser.add_argument("--delay", type=float, default=6.0, help="seconds between calls (default 6, about 10 per minute)")
    parser.add_argument("--rescore", type=Path, help="re-score a saved results file; makes no LLM calls")
    args = parser.parse_args()
    if unknown := set(args.agents) - set(SUITES):
        parser.error(f"unknown agent(s): {', '.join(sorted(unknown))}")

    if args.rescore:
        report = json.loads(args.rescore.read_text(encoding="utf-8"))
        report["rescored_from"] = args.rescore.name
        report["llm_calls"] = 0
    else:
        report = asyncio.run(run(args.agents or list(SUITES), args.case, args.delay))
    print_summary(score(report))

    RESULTS_DIR.mkdir(exist_ok=True)
    out = RESULTS_DIR / f"{datetime.now():%Y%m%d-%H%M%S}.json"
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Saved {out}")


if __name__ == "__main__":
    main()
