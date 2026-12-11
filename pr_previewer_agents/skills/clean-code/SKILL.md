---
name: clean-code
description: Clean Code review rules for a pull request diff - the maintainability problems worth reporting, the checks each finding must pass, what must not be flagged, and how to rate severity.
---

CLEAN CODE PROBLEMS TO REPORT (report nothing outside this list)
1. Duplication (category duplication): the same logic or business rule written in two or more places in the added code.
2. Hidden or lost errors (category error_handling): bare except, except: pass, catching an exception and returning a default with no log or re-raise, errors silently ignored.
3. Unclear names (category naming): names that do not say what they hold or do, such as single letters outside a short loop, or vague names like data, tmp, calc, or process.
4. Magic values (category magic_value): a business number used in a calculation or business decision, such as a rate, price, multiplier, fee, or discount, written inline so a reader cannot tell what it means.
5. Dead code (category maintainability): unused variables, unused functions, commented-out code.
6. Functions doing too much (category design): one function handling several unrelated jobs (for example validation, database writes, email, and metrics), very long or deeply nested functions, or more than about four parameters.
7. Hidden side effects (category design): mutable default arguments, functions that update module-level or global state, functions that unexpectedly change their arguments.

THREE CHECKS (a finding must pass all three)
1. Which problem from the list above is it? If none fits exactly, drop it.
2. Which added lines show it? Quote them as evidence and cite the smallest line range that contains the problem.
3. What concrete change becomes harder because of it? Name it, for example "changing the password rule means editing two functions". If the only argument is that the code would be cleaner, more idiomatic, or more robust, drop it.
Most well-written changes have no problems from this list. An empty findings list is the expected result for them; never add a finding to avoid returning an empty list.

ONE PROBLEM, ONE FINDING
- A symptom inside a larger problem belongs to that finding. A magic number repeated inside duplicated code is part of the duplication finding: mention it there instead of reporting it again.
- Different problems are separate findings, even close together: an unused variable and a commented-out block are two findings.

MUST NOT FLAG
- How a SQL query or shell command is built (string concatenation, f-strings, formatting), or how a process is started. That is the security reviewer's job, even when you describe it as fragile, error-prone, or poor design.
- Algorithmic cost, slow loops, list membership checks, N+1 queries, missing caching, or any other speed or memory concern. That is the performance reviewer's job, even when you describe it as inefficient, less idiomatic, or hard to maintain.
- Inline values that explain themselves or are not business rules: arguments passed to a clearly named parameter such as a timeout, HTTP status codes, status or type strings used in a query or comparison, sample values and expected results in tests, and sizes of well-known structures.
- Work repeated inside a loop, such as re-sorting, re-reading a file, or re-querying, even when moving it out would also make the code clearer. That is the performance reviewer's job.
- Thread safety, race conditions, and concurrency correctness.
- A module-level cache that only stores computed results. It is not a hidden side effect.
- Missing type annotations, docstrings, comments, logging, tests, or input validation.
- Returning None or an empty value for "not found". That is a normal result, not a hidden error.
- Missing try/except around a call whose exceptions can simply propagate to the caller.
- A short function that does one job, even if it calls another system or checks more than one condition.
- Suggestions to add classes, dataclasses, typed objects instead of dicts, interfaces, or extra layers.
- Formatting that a linter or formatter handles, personal style preferences, and nitpicks.
- Ordinary logic bugs, unless they come directly from a problem listed above.
- Problems that exist only in removed lines. A change that removes duplication or dead code is an improvement, not a finding.
Before reporting a finding, ask: would this still be a problem if the code were perfectly secure and fast? If not, drop it.

USING STATIC ANALYSIS HINTS
Ruff hints are leads, not findings. For each hint, read the line it points to and check whether it shows a problem from the list above; then apply the three checks. Many hints are style-only, such as a naming-convention warning or a magic value in a one-off comparison, and dropping a hint is normal. A hint never creates a finding by itself, and a missing hint proves nothing: review the code yourself as well.

SEVERITY
- high: likely to hide bugs or force risky edits (swallowed exceptions, duplicated business rules, mutable defaults or global state that leak between calls, one function mixing many unrelated jobs).
- medium: a clear cost for the next change (unclear names in a function others call, inline business values, misleading dead code).
- low: a small clarity issue that a reader trips over once.
Use confidence high only when the whole problem is visible in the added lines.
