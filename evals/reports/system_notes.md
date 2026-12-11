## What the results mean

**The system finds everything in this test set, but more than a third of what it says is wrong or repeated.**
Recall is 1.00; precision is 0.62. Both runs gave the same totals (30 correct, 18 false each).

**The weakness is staying in scope.** Each agent is accurate on the cases written for it and much less accurate on the
others, which none of them had been tuned on. A real pull request is always a mix, so the second kind of number is the
more realistic one.

The 36 false findings over two runs:

| Agent | False | What they are |
|---|---|---|
| Code quality | 18 | 10 "magic value" reports; 4 performance problems (its skill forbids these); 2 about the module-level cache; 1 thread safety; 1 missing error handling |
| Performance | 10 | 6 "blocking call" in code that is not async (its skill lists blocking calls inside async code only); 2 thread safety (its skill forbids this); 2 mutable default argument (a code quality issue) |
| Security | 8 | 2 speculative SSRF; 2 speculative unvalidated input; 2 repeat the unbounded cache; 2 repeat the bare except |

11 of the 36 are duplicates of an issue another agent already reported.

Some "false" findings are debatable: the status code `401`, the board size written twice, and the module-level cache
are on the borderline list. A reasonable reviewer could accept them. The tag "on the lines of a borderline item" in the
list above is automatic (same lines and category), so it also marks a few findings that are about something else.

## Limitations

- **The test set is small and easy:** 36 short, single-file, textbook-style Python cases. Perfect recall means the set
  cannot show any recall problem. Large or multi-file pull requests are not tested.
- **One author for everything:** Claude wrote the cases, both sets of labels, and the duplicate judgments. Nobody has
  reviewed them independently.
- **The cross-scope labels were added for this experiment**, before any system run, but after the individual runs had
  been seen. The "existing labels only" rows show the result without them (F1 0.65).
- **Matching is by file, line and category.** It does not check whether the explanation or the suggested fix is correct,
  and it does not evaluate severity. A right finding under another category counts as wrong.
- **Duplicates are only searched among findings on overlapping lines.**
- **Two runs, one model** (`gemini-3.1-flash-lite`). Latency depends on the free tier, and transport retries inside the
  Gemini client are not counted.
- **Several detailed categories have no test case:** `scalability`, `readability`, `other_*`.
- **Merging happens only in this evaluation.** The reviewer itself still returns three separate lists.
