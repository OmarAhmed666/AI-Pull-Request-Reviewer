"""Run the three reviewers on real public GitHub pull requests.

Usage (from the repository root):
    python -m evals.run_real_prs pallets/flask#6133 psf/requests#6767

There is no expected answer for a real pull request, so this only records what
the reviewers say (3 LLM calls per PR); a person then judges each finding.
Only public diffs are read, without a token. The diff is untrusted: it is
parsed, never executed. Stops at the first quota error.

This is evaluation tooling, not the product's GitHub fetcher.
"""

import argparse
import ast
import asyncio
import json
import re
from datetime import datetime
from pathlib import Path

import httpx

from pr_previewer_agents.execution import review_diff
from pr_previewer_agents.model_config import llm_model_id
from pr_previewer_agents.schemas import ErrorCode
from pr_previewer_agents.static_analysis import python_files_in_diff

from .run_evals import RESULTS_DIR

SIZE_CAP_BYTES = 40_000
TARGET = re.compile(r"^([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)#(\d+)$")


def python_sections(diff: str) -> str:
    """The parts of a diff that change .py files, chosen by the "diff --git" header."""
    sections = re.split(r"(?m)^(?=diff --git )", diff)
    return "".join(s for s in sections if re.match(r"diff --git a/\S+ b/\S+\.py\n", s))


def fetch(repo: str, number: str) -> str:
    response = httpx.get(f"https://github.com/{repo}/pull/{number}.diff", follow_redirects=True, timeout=30)
    response.raise_for_status()
    return response.text


def can_be_parsed(source: str) -> bool:
    try:
        ast.parse(source)
    except SyntaxError:
        return False
    return True


async def review_pr(target: str) -> dict:
    repo, number = TARGET.match(target).groups()
    diff = python_sections(fetch(repo, number))
    row = {"pr": target, "url": f"https://github.com/{repo}/pull/{number}", "python_diff_bytes": len(diff.encode())}
    if not diff or row["python_diff_bytes"] > SIZE_CAP_BYTES:
        row["skipped"] = "no Python changes" if not diff else f"larger than {SIZE_CAP_BYTES} bytes"
        return row
    files = python_files_in_diff(diff)
    row["python_files"] = [f.path for f in files]
    # Hints and code checks only work on files whose shown lines parse as Python.
    row["parseable_files"] = [f.path for f in files if f.added and can_be_parsed(f.source())]
    row["agents"] = {}
    for name, result in (await review_diff(diff)).items():
        entry = {"status": result.status.value, "suppressed": result.suppressed}
        if result.error is not None:
            entry["error"] = result.error.model_dump(mode="json")
        else:
            entry["findings"] = [f.model_dump(mode="json") for f in result.report.findings]
        row["agents"][name] = entry
    return row


async def run(targets: list[str], delay: float) -> dict:
    report = {"kind": "real_prs", "model": llm_model_id(), "reviews": []}
    for number, target in enumerate(targets):
        if number:
            await asyncio.sleep(delay)
        row = await review_pr(target)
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
