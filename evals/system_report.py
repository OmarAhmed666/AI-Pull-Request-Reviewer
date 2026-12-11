"""Score saved runs and write the two reports. Makes no LLM calls.

Usage (from the repository root):
    python -m evals.system_report --system evals/results/system-A.json evals/results/system-B.json \
        --individual evals/results/<individual run>.json

Writes evals/reports/individual_report.md and evals/reports/system_report.md.
If evals/reports/<name>_notes.md exists, it is appended to that report.

Duplicates: the script finds findings from different agents on overlapping
lines. Whether two of them describe the same problem is a human judgment,
recorded in evals/system_adjudications.json as {pair key: "same" | "different"}.
Unjudged pairs are reported as such and never counted as duplicates.
"""

import argparse
import json
import statistics
from collections import Counter, defaultdict
from pathlib import Path
from types import SimpleNamespace

from pr_previewer_agents.schemas import CodeQualityCategory, PerformanceCategory, SecurityCategory

from . import cases_holdout, cases_holdout2
from .dataset import EvalCase, Label
from .run_evals import SUITES
from .scoring import Counts, assign, matches, metrics
from .system_labels import BORDERLINE, CROSS_LABELS

SCOPES = {"security": SecurityCategory, "performance": PerformanceCategory, "code_quality": CodeQualityCategory}
CASES: dict[str, tuple[str, EvalCase]] = {c.id: (suite, c) for suite, cases in SUITES.items() for c in cases}
CASES.update({c.id: ("holdout", c) for c in cases_holdout.CASES})  # labeled for all three agents
CASES.update({c.id: ("holdout2", c) for c in cases_holdout2.CASES})
REPORTS_DIR = Path(__file__).with_name("reports")
ADJUDICATIONS = Path(__file__).with_name("system_adjudications.json")


# --- ground truth -----------------------------------------------------------


def scope_of(label: Label) -> str:
    return next(name for name, enum in SCOPES.items() if label.categories[0] in {c.value for c in enum})


def extra_labels(case: EvalCase, table: dict) -> list[Label]:
    if case.id not in table:
        return []
    return EvalCase(id=case.id, path=case.path, before=case.before, after=case.after, expected=table[case.id]).labels()


def ground_truth(case: EvalCase, *, completed: bool) -> list[Label]:
    return case.labels() + (extra_labels(case, CROSS_LABELS) if completed else [])


# --- scoring ----------------------------------------------------------------


def overlaps(a, b) -> bool:
    if a.file.removeprefix("b/") != b.file.removeprefix("b/") or a.start_line is None or b.start_line is None:
        return False
    return a.start_line <= (b.end_line or b.start_line) and b.start_line <= (a.end_line or a.start_line)


def score_review(row: dict, run: str, *, completed: bool, judgments: dict) -> dict:
    """Score one case of one system run: all three agents against all labels."""
    _, case = CASES[row["id"]]
    labels = ground_truth(case, completed=completed)
    borderline = extra_labels(case, BORDERLINE)
    out = {"id": case.id, "run": run, "labels": labels, "agents": {}, "pairs": [], "findings": []}

    for name, entry in row["agents"].items():
        scoped = [label for label in labels if scope_of(label) == name]
        ok = entry["status"] == "ok"
        findings = [SimpleNamespace(agent=name, index=i, **f) for i, f in enumerate(entry.get("findings", []))]
        matched = assign(findings, scoped, check_lines=True)
        for i, finding in enumerate(findings):
            finding.matched = i in matched
            finding.repeat = not finding.matched and any(
                matches(finding, scoped[j], check_lines=True) for j in matched.values()
            )
            finding.borderline = not finding.matched and any(
                matches(finding, label, check_lines=True) for label in borderline
            )
        tp = len(matched)
        removed = [SimpleNamespace(**item["finding"]) for item in entry.get("suppressed", [])]
        out["suppressed"] = out.get("suppressed", 0) + len(removed)
        lost = len(assign(findings + removed, scoped, check_lines=True)) - tp
        out["suppressed_true"] = out.get("suppressed_true", 0) + lost
        out["agents"][name] = {
            "ok": ok,
            "counts": Counts(tp, len(findings) - tp, len(scoped) - tp),
            "labels": scoped,
            "found": [j in matched.values() for j in range(len(scoped))],
        }
        out["findings"] += findings

    for a_number, a in enumerate(out["findings"]):
        for b in out["findings"][a_number + 1 :]:
            if a.agent != b.agent and overlaps(a, b):
                key = f"{run}|{case.id}|{a.agent}#{a.index}|{b.agent}#{b.index}"
                out["pairs"].append({"key": key, "a": a, "b": b, "judgment": judgments.get(key, "unjudged")})
    return out


