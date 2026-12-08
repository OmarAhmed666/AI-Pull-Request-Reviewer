"""Eval case format.

A case is one file before and after a change. The diff is generated from the
two versions, and each expected issue is located by a text snippet in the new
version, so label line numbers are computed, never typed by hand.

A case with no expected issues is a "clean" case: any finding on it is a false
positive. Some clean cases are cross-scope traps, holding an issue that belongs
to a different reviewer.
"""

import difflib
from dataclasses import dataclass, field
from textwrap import dedent


@dataclass(frozen=True)
class Expected:
    """One issue the reviewer should report.

    categories: every category that counts as correct (some issues fit two).
    first / last: text that appears on exactly one line of the new file, marking
    the first and last line of the issue. last defaults to first.
    """

    categories: tuple[str, ...]
    first: str
    last: str | None = None


@dataclass(frozen=True)
class Label:
    file: str
    start_line: int
    end_line: int
    categories: tuple[str, ...]


@dataclass(frozen=True)
class EvalCase:
    id: str
    path: str
    after: str
    before: str = ""
    expected: tuple[Expected, ...] = ()
    note: str = ""
    _after_lines: list[str] = field(init=False, repr=False, compare=False)

    def __post_init__(self):
        object.__setattr__(self, "after", dedent(self.after).lstrip("\n"))
        object.__setattr__(self, "before", dedent(self.before).lstrip("\n"))
        object.__setattr__(self, "_after_lines", self.after.splitlines())

    @property
    def is_clean(self) -> bool:
        return not self.expected

    @property
    def diff(self) -> str:
        body = difflib.unified_diff(
            self.before.splitlines(),
            self.after.splitlines(),
            fromfile=f"a/{self.path}" if self.before else "/dev/null",
            tofile=f"b/{self.path}",
            lineterm="",
        )
        return f"diff --git a/{self.path} b/{self.path}\n" + "\n".join(body) + "\n"

    def line_of(self, snippet: str) -> int:
        """1-based line number of the only line in the new file containing snippet."""
        hits = [i for i, line in enumerate(self._after_lines, start=1) if snippet in line]
        if len(hits) != 1:
            raise ValueError(f"{self.id}: {snippet!r} matches {len(hits)} lines, expected exactly 1")
        return hits[0]

    def labels(self) -> list[Label]:
        labels = []
        for exp in self.expected:
            start = self.line_of(exp.first)
            end = self.line_of(exp.last) if exp.last else start
            if end < start:
                raise ValueError(f"{self.id}: last line {end} is before first line {start}")
            labels.append(Label(self.path, start, end, exp.categories))
        return labels
