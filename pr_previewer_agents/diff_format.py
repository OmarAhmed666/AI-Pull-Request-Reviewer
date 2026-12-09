"""Give the reviewers line numbers they can copy instead of compute.

Models are unreliable at counting lines from hunk headers, and evals score
findings by file + line. So every line inside a hunk gets a number column
with its line number in the new version of the file:

    @@ -4,2 +4,3 @@
        4 | def greet(name):
          |-    return 'Hello'
        5 |+    return 'Hello ' + name

Removed lines no longer exist in the new file, so they get no number.
"""

import re

HUNK_HEADER = re.compile(r"^@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
NUMBER_WIDTH = 5


def number_diff_lines(diff: str) -> str:
    out: list[str] = []
    new_line = old_left = new_left = 0

    for line in diff.splitlines():
        if line.startswith("diff --git "):  # never hunk content; recovers from a miscounted header
            old_left = new_left = 0
        in_hunk = old_left > 0 or new_left > 0
        header = HUNK_HEADER.match(line)
        if header:
            old_left = int(header.group(1) or 1)
            new_line = int(header.group(2))
            new_left = int(header.group(3) or 1)
            out.append(line)
        elif not in_hunk or line.startswith("\\"):  # file headers, "\ No newline at end of file"
            out.append(line)
        elif line.startswith("-"):
            out.append(f"{'':>{NUMBER_WIDTH}} |{line}")
            old_left -= 1
        else:  # "+", " " context, or an empty context line whose space was stripped
            out.append(f"{new_line:>{NUMBER_WIDTH}} |{line}")
            new_line += 1
            new_left -= 1
            if not line.startswith("+"):
                old_left -= 1

    return "\n".join(out) + ("\n" if diff.endswith("\n") else "")