def duplicate_false_positives(review: dict) -> tuple[int, int]:
    """(extra reports of an already reported issue, how many of those were counted as FP)."""
    parent: dict[tuple, tuple] = {}

    def root(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            x = parent[x]
        return x

    for pair in review["pairs"]:
        if pair["judgment"] == "same":
            parent[root((pair["a"].agent, pair["a"].index))] = root((pair["b"].agent, pair["b"].index))
    groups = defaultdict(list)
    for f in review["findings"]:
        if (f.agent, f.index) in parent:
            groups[root((f.agent, f.index))].append(f)
    extra = sum(len(g) - 1 for g in groups.values())
    counted_fp = sum(min(len(g) - 1, sum(not f.matched for f in g)) for g in groups.values())
    return extra, counted_fp


def system_metrics(reviews: list[dict], *, completed_runs_only: bool = False) -> dict:
    """Pooled counts over every case and agent (never an average of agent scores).

    By default an agent that failed contributes its labels as misses: the user
    did not receive them. completed_runs_only leaves those labels out.
    """
    total = Counts()
    clean = flagged = 0
    for review in reviews:
        for agent in review["agents"].values():
            if agent["ok"] or not completed_runs_only:
                total += agent["counts"]
        if not review["labels"]:
            clean += 1
            flagged += bool(review["findings"])
    return metrics(total, clean, flagged)


def agent_metrics(reviews: list[dict], name: str) -> dict:
    """One agent over all cases; clean = no expected issue in its own scope."""
    total = Counts()
    clean = flagged = 0
    for review in reviews:
        agent = review["agents"][name]
        total += agent["counts"]
        if not agent["labels"] and agent["ok"]:
            clean += 1
            flagged += any(f.agent == name for f in review["findings"])
    return metrics(total, clean, flagged)


def own_versus_other(reviews: list[dict]) -> str:
    """Each agent on the 12 cases written for it, and on the 24 written for the other two."""
    rows = []
    for name in SCOPES:
        for own, title in ((True, "its own 12 cases"), (False, "the other 24 cases")):
            total = Counts()
            for review in reviews:
                suite = CASES[review["id"]][0]
                if not suite.startswith("holdout") and (suite == name) == own:
                    total += review["agents"][name]["counts"]
            m = metrics(total, 0, 0)
            rows.append([name, title, m["tp"], m["fp"], m["fn"], num(m["precision"]), num(m["recall"]), num(m["f1"])])
    return table(["Agent", "Cases", "TP", "FP", "FN", "Precision", "Recall", "F1"], rows)


# --- markdown ---------------------------------------------------------------


def num(value, digits: int = 2) -> str:
    return "n/a" if value is None else f"{value:.{digits}f}"


def table(headers: list[str], rows: list[list]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    lines += ["| " + " | ".join(str(cell) for cell in row) + " |" for row in rows]
    return "\n".join(lines)


def metric_cells(m: dict) -> list:
    return [m["tp"], m["fp"], m["fn"], num(m["precision"]), num(m["recall"]), num(m["f1"]),
            num(m["false_discovery_rate"]), num(m["false_positive_rate"])]


METRIC_HEADERS = ["TP", "FP", "FN", "Precision", "Recall", "F1", "FDR", "Clean-case FP rate"]


def describe(finding) -> str:
    where = f"L{finding.start_line}-{finding.end_line or finding.start_line}" if finding.start_line else "no line"
    return f"{finding.agent}: \"{finding.title}\" ({finding.category}, {finding.severity}, {where})"


def category_table(items: list[tuple[list[Label], list[bool], list]]) -> str:
    """Per fine category: expected issues, found, and false findings reported under it."""
    expected, found, wrong = Counter(), Counter(), Counter()
    for labels, hits, findings in items:
        for label, hit in zip(labels, hits):
            expected[label.categories[0]] += 1
            found[label.categories[0]] += hit
        wrong.update(f.category for f in findings if not f.matched)
    rows = []
    for name, enum in SCOPES.items():
        for category in (c.value for c in enum):
            if expected[category] or wrong[category]:
                recall = num(found[category] / expected[category]) if expected[category] else "n/a"
                rows.append([name, category, expected[category], found[category], recall, wrong[category]])
            else:
                rows.append([name, category, 0, "-", "not tested", 0])
    return table(["Agent", "Category", "Expected", "Found", "Recall", "False findings"], rows)


def with_notes(text: str, name: str) -> str:
    notes = REPORTS_DIR / f"{name}_notes.md"
    return text + ("\n" + notes.read_text(encoding="utf-8") if notes.exists() else "")


# --- report 1: individual agents ---------------------------------------------


def individual_report(path: Path) -> str:
    data = json.loads(path.read_text(encoding="utf-8"))
    rows, categories, wrong_lines, seconds = [], [], [], {}
    for name, agent in data["agents"].items():
        total = Counts()
        clean = flagged = errors = 0
        for row in agent["cases"]:
            if "error" in row:
                errors += 1
                continue
            _, case = CASES[row["id"]]
            labels = case.labels()
            findings = [SimpleNamespace(agent=name, **f) for f in row["findings"]]
            matched = assign(findings, labels, check_lines=True)
            for i, finding in enumerate(findings):
                finding.matched = i in matched
                if not finding.matched:
                    wrong_lines.append(f"- `{case.id}`: {describe(finding)}")
            hits = [j in matched.values() for j in range(len(labels))]
            wrong_lines += [
                f"- `{case.id}`: MISSED {label.categories[0]} L{label.start_line}-{label.end_line}"
                for label, hit in zip(labels, hits) if not hit
            ]
            categories.append((labels, hits, findings))
            total += Counts(len(matched), len(findings) - len(matched), len(labels) - len(matched))
            if case.is_clean:
                clean += 1
                flagged += bool(findings)
        m = metrics(total, clean, flagged)
        seconds[name] = [row["seconds"] for row in agent["cases"]]
        rows.append([name, len(agent["cases"]), errors, *metric_cells(m)])

    text = f"""# Report 1: individual agent evaluation

Each agent runs **alone** on its own 12 cases (6 with planted issues, 4 clean, 2 added later), with its existing labels.
Source: `evals/results/{path.name}`, model `{data['model']}`, {data['llm_calls']} LLM calls, started {data['started_at']}.

## Results

{table(["Agent", "Cases", "Failed", *METRIC_HEADERS], rows)}

FDR (false discovery rate) = wrong findings / all findings = 1 - precision.
Clean-case FP rate = clean cases with at least one finding / clean cases.

## By category

{category_table(categories)}

## Every false positive and miss

{chr(10).join(wrong_lines) or "None."}

## Time

{table(["Agent", "Median seconds per case", "Slowest"], [[n, num(statistics.median(s), 1), num(max(s), 1)] for n, s in seconds.items()])}

Token counts are not available here: the individual pipeline does not record them. Report 2 has them.
"""
    return with_notes(text, "individual")


# --- report 2: complete system -----------------------------------------------


def execution_tables(runs: dict[str, dict]) -> str:
    agents = {name: {"seconds": [], "calls": 0, "failed_calls": 0, "ok": 0, "errors": Counter(),
                     "prompt": 0, "output": 0, "thought": 0, "total": 0, "no_usage": 0} for name in SCOPES}
    walls, sequential, setups = [], [], []
    for data in runs.values():
        for row in data["cases"]:
            walls.append(row["wall_seconds"])
            offsets = [c["start_offset"] for e in row["agents"].values() for c in e["calls"]]
            if offsets:
                setups.append(min(offsets))
            sequential.append(sum(c.get("seconds", 0) for e in row["agents"].values() for c in e["calls"]))
            for name, entry in row["agents"].items():
                a = agents[name]
                if entry["status"] == "ok":
                    a["ok"] += 1
                else:
                    a["errors"][entry["error"]["code"]] += 1
                for call in entry["calls"]:
                    a["calls"] += 1
                    a["failed_calls"] += call.get("failed", False)
                    a["seconds"].append(call.get("seconds", 0))
                    if "total_tokens" not in call:
                        a["no_usage"] += 1
                        continue
                    a["prompt"] += call["prompt_tokens"] or 0
                    a["output"] += call["output_tokens"] or 0
                    a["thought"] += call["thought_tokens"] or 0
                    a["total"] += call["total_tokens"] or 0

    rows = [
        [name, a["calls"], a["ok"], sum(a["errors"].values()),
         ", ".join(f"{code} x{n}" for code, n in a["errors"].items()) or "none",
         num(statistics.median(a["seconds"]), 2) if a["seconds"] else "n/a",
         num(max(a["seconds"]), 2) if a["seconds"] else "n/a",
         f"{a['prompt']:,}", f"{a['output']:,}", f"{a['thought']:,}", f"{a['total']:,}"]
        for name, a in agents.items()
    ]
    totals = [sum(a[k] for a in agents.values()) for k in ("calls", "ok")]
    failed = sum(sum(a["errors"].values()) for a in agents.values())
    tokens = [f"{sum(a[k] for a in agents.values()):,}" for k in ("prompt", "output", "thought", "total")]
    rows.append(["**system**", totals[0], totals[1], failed, "", "", "", *tokens])
    missing = sum(a["no_usage"] for a in agents.values())

    per_agent = table(
        ["Agent", "LLM calls", "OK", "Failed", "Failure codes", "Median call s", "Slowest s",
         "Prompt tokens", "Output tokens", "Thinking tokens", "Total tokens"],
        rows,
    )
    reviews = len(walls)
    system = table(
        ["Measure", "Value"],
        [
            ["Reviews run", reviews],
            ["Median seconds per review (wall clock, includes Ruff)", num(statistics.median(walls), 2)],
            ["Slowest review", num(max(walls), 2)],
            ["Total review time, all runs (pauses between reviews excluded)", f"{sum(walls):.0f} s"],
            ["Sum of the three agents' call times / wall time", num(sum(sequential) / sum(walls), 2) + "x"],
            ["Mean tokens per review", f"{sum(a['total'] for a in agents.values()) / reviews:,.0f}"],
            ["Median seconds before the first model call (Ruff and setup)", num(statistics.median(setups), 2)],
        ],
    )
    note = f"\n\nCalls without token data: {missing}." if missing else ""
    return (f"{system}\n\n{per_agent}{note}\n\n"
            "LLM calls are model requests made by ADK. A transport retry inside the Gemini client (on 408/5xx) "
            "is not visible to this count.")


def system_report(paths: list[Path]) -> str:
    runs = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in paths}
    judgments = json.loads(ADJUDICATIONS.read_text(encoding="utf-8")) if ADJUDICATIONS.exists() else {}
    views = {
        completed: [score_review(row, run, completed=completed, judgments=judgments)
                    for run, data in runs.items() for row in data["cases"]]
        for completed in (True, False)
    }
    reviews = views[True]

    headline = []
    for completed, label in ((True, "Completed ground truth (main result)"), (False, "Existing labels only")):
        headline.append([label, "all", *metric_cells(system_metrics(views[completed]))])
        for run in runs:
            headline.append([label, run, *metric_cells(system_metrics([r for r in views[completed] if r["run"] == run]))])
    first_run = next(iter(runs))
    label_counts = {completed: sum(len(r["labels"]) for r in views[completed] if r["run"] == first_run)
                    for completed in (True, False)}

    total_tp = system_metrics(reviews)["tp"]
    per_agent = []
    for name in SCOPES:
        m = agent_metrics(reviews, name)
        share = f"{m['tp'] / total_tp:.0%}" if total_tp else "n/a"
        per_agent.append([name, *metric_cells(m), share])

    pairs = [pair for r in reviews for pair in r["pairs"]]
    judged = Counter(pair["judgment"] for pair in pairs)
    extra = sum(duplicate_false_positives(r)[0] for r in reviews)
    dup_fp = sum(duplicate_false_positives(r)[1] for r in reviews)
    headline_m = system_metrics(reviews)
    without_dups = headline_m["tp"] / (headline_m["tp"] + headline_m["fp"] - dup_fp) if headline_m["tp"] else None
    repeats = sum(f.repeat for r in reviews for f in r["findings"])

    items = [(a["labels"], a["found"], [f for f in r["findings"] if f.agent == name])
             for r in reviews for name, a in r["agents"].items() if a["ok"]]

    wrong = []
    for review in reviews:
        for f in review["findings"]:
            if f.matched:
                continue
            tags = [t for t, on in (("on the lines of a borderline item", f.borderline), ("repeat by same agent", f.repeat)) if on]
            if any(p["judgment"] == "same" and (f is p["a"] or f is p["b"]) for p in review["pairs"]):
                tags.append("same issue as another agent")
            suffix = f" **[{'; '.join(tags)}]**" if tags else ""
            wrong.append(f"- FP `{review['id']}` ({review['run']}) {describe(f)}{suffix}")
        for name, agent in review["agents"].items():
            wrong += [
                f"- MISS `{review['id']}` ({review['run']}) {name}: {label.categories[0]} "
                f"L{label.start_line}-{label.end_line}{'' if agent['ok'] else ' (agent failed)'}"
                for label, hit in zip(agent["labels"], agent["found"]) if not hit
            ]
    pair_lines = [
        f"- `{p['key']}` -> **{p['judgment']}**\n  - {describe(p['a'])}\n  - {describe(p['b'])}" for p in pairs
    ]

    run_lines = [
        [run, data["started_at"], data["model"], f"{len(data['cases'])}/{data['cases_planned']}",
         "yes" if data["stopped_on_quota"] else "no", data["configuration"]["git_commit"],
         ", ".join(f"{k} {v}" for k, v in data["configuration"]["instruction_sha256"].items())]
        for run, data in runs.items()
    ]
    failed_runs = sum(not a["ok"] for r in reviews for a in r["agents"].values())

    text = f"""# Report 2: complete system evaluation

All three agents review **every** case in parallel (3 LLM calls per case); their findings are combined and
compared with all expected issues. {len(runs)} run(s), {len(reviews)} reviews.

{table(["Run", "Started (UTC)", "Model", "Cases", "Quota stop", "Commit", "Instruction fingerprints"], run_lines)}

## System results

Counts are pooled over every case and agent. F1 is computed from those counts, not averaged from agents.
Expected issues per run: {label_counts[True]} with the completed ground truth, {label_counts[False]} with existing labels only.

{table(["Ground truth", "Run", *METRIC_HEADERS], headline)}

Agent failures: {failed_runs}. With failed agents' expected issues left out instead of counted as misses: F1 {num(system_metrics(reviews, completed_runs_only=True)['f1'])}.

## By agent and area, on all cases (completed ground truth)

The three category sets do not overlap, so each area's result is that agent's result.
"Share" is the part of the system's correct findings that the agent contributes.

{table(["Agent / area", *METRIC_HEADERS, "Share"], per_agent)}

## Own cases versus the other agents' cases (completed ground truth)

{own_versus_other(reviews)}

## Duplicate findings

{table(["Measure", "Count"], [
    ["Pairs from different agents on overlapping lines", len(pairs)],
    ["Judged the same issue", judged["same"]],
    ["Judged different issues", judged["different"]],
    ["Not judged", judged["unjudged"]],
    ["Extra reports of an already reported issue (cross-agent)", extra],
    ["Same agent reporting a matched issue again", repeats],
])}

Duplicates never add true positives. In the results above a duplicate counts as a false positive;
ignoring cross-agent duplicates, precision would be {num(without_dups)}.

## Category coverage (completed ground truth)

{category_table(items)}

## Execution

{execution_tables(runs)}

## Every false positive and miss (completed ground truth)

{chr(10).join(wrong) or "None."}

## Cross-agent findings on the same lines

{chr(10).join(pair_lines) or "None."}
"""
    return with_notes(text, "system")


# --- before / after comparison ------------------------------------------------


def load_reviews(paths: list[Path], judgments: dict) -> list[dict]:
    reviews = []
    for path in paths:
        data = json.loads(path.read_text(encoding="utf-8"))
        reviews += [score_review(row, path.stem, completed=True, judgments=judgments) for row in data["cases"]]
    return reviews


def comparison_report(before: list[Path], after: list[Path]) -> str:
    judgments = json.loads(ADJUDICATIONS.read_text(encoding="utf-8")) if ADJUDICATIONS.exists() else {}
    phases = {"before": load_reviews(before, judgments), "after": load_reviews(after, judgments)}
    ids = {r["id"] for r in phases["after"]}
    groups = {
        "36 original cases": [i for i in ids if not CASES[i][0].startswith("holdout")],
        "13 cases added first": [i for i in ids if CASES[i][0] == "holdout"],
        "14 newest unseen cases": [i for i in ids if CASES[i][0] == "holdout2"],
    }
    sets = {f"All {len(ids)} cases": lambda r: True}
    sets.update({title: (lambda r, wanted=set(group): r["id"] in wanted) for title, group in groups.items() if group})
    by_set, by_agent, extras, wrong = [], [], [], []
    for title, keep in sets.items():
        for phase, reviews in phases.items():
            by_set.append([title, phase, *metric_cells(system_metrics([r for r in reviews if keep(r)]))])
    for name in SCOPES:
        for phase, reviews in phases.items():
            by_agent.append([name, phase, *metric_cells(agent_metrics(reviews, name))])
    for phase, reviews in phases.items():
        pairs = [p for r in reviews for p in r["pairs"]]
        extras.append([
            phase, len(reviews),
            sum(duplicate_false_positives(r)[0] for r in reviews),
            sum(p["judgment"] == "unjudged" for p in pairs),
            sum(r.get("suppressed", 0) for r in reviews),
            sum(r.get("suppressed_true", 0) for r in reviews),
            sum(not a["ok"] for r in reviews for a in r["agents"].values()),
        ])
    for review in phases["after"]:
        wrong += [f"- FP `{review['id']}` ({review['run']}) {describe(f)}" for f in review["findings"] if not f.matched]
        for name, agent in review["agents"].items():
            wrong += [
                f"- MISS `{review['id']}` ({review['run']}) {name}: {label.categories[0]} "
                f"L{label.start_line}-{label.end_line}"
                for label, hit in zip(agent["labels"], agent["found"]) if not hit
            ]

    def files(paths):
        return ", ".join(path.name for path in paths)

    text = f"""# Improvement report: before and after

Before: {files(before)}.
After: {files(after)}.
Same model and same expected issues (completed ground truth); counts are pooled over all runs.
The newest unseen cases were written before the latest changes and no rule was tuned on their results.

## The whole system

{table(["Cases", "When", *METRIC_HEADERS], by_set)}

## By agent (all cases)

{table(["Agent", "When", *METRIC_HEADERS], by_agent)}

## Duplicates, scope check and failures

{table(["When", "Reviews", "Duplicate reports", "Unjudged pairs", "Removed by the scope check",
        "Removed that were real issues", "Agent failures"], extras)}

## Every false positive and miss after the fixes

{chr(10).join(wrong) or "None."}
"""
    return with_notes(text, "improvement")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--system", nargs="+", type=Path, help="system-*.json result files")
    parser.add_argument("--individual", type=Path, help="one run_evals result file")
    parser.add_argument("--before", nargs="+", type=Path, help="comparison: system results before a change")
    parser.add_argument("--after", nargs="+", type=Path, help="comparison: system results after a change")
    args = parser.parse_args()
    REPORTS_DIR.mkdir(exist_ok=True)
    if args.before and args.after:
        reports = [("improvement", comparison_report(args.before, args.after))]
    elif args.system and args.individual:
        reports = [("individual", individual_report(args.individual)), ("system", system_report(args.system))]
    else:
        parser.error("give --system with --individual, or --before with --after")
    for name, text in reports:
        out = REPORTS_DIR / f"{name}_report.md"
        out.write_text(text, encoding="utf-8")
        print(f"Wrote {out}")


if __name__ == "__main__":
    main()
