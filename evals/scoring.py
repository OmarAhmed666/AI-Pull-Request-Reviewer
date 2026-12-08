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


def score_case(findings: list, labels: list[Label], *, check_lines: bool) -> Counts:
    unmatched = list(labels)
    tp = 0
    for finding in findings:
        hit = next((lbl for lbl in unmatched if matches(finding, lbl, check_lines=check_lines)), None)
        if hit is not None:
            unmatched.remove(hit)
            tp += 1
    return Counts(tp=tp, fp=len(findings) - tp, fn=len(unmatched))


def metrics(counts: Counts, clean_cases: int, clean_cases_flagged: int) -> dict[str, float | None]:
    """precision, recall, F1, and false-positive rate = share of clean cases with any finding."""

    def ratio(num: int, den: int) -> float | None:
        return round(num / den, 3) if den else None

    precision = ratio(counts.tp, counts.tp + counts.fp)
    recall = ratio(counts.tp, counts.tp + counts.fn)
    f1 = (
        round(2 * precision * recall / (precision + recall), 3)
        if precision and recall
        else (0.0 if precision is not None and recall is not None else None)
    )
    return {
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "false_positive_rate": ratio(clean_cases_flagged, clean_cases),
    }
