"""Score findings against labels by file + line + category.

A finding matches a label when the file is the same, its category is one the
label accepts, and its line range overlaps the label's range (with
LINE_TOLERANCE lines of slack). Each label can be matched by one finding only.

"strict" uses all three checks; "loose" drops the line check, which separates
"found the right issue" from "pointed at the right line".
"""

from dataclasses import dataclass

from .dataset import Label

LINE_TOLERANCE = 1


@dataclass(frozen=True)
class Counts:
    tp: int = 0
    fp: int = 0
    fn: int = 0

    def __add__(self, other: "Counts") -> "Counts":
        return Counts(self.tp + other.tp, self.fp + other.fp, self.fn + other.fn)


def _same_file(finding_file: str, label_file: str) -> bool:
    path = finding_file.strip().replace("\\", "/")
    for prefix in ("a/", "b/", "./"):
        path = path.removeprefix(prefix)
    return path == label_file


def _lines_overlap(finding, label: Label) -> bool:
    if finding.start_line is None:
        return False
    end = finding.end_line if finding.end_line is not None else finding.start_line
    return (
        finding.start_line <= label.end_line + LINE_TOLERANCE
        and end >= label.start_line - LINE_TOLERANCE
    )


def matches(finding, label: Label, *, check_lines: bool) -> bool:
    return (
        _same_file(finding.file, label.file)
        and str(finding.category) in label.categories
        and (not check_lines or _lines_overlap(finding, label))
    )


def assign(findings: list, labels: list[Label], *, check_lines: bool) -> dict[int, int]:
    """Largest possible one-to-one matching, as {finding index: label index}.

    A greedy first-fit can undercount when one finding fits two labels, so this
    uses augmenting paths (cases hold a handful of findings, so cost is trivial).
    """
    fits = [
        [j for j, label in enumerate(labels) if matches(finding, label, check_lines=check_lines)]
        for finding in findings
    ]
    owner: dict[int, int] = {}  # label index -> finding index

    def augment(i: int, seen: set[int]) -> bool:
        for j in fits[i]:
            if j not in seen:
                seen.add(j)
                if j not in owner or augment(owner[j], seen):
                    owner[j] = i
                    return True
        return False

    for i in range(len(findings)):
        augment(i, set())
    return {i: j for j, i in owner.items()}


def score_case(findings: list, labels: list[Label], *, check_lines: bool) -> Counts:
    tp = len(assign(findings, labels, check_lines=check_lines))
    return Counts(tp=tp, fp=len(findings) - tp, fn=len(labels) - tp)


def metrics(counts: Counts, clean_cases: int, clean_cases_flagged: int) -> dict[str, float | int | None]:
    """Finding-level precision, recall, F1, false discovery rate, plus a case-level false-positive rate.

    false_discovery_rate = FP / (TP + FP) = 1 - precision: the share of reported findings that are wrong.
    false_positive_rate = clean cases with any finding / clean cases. A finding-level FPR would need a
    count of true negatives ("issues correctly not reported"), which does not exist, so negatives are
    counted per clean case instead. Extra findings on planted cases lower precision but not this rate.
    """

    def ratio(num: int, den: int) -> float | None:
        return round(num / den, 3) if den else None

    has_findings_and_labels = counts.tp + counts.fp and counts.tp + counts.fn
    return {
        "tp": counts.tp,
        "fp": counts.fp,
        "fn": counts.fn,
        "precision": ratio(counts.tp, counts.tp + counts.fp),
        "recall": ratio(counts.tp, counts.tp + counts.fn),
        # F1 from raw counts, not from rounded precision and recall.
        "f1": ratio(2 * counts.tp, 2 * counts.tp + counts.fp + counts.fn) if has_findings_and_labels else None,
        "false_discovery_rate": ratio(counts.fp, counts.tp + counts.fp),
        "false_positive_rate": ratio(clean_cases_flagged, clean_cases),
    }
