"""Deterministic static analysis hints for the performance and code quality reviewers.

Runs Ruff in Python before the LLM calls (0 extra LLM calls; the
agents stay tool-less). The security reviewer gets no hints.

A diff holds only fragments of each file. When the caller has the full new
version of a file it is used; otherwise the file is rebuilt from the hunks, with
unknown lines left blank so line numbers stay exact, and skipped if that does not
parse. Only results on added
lines are kept, matching the reviewers' "added and modified lines" scope.
Hints are leads for the LLM, never findings by themselves.

The diff is untrusted input. Its files are only ever parsed, never imported or
run: the tool starts in isolated mode (-I), so a "ruff.py" in the pull request
cannot replace the real tool, and a path that leaves the temporary folder is
skipped.
"""

import ast
import json
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from .diff_format import HUNK_HEADER

# Rules are picked per reviewer scope; nothing here touches security.
PERFORMANCE_RUFF = (
    "ASYNC",  # blocking HTTP, file, sleep, or subprocess calls inside async functions
    "PERF101",  # list() copy of an iterable just to loop over it
    "PERF102",  # dict.items() when only keys or values are used
)
QUALITY_RUFF = (
    "E722", "BLE001", "SIM105",  # bare/blind except, silenced exceptions
    "F841", "B007", "ERA001",  # unused variables, commented-out code
    "B006", "PLW0603",  # mutable default arguments, global state
    "PLR2004",  # magic numbers
    "C901", "PLR0912", "PLR0913", "PLR0915",  # complexity, branches, arguments, statements
    "N802", "N803", "N806",  # naming
)
ALL_TOOLS = ("ruff",)  # Pylint was measured and dropped: no recall gain over Ruff, more false positives
TOOL_TIMEOUT_SECONDS = 60

PERFORMANCE_KEY = "performance_static_analysis"
QUALITY_KEY = "code_quality_static_analysis"


@dataclass(frozen=True)
class Hint:
    file: str
    line: int
    tool: str
    rule: str
    message: str

    def render(self) -> str:
        return f"- {self.file}:{self.line} [{self.tool} {self.rule}] {self.message}"


@dataclass
class FileView:
    path: str
    lines: dict[int, str] = field(default_factory=dict)  # new-file line number -> text
    added: set[int] = field(default_factory=set)

    def source(self) -> str:
        last = max(self.lines, default=0)
        return "\n".join(self.lines.get(n, "") for n in range(1, last + 1)) + "\n"


def _complete(view: FileView, source: str) -> None:
    """Fill in the unseen lines, only if the source agrees with every line the diff shows
    (the pull request may have changed between the two downloads)."""
    full = dict(enumerate(source.splitlines(), 1))
    if "\0" not in source and all(full.get(number) == text for number, text in view.lines.items()):
        view.lines = full


def python_files_in_diff(diff: str, sources: dict[str, str] | None = None) -> list[FileView]:
    """New-side view of every changed .py file (deleted files are skipped).

    sources maps a path to the full new version of that file, where available.
    """
    files: list[FileView] = []
    current: FileView | None = None
    new_line = old_left = new_left = 0

    for line in diff.splitlines():
        if line.startswith("diff --git "):  # never hunk content; recovers from a miscounted header
            old_left = new_left = 0
        if not (old_left > 0 or new_left > 0):
            if line.startswith("+++ "):
                target = line[4:].strip()
                current = None
                if target != "/dev/null" and target.endswith(".py"):
                    current = FileView(re.sub(r"^b/", "", target))
                    files.append(current)
                continue
            header = HUNK_HEADER.match(line)
            if header:
                old_left = int(header.group(1) or 1)
                new_line = int(header.group(2))
                new_left = int(header.group(3) or 1)
            continue
        if line.startswith("\\"):
            continue
        if line.startswith("-"):
            old_left -= 1
            continue
        if current is not None:
            current.lines[new_line] = line[1:]
            if line.startswith("+"):
                current.added.add(new_line)
        new_line += 1
        new_left -= 1
        if not line.startswith("+"):
            old_left -= 1
    for view in files:
        if sources and view.path in sources:
            _complete(view, sources[view.path])
    return files


def _run_tool(args: list[str], cwd: Path) -> str:
    result = subprocess.run(
        [sys.executable, "-I", "-m", *args],  # -I: never import modules from the diff's folder
        cwd=cwd, capture_output=True, text=True, timeout=TOOL_TIMEOUT_SECONDS, check=False,
    )
    return result.stdout


def _ruff(root: Path, paths: list[str]) -> list[Hint]:
    out = _run_tool(
        ["ruff", "check", "--isolated", "--no-cache", "--exit-zero", "--output-format", "json",
         "--select", ",".join(PERFORMANCE_RUFF + QUALITY_RUFF), *paths],
        root,
    )
    return [
        Hint(Path(item["filename"]).resolve().relative_to(root.resolve()).as_posix(),
             item["location"]["row"], "ruff", item["code"], item["message"])
        for item in json.loads(out or "[]")
    ]


def _inside(root: Path, relative: str) -> bool:
    """Whether root / relative stays inside root (no "..", absolute path, or drive)."""
    return (root / relative).resolve().is_relative_to(root) and not Path(relative).anchor


def static_hints(
    diff: str, tools: tuple[str, ...] = ALL_TOOLS, sources: dict[str, str] | None = None
) -> dict[str, str]:
    """Prompt text with hints for each reviewer that gets them, keyed by session state key.

    tools selects which analyzers run; the evals pass () to measure the
    reviewers without hints.
    """
    files = python_files_in_diff(diff, sources)
    notes: list[str] = []
    parseable: list[FileView] = []
    for view in files:
        if not view.added:
            continue
        try:
            ast.parse(view.source())
            parseable.append(view)
        except SyntaxError:
            notes.append(f"- {view.path}: skipped, the diff does not contain enough of the file to parse it.")

    hints: list[Hint] = []
    if parseable:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            for view in [v for v in parseable if not _inside(root, v.path)]:
                parseable.remove(view)
                notes.append(f"- {view.path}: skipped, unsafe file path.")
            for view in parseable:
                target = root / view.path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(view.source(), encoding="utf-8")
            paths = [view.path for view in parseable]
            if "ruff" in tools and parseable:
                try:
                    hints += _ruff(root, paths)
                except (OSError, subprocess.SubprocessError, ValueError, KeyError) as exc:
                    notes.append(f"- ruff did not run ({type(exc).__name__}); no tool hints.")

    added = {view.path: view.added for view in parseable}
    hints = sorted(
        {h for h in hints if h.line in added.get(h.file, ())},
        key=lambda h: (h.file, h.line, h.tool, h.rule),
    )
    performance = [h for h in hints if h.tool == "ruff" and h.rule.startswith(PERFORMANCE_RUFF)]
    quality = [h for h in hints if h not in performance]
    return {PERFORMANCE_KEY: _render(performance, notes), QUALITY_KEY: _render(quality, notes)}


def unavailable_hints() -> dict[str, str]:
    text = "- Static analysis did not run for this diff; no tool hints."
    return {PERFORMANCE_KEY: text, QUALITY_KEY: text}


def _render(hints: list[Hint], notes: list[str]) -> str:
    lines = [h.render() for h in hints] or ["- No tool hints on the added lines."]
    return "\n".join(lines + notes)
