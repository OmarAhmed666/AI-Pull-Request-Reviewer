"""Run the three reviewers on real public GitHub pull requests.

Usage (from the repository root):
    python -m evals.run_real_prs pallets/flask#6133 psf/requests#6767

There is no expected answer for a real pull request, so this only records what
the reviewers say (3 LLM calls per PR); a person then judges each finding.
It fetches and trims the diff exactly as the web service does (app/github.py).
The diff is untrusted: it is parsed, never executed. Stops at the first quota error.
"""

import argparse
import ast
import asyncio
import json
import re
from datetime import datetime

import httpx

from app.github import fetch_diff, fetch_sources, parse_pr_url, prepare_diff
from pr_previewer_agents.execution import review_diff
from pr_previewer_agents.model_config import llm_model_id
from pr_previewer_agents.schemas import ErrorCode
from pr_previewer_agents.static_analysis import python_files_in_diff

from .run_evals import RESULTS_DIR

TARGET = re.compile(r"^([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)#(\d+)$")


def can_be_parsed(source: str) -> bool:
    try:
        ast.parse(source)
    except SyntaxError:
        return False
    return True


async def review_pr(client: httpx.AsyncClient, target: str) -> dict:
    repo, number = TARGET.match(target).groups()
    pr = parse_pr_url(f"https://github.com/{repo}/pull/{number}")
    prepared = prepare_diff(await fetch_diff(client, pr))
    row = {"pr": target, "url": pr.url, "diff_chars": len(prepared.text), "reviewed_files": prepared.files,
           "skipped_files": prepared.skipped, "left_out_files": prepared.left_out, "truncated": prepared.truncated}
    if not (diff := prepared.text):
        row["skipped"] = "no reviewable changes"
        return row
    sources = await fetch_sources(client, pr, prepared.files)
    files = python_files_in_diff(diff, sources)
    row["python_files"] = [f.path for f in files]
    # Hints and code checks only work on files that parse as Python (full file, or else the shown lines).
    row["parseable_files"] = [f.path for f in files if f.added and can_be_parsed(f.source())]
    row["agents"] = {}
    for name, result in (await review_diff(diff, sources=sources)).items():
        entry = {"status": result.status.value, "suppressed": result.suppressed}
        if result.error is not None:
            entry["error"] = result.error.model_dump(mode="json")
        else:
            entry["findings"] = [f.model_dump(mode="json") for f in result.report.findings]
        row["agents"][name] = entry
    return row


async def run(targets: list[str], delay: float) -> dict:
    report = {"kind": "real_prs", "model": llm_model_id(), "reviews": []}
    client = httpx.AsyncClient(timeout=30, follow_redirects=True)
    for number, target in enumerate(targets):
        if number:
            await asyncio.sleep(delay)
        row = await review_pr(client, target)
        report["reviews"].append(row)
        agents = row.get("agents", {})
        summary = row.get("skipped") or " ".join(
            f"{name}={len(e['findings']) if e['status'] == 'ok' else e['error']['code']}"
            for name, e in agents.items()
        )
        print(f"{target:28} {summary}", flush=True)
        if any(e.get("error", {}).get("code") == ErrorCode.QUOTA_EXHAUSTED for e in agents.values()):
            print("Free quota or rate limit reached. Stopping.")
            break
    await client.aclose()
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("targets", nargs="+", help="owner/repo#number of public pull requests")
    parser.add_argument("--delay", type=float, default=15.0, help="seconds between pull requests")
    args = parser.parse_args()
    if bad := [t for t in args.targets if not TARGET.match(t)]:
        parser.error(f"expected owner/repo#number, got: {', '.join(bad)}")

    report = asyncio.run(run(args.targets, args.delay))
    RESULTS_DIR.mkdir(exist_ok=True)
    out = RESULTS_DIR / f"real-prs-{datetime.now():%Y%m%d-%H%M%S}.json"
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Saved {out}")


if __name__ == "__main__":
    main()
