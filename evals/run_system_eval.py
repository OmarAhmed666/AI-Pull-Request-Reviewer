"""Run the whole reviewer (all three agents in parallel) on every labeled case.

Usage (from the repository root, with pr_previewer_agents/.env configured):
    python -m evals.run_system_eval                 # 49 cases x 3 agents = 147 LLM calls
    python -m evals.run_system_eval --set holdout --runs 2    # only the 13 held-out cases, twice
    python -m evals.run_system_eval --case cq_dead_code

Only records raw findings, timing, tokens and errors; evals.system_report scores
them, so changing labels never needs new LLM calls. Stops at the first 429.
"""

import argparse
import asyncio
import hashlib
import json
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

from google.adk.plugins.base_plugin import BasePlugin

from pr_previewer_agents.execution import REPORTS, review_diff
from pr_previewer_agents.model_config import llm_model_id
from pr_previewer_agents.schemas import ErrorCode

from . import cases_holdout, cases_holdout2
from .run_evals import RESULTS_DIR, SUITES

AGENT_NAMES = {agent.name: name for name, (agent, _) in REPORTS.items()}


class CallRecorder(BasePlugin):
    """Observes every model request in one review: time, tokens, errors. Changes nothing."""

    def __init__(self):
        super().__init__(name="call_recorder")
        self.started = time.perf_counter()
        self.calls: dict[str, list[dict]] = {name: [] for name in REPORTS}

    def _open(self, callback_context) -> dict:
        return self.calls[AGENT_NAMES[callback_context.agent_name]][-1]

    def _close(self, call: dict) -> None:
        call["seconds"] = round(time.perf_counter() - self.started - call["start_offset"], 2)

    async def before_model_callback(self, *, callback_context, llm_request):
        self.calls[AGENT_NAMES[callback_context.agent_name]].append(
            {"start_offset": round(time.perf_counter() - self.started, 3)}
        )

    async def after_model_callback(self, *, callback_context, llm_response):
        call = self._open(callback_context)
        self._close(call)
        usage = llm_response.usage_metadata
        if usage is not None:
            call.update(
                prompt_tokens=usage.prompt_token_count,
                output_tokens=usage.candidates_token_count,
                thought_tokens=usage.thoughts_token_count,
                total_tokens=usage.total_token_count,
            )

    async def on_model_error_callback(self, *, callback_context, llm_request, error):
        call = self._open(callback_context)
        self._close(call)
        call["failed"] = True


def frozen_configuration() -> dict:
    """Fingerprint of what was evaluated, so two runs can be compared safely."""
    commit = subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=False
    ).stdout.strip()
    return {
        "git_commit": commit or None,
        "instruction_sha256": {
            name: hashlib.sha256(agent.instruction.encode()).hexdigest()[:16]
            for name, (agent, _) in REPORTS.items()
        },
        "cross_labels_sha256": hashlib.sha256(
            Path(__file__).with_name("system_labels.py").read_bytes().replace(b"\r\n", b"\n")
        ).hexdigest()[:16],
    }


async def review_case(case) -> dict:
    recorder = CallRecorder()
    results = await review_diff(case.diff, plugins=[recorder])
    wall = time.perf_counter() - recorder.started
    row = {"id": case.id, "wall_seconds": round(wall, 2), "agents": {}}
    for name, result in results.items():
        entry = {"status": result.status.value, "calls": recorder.calls[name]}
        if result.error is not None:
            entry["error"] = result.error.model_dump(mode="json")
        else:
            entry["findings"] = [f.model_dump(mode="json") for f in result.report.findings]
        if getattr(result, "suppressed", None):
            entry["suppressed"] = result.suppressed
        row["agents"][name] = entry
    return row


CASE_SETS = {
    "base": [case for suite in SUITES.values() for case in suite],
    "holdout": cases_holdout.CASES,
    "holdout2": cases_holdout2.CASES,
}


async def run(case_id: str | None, delay: float, case_set: str = "all") -> dict:
    cases = [
        c for name, group in CASE_SETS.items() if case_set in ("all", name)
        for c in group if case_id in (None, c.id)
    ]
    report = {
        "kind": "system",
        "set": case_set,
        "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "model": llm_model_id(),
        "configuration": frozen_configuration(),
        "cases_planned": len(cases),
        "stopped_on_quota": False,
        "cases": [],
    }
    for number, case in enumerate(cases, start=1):
        if number > 1:
            await asyncio.sleep(delay)
        row = await review_case(case)
        report["cases"].append(row)
        status = " ".join(
            f"{name}={len(e['findings']) if e['status'] == 'ok' else e['error']['code']}"
            for name, e in row["agents"].items()
        )
        print(f"{number:2}/{len(cases)} {case.id:44} {row['wall_seconds']:5.1f}s  {status}", flush=True)
        if any(
            e.get("error", {}).get("code") == ErrorCode.QUOTA_EXHAUSTED for e in row["agents"].values()
        ):
            report["stopped_on_quota"] = True
            print("Free quota or rate limit reached. Stopping; results so far are saved.")
            break
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--case", help="run only the case with this id")
    parser.add_argument(
        "--delay", type=float, default=15.0, help="seconds between reviews (default 15, about 12 calls per minute)"
    )
    parser.add_argument("--set", dest="case_set", choices=["all", *CASE_SETS], default="all")
    parser.add_argument("--runs", type=int, default=1, help="repeat the whole run this many times")
    args = parser.parse_args()

    async def run_all() -> None:
        # One process for all runs, so every run uses the same code and prompts.
        RESULTS_DIR.mkdir(exist_ok=True)
        for number in range(args.runs):
            if number:
                await asyncio.sleep(args.delay)
            report = await run(args.case, args.delay, args.case_set)
            out = RESULTS_DIR / f"system-{datetime.now():%Y%m%d-%H%M%S}.json"
            out.write_text(json.dumps(report, indent=2), encoding="utf-8")
            print(f"Saved {out}", flush=True)
            if report["stopped_on_quota"]:
                return

    asyncio.run(run_all())


if __name__ == "__main__":
    main()
