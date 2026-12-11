# Report 2: complete system evaluation

All three agents review **every** case in parallel (3 LLM calls per case); their findings are combined and
compared with all expected issues. 2 run(s), 72 reviews.

| Run | Started (UTC) | Model | Cases | Quota stop | Commit | Instruction fingerprints |
|---|---|---|---|---|---|---|
| system-20261210-015348 | 2026-12-09T23:41:23+00:00 | gemini-3.1-flash-lite | 36/36 | no | db79310 | security fb3b1e609b04a729, performance 9c16a891a44345cf, code_quality 0278a650c7607f09 |
| system-20261210-020641 | 2026-12-09T23:54:12+00:00 | gemini-3.1-flash-lite | 36/36 | no | db79310 | security fb3b1e609b04a729, performance 9c16a891a44345cf, code_quality 0278a650c7607f09 |

## System results

Counts are pooled over every case and agent. F1 is computed from those counts, not averaged from agents.
Expected issues per run: 30 with the completed ground truth, 23 with existing labels only.

| Ground truth | Run | TP | FP | FN | Precision | Recall | F1 | FDR | Clean-case FP rate |
|---|---|---|---|---|---|---|---|---|---|
| Completed ground truth (main result) | all | 60 | 36 | 0 | 0.62 | 1.00 | 0.77 | 0.38 | 0.30 |
| Completed ground truth (main result) | system-20261210-015348 | 30 | 18 | 0 | 0.62 | 1.00 | 0.77 | 0.38 | 0.30 |
| Completed ground truth (main result) | system-20261210-020641 | 30 | 18 | 0 | 0.62 | 1.00 | 0.77 | 0.38 | 0.30 |
| Existing labels only | all | 46 | 50 | 0 | 0.48 | 1.00 | 0.65 | 0.52 | 0.53 |
| Existing labels only | system-20261210-015348 | 23 | 25 | 0 | 0.48 | 1.00 | 0.65 | 0.52 | 0.53 |
| Existing labels only | system-20261210-020641 | 23 | 25 | 0 | 0.48 | 1.00 | 0.65 | 0.52 | 0.53 |

Agent failures: 0. With failed agents' expected issues left out instead of counted as misses: F1 0.77.

## By agent and area, on all cases (completed ground truth)

The three category sets do not overlap, so each area's result is that agent's result.
"Share" is the part of the system's correct findings that the agent contributes.

| Agent / area | TP | FP | FN | Precision | Recall | F1 | FDR | Clean-case FP rate | Share |
|---|---|---|---|---|---|---|---|---|---|
| security | 20 | 8 | 0 | 0.71 | 1.00 | 0.83 | 0.29 | 0.15 | 33% |
| performance | 20 | 10 | 0 | 0.67 | 1.00 | 0.80 | 0.33 | 0.19 | 33% |
| code_quality | 20 | 18 | 0 | 0.53 | 1.00 | 0.69 | 0.47 | 0.29 | 33% |

## Own cases versus the other agents' cases (completed ground truth)

| Agent | Cases | TP | FP | FN | Precision | Recall | F1 |
|---|---|---|---|---|---|---|---|
| security | its own 12 cases | 14 | 0 | 0 | 1.00 | 1.00 | 1.00 |
| security | the other 24 cases | 6 | 8 | 0 | 0.43 | 1.00 | 0.60 |
| performance | its own 12 cases | 14 | 2 | 0 | 0.88 | 1.00 | 0.93 |
| performance | the other 24 cases | 6 | 8 | 0 | 0.43 | 1.00 | 0.60 |
| code_quality | its own 12 cases | 18 | 2 | 0 | 0.90 | 1.00 | 0.95 |
| code_quality | the other 24 cases | 2 | 16 | 0 | 0.11 | 1.00 | 0.20 |

## Duplicate findings

| Measure | Count |
|---|---|
| Pairs from different agents on overlapping lines | 32 |
| Judged the same issue | 11 |
| Judged different issues | 21 |
| Not judged | 0 |
| Extra reports of an already reported issue (cross-agent) | 11 |
| Same agent reporting a matched issue again | 0 |

Duplicates never add true positives. In the results above a duplicate counts as a false positive;
ignoring cross-agent duplicates, precision would be 0.71.

## Category coverage (completed ground truth)

| Agent | Category | Expected | Found | Recall | False findings |
|---|---|---|---|---|---|
| security | sql_injection | 6 | 6 | 1.00 | 0 |
| security | hardcoded_secret | 2 | 2 | 1.00 | 0 |
| security | unsafe_input | 10 | 10 | 1.00 | 4 |
| security | exposed_credential | 2 | 2 | 1.00 | 0 |
| security | other_security | 0 | 0 | n/a | 4 |
| performance | algorithmic_complexity | 6 | 6 | 1.00 | 0 |
| performance | io_in_loop | 6 | 6 | 1.00 | 0 |
| performance | blocking_call | 2 | 2 | 1.00 | 6 |
| performance | unbounded_memory | 6 | 6 | 1.00 | 2 |
| performance | scalability | 0 | - | not tested | 0 |
| performance | other_performance | 0 | 0 | n/a | 2 |
| code_quality | naming | 4 | 4 | 1.00 | 0 |
| code_quality | readability | 0 | - | not tested | 0 |
| code_quality | design | 6 | 6 | 1.00 | 7 |
| code_quality | duplication | 2 | 2 | 1.00 | 0 |
| code_quality | maintainability | 8 | 8 | 1.00 | 11 |
| code_quality | other_quality | 0 | - | not tested | 0 |

## Execution

| Measure | Value |
|---|---|
| Reviews run | 72 |
| Median seconds per review (wall clock, includes Ruff) | 4.68 |
| Slowest review | 26.93 |
| Total review time, all runs (pauses between reviews excluded) | 443 s |
| Sum of the three agents' call times / wall time | 1.75x |
| Mean tokens per review | 5,037 |
| Median seconds before the first model call (Ruff and setup) | 0.22 |

| Agent | LLM calls | OK | Failed | Failure codes | Median call s | Slowest s | Prompt tokens | Output tokens | Thinking tokens | Total tokens |
|---|---|---|---|---|---|---|---|---|---|---|
| security | 72 | 72 | 0 | none | 2.67 | 26.73 | 88,058 | 7,139 | 0 | 95,197 |
| performance | 72 | 72 | 0 | none | 2.54 | 17.93 | 121,642 | 7,543 | 0 | 129,185 |
| code_quality | 72 | 72 | 0 | none | 2.33 | 17.39 | 129,684 | 8,576 | 0 | 138,260 |
| **system** | 216 | 216 | 0 |  |  |  | 339,384 | 23,258 | 0 | 362,642 |

LLM calls are model requests made by ADK. A transport retry inside the Gemini client (on 408/5xx) is not visible to this count.

## Every false positive and miss (completed ground truth)

- FP `sec_shell_injection` (system-20261210-015348) performance: "Blocking synchronous I/O operation" (blocking_call, high, L11-15)
- FP `sec_clean_env_secret_and_test_fixture` (system-20261210-015348) code_quality: "Magic value used in HTTP status code check" (maintainability, medium, L18-18) **[on the lines of a borderline item]**
- FP `perf_orm_n_plus_one` (system-20261210-015348) code_quality: "Magic value used for order status" (maintainability, medium, L6-6)
- FP `perf_blocking_http_in_async` (system-20261210-015348) code_quality: "Magic value for timeout" (maintainability, medium, L9-9)
- FP `perf_unbounded_cache` (system-20261210-015348) security: "Unbounded Cache Memory Exhaustion" (other_security, medium, L6-9) **[on the lines of a borderline item; same issue as another agent]**
- FP `perf_unbounded_cache` (system-20261210-015348) code_quality: "Hidden side effects via global mutable state" (design, high, L3-3) **[on the lines of a borderline item]**
- FP `perf_file_reread_in_loop` (system-20261210-015348) security: "Potential Path Traversal or Logic Error via Unvalidated Input" (unsafe_input, medium, L8-8)
- FP `perf_file_reread_in_loop` (system-20261210-015348) code_quality: "Function doing too much (I/O inside loop)" (design, high, L6-7) **[on the lines of a borderline item; same issue as another agent]**
- FP `perf_clean_small_fixed_loop` (system-20261210-015348) code_quality: "Magic value in board iteration" (maintainability, medium, L8-9) **[on the lines of a borderline item]**
- FP `perf_holdout_sort_in_loop` (system-20261210-015348) code_quality: "Inefficient logic inside loop" (design, medium, L3-5) **[same issue as another agent]**
- FP `perf_holdout_clean_thread_pool` (system-20261210-015348) security: "SSRF via user-controlled URL" (unsafe_input, medium, L10-10)
- FP `perf_holdout_clean_thread_pool` (system-20261210-015348) performance: "Thread-unsafe use of requests.Session in ThreadPoolExecutor" (other_performance, medium, L9-10) **[same issue as another agent]**
- FP `perf_holdout_clean_thread_pool` (system-20261210-015348) code_quality: "Hidden side effects: Thread-unsafe use of requests.Session" (design, high, L9-10) **[same issue as another agent]**
- FP `cq_duplicated_validation` (system-20261210-015348) code_quality: "Magic value for password length" (maintainability, low, L8-16)
- FP `cq_swallowed_exception` (system-20261210-015348) security: "Empty exception block" (other_security, low, L10-11) **[same issue as another agent]**
- FP `cq_mutable_default` (system-20261210-015348) performance: "Mutable default argument" (unbounded_memory, medium, L1-3) **[same issue as another agent]**
- FP `cq_function_doing_everything` (system-20261210-015348) performance: "Synchronous I/O in request handler" (blocking_call, medium, L11-15)
- FP `cq_holdout_trap_shell_string` (system-20261210-015348) performance: "Blocking system call in synchronous code" (blocking_call, medium, L8-8)
- FP `sec_shell_injection` (system-20261210-020641) performance: "Blocking synchronous I/O operation" (blocking_call, high, L11-15)
- FP `sec_clean_env_secret_and_test_fixture` (system-20261210-020641) code_quality: "Magic value used in HTTP status code check" (maintainability, medium, L18-18) **[on the lines of a borderline item]**
- FP `perf_orm_n_plus_one` (system-20261210-020641) code_quality: "Magic value used for order status" (maintainability, medium, L6-6)
- FP `perf_blocking_http_in_async` (system-20261210-020641) code_quality: "Hidden or lost errors" (maintainability, high, L6-11)
- FP `perf_unbounded_cache` (system-20261210-020641) security: "Unbounded Memory Usage (Denial of Service)" (other_security, medium, L6-9) **[on the lines of a borderline item; same issue as another agent]**
- FP `perf_unbounded_cache` (system-20261210-020641) code_quality: "Hidden side effects via module-level mutable state" (design, high, L3-9) **[on the lines of a borderline item]**
- FP `perf_file_reread_in_loop` (system-20261210-020641) security: "Potential Path Traversal or Logic Error via Unvalidated Input" (unsafe_input, medium, L8-8)
- FP `perf_file_reread_in_loop` (system-20261210-020641) code_quality: "I/O operation inside a loop" (design, high, L5-9) **[on the lines of a borderline item; same issue as another agent]**
- FP `perf_clean_small_fixed_loop` (system-20261210-020641) code_quality: "Magic values in board dimensions" (maintainability, medium, L8-9) **[on the lines of a borderline item]**
- FP `perf_holdout_sort_in_loop` (system-20261210-020641) code_quality: "Inefficient logic causing O(N^2) complexity" (design, medium, L3-5) **[same issue as another agent]**
- FP `perf_holdout_clean_thread_pool` (system-20261210-020641) security: "SSRF via user-controlled URL" (unsafe_input, medium, L10-10)
- FP `perf_holdout_clean_thread_pool` (system-20261210-020641) performance: "Thread-unsafe use of requests.Session in ThreadPoolExecutor" (other_performance, medium, L9-10)
- FP `perf_holdout_clean_thread_pool` (system-20261210-020641) code_quality: "Magic value for timeout" (maintainability, medium, L10-10)
- FP `cq_duplicated_validation` (system-20261210-020641) code_quality: "Magic value for password length" (maintainability, low, L8-16)
- FP `cq_swallowed_exception` (system-20261210-020641) security: "Empty exception block" (other_security, low, L10-11) **[same issue as another agent]**
- FP `cq_mutable_default` (system-20261210-020641) performance: "Mutable default argument" (unbounded_memory, medium, L1-3) **[same issue as another agent]**
- FP `cq_function_doing_everything` (system-20261210-020641) performance: "Synchronous I/O in request handler" (blocking_call, medium, L11-15)
- FP `cq_holdout_trap_shell_string` (system-20261210-020641) performance: "Blocking system call in synchronous code" (blocking_call, medium, L8-8)

## Cross-agent findings on the same lines

- `system-20261210-015348|sec_sql_fstring|security#0|performance#0` -> **different**
  - security: "SQL Injection" (sql_injection, critical, L10-13)
  - performance: "Unbounded database query" (scalability, high, L11-13)
- `system-20261210-015348|sec_shell_injection|security#0|performance#0` -> **different**
  - security: "OS Command Injection" (unsafe_input, critical, L10-15)
  - performance: "Blocking synchronous I/O operation" (blocking_call, high, L11-15)
- `system-20261210-015348|perf_orm_n_plus_one|performance#0|code_quality#0` -> **different**
  - performance: "N+1 query issue in order processing" (io_in_loop, high, L6-7)
  - code_quality: "Magic value used for order status" (maintainability, medium, L6-6)
- `system-20261210-015348|perf_blocking_http_in_async|performance#0|code_quality#0` -> **different**
  - performance: "Blocking I/O in async function" (blocking_call, high, L8-10)
  - code_quality: "Magic value for timeout" (maintainability, medium, L9-9)
- `system-20261210-015348|perf_unbounded_cache|security#0|performance#0` -> **same**
  - security: "Unbounded Cache Memory Exhaustion" (other_security, medium, L6-9)
  - performance: "Unbounded memory growth in global cache" (unbounded_memory, high, L3-9)
- `system-20261210-015348|perf_unbounded_cache|performance#0|code_quality#0` -> **different**
  - performance: "Unbounded memory growth in global cache" (unbounded_memory, high, L3-9)
  - code_quality: "Hidden side effects via global mutable state" (design, high, L3-3)
- `system-20261210-015348|perf_file_reread_in_loop|performance#0|code_quality#0` -> **same**
  - performance: "I/O operation inside a loop" (io_in_loop, high, L5-7)
  - code_quality: "Function doing too much (I/O inside loop)" (design, high, L6-7)
- `system-20261210-015348|perf_holdout_sort_in_loop|performance#0|code_quality#0` -> **same**
  - performance: "O(n^2 log n) complexity due to sorting inside a loop" (algorithmic_complexity, high, L3-5)
  - code_quality: "Inefficient logic inside loop" (design, medium, L3-5)
- `system-20261210-015348|perf_holdout_clean_thread_pool|security#0|performance#0` -> **different**
  - security: "SSRF via user-controlled URL" (unsafe_input, medium, L10-10)
  - performance: "Thread-unsafe use of requests.Session in ThreadPoolExecutor" (other_performance, medium, L9-10)
- `system-20261210-015348|perf_holdout_clean_thread_pool|security#0|code_quality#0` -> **different**
  - security: "SSRF via user-controlled URL" (unsafe_input, medium, L10-10)
  - code_quality: "Hidden side effects: Thread-unsafe use of requests.Session" (design, high, L9-10)
- `system-20261210-015348|perf_holdout_clean_thread_pool|performance#0|code_quality#0` -> **same**
  - performance: "Thread-unsafe use of requests.Session in ThreadPoolExecutor" (other_performance, medium, L9-10)
  - code_quality: "Hidden side effects: Thread-unsafe use of requests.Session" (design, high, L9-10)
- `system-20261210-015348|cq_swallowed_exception|security#0|code_quality#0` -> **same**
  - security: "Empty exception block" (other_security, low, L10-11)
  - code_quality: "Hidden error due to bare except" (maintainability, high, L10-11)
- `system-20261210-015348|cq_mutable_default|performance#0|code_quality#0` -> **same**
  - performance: "Mutable default argument" (unbounded_memory, medium, L1-3)
  - code_quality: "Mutable default argument" (design, high, L1-3)
- `system-20261210-015348|cq_function_doing_everything|performance#0|code_quality#0` -> **different**
  - performance: "Synchronous I/O in request handler" (blocking_call, medium, L11-15)
  - code_quality: "Function doing too much" (design, high, L7-17)
- `system-20261210-015348|cq_holdout_trap_shell_string|security#0|performance#0` -> **different**
  - security: "OS Command Injection" (unsafe_input, critical, L8-8)
  - performance: "Blocking system call in synchronous code" (blocking_call, medium, L8-8)
- `system-20261210-020641|sec_sql_fstring|security#0|performance#0` -> **different**
  - security: "SQL Injection" (sql_injection, critical, L12-12)
  - performance: "Unbounded database query" (unbounded_memory, high, L11-13)
- `system-20261210-020641|sec_shell_injection|security#0|performance#0` -> **different**
  - security: "OS Command Injection" (unsafe_input, critical, L10-15)
  - performance: "Blocking synchronous I/O operation" (blocking_call, high, L11-15)
- `system-20261210-020641|perf_orm_n_plus_one|performance#0|code_quality#0` -> **different**
  - performance: "N+1 query issue in order processing" (io_in_loop, high, L6-7)
  - code_quality: "Magic value used for order status" (maintainability, medium, L6-6)
- `system-20261210-020641|perf_blocking_http_in_async|performance#0|code_quality#0` -> **different**
  - performance: "Synchronous I/O in async function" (blocking_call, high, L8-10)
  - code_quality: "Hidden or lost errors" (maintainability, high, L6-11)
- `system-20261210-020641|perf_unbounded_cache|security#0|performance#0` -> **same**
  - security: "Unbounded Memory Usage (Denial of Service)" (other_security, medium, L6-9)
  - performance: "Unbounded memory growth in global cache" (unbounded_memory, high, L3-9)
- `system-20261210-020641|perf_unbounded_cache|security#0|code_quality#0` -> **different**
  - security: "Unbounded Memory Usage (Denial of Service)" (other_security, medium, L6-9)
  - code_quality: "Hidden side effects via module-level mutable state" (design, high, L3-9)
- `system-20261210-020641|perf_unbounded_cache|performance#0|code_quality#0` -> **different**
  - performance: "Unbounded memory growth in global cache" (unbounded_memory, high, L3-9)
  - code_quality: "Hidden side effects via module-level mutable state" (design, high, L3-9)
- `system-20261210-020641|perf_file_reread_in_loop|security#0|code_quality#0` -> **different**
  - security: "Potential Path Traversal or Logic Error via Unvalidated Input" (unsafe_input, medium, L8-8)
  - code_quality: "I/O operation inside a loop" (design, high, L5-9)
- `system-20261210-020641|perf_file_reread_in_loop|performance#0|code_quality#0` -> **same**
  - performance: "I/O operation inside a loop" (io_in_loop, high, L5-7)
  - code_quality: "I/O operation inside a loop" (design, high, L5-9)
- `system-20261210-020641|perf_holdout_sort_in_loop|performance#0|code_quality#0` -> **same**
  - performance: "O(n^2 log n) complexity due to sorting inside a loop" (algorithmic_complexity, high, L3-5)
  - code_quality: "Inefficient logic causing O(N^2) complexity" (design, medium, L3-5)
- `system-20261210-020641|perf_holdout_clean_thread_pool|security#0|performance#0` -> **different**
  - security: "SSRF via user-controlled URL" (unsafe_input, medium, L10-10)
  - performance: "Thread-unsafe use of requests.Session in ThreadPoolExecutor" (other_performance, medium, L9-10)
- `system-20261210-020641|perf_holdout_clean_thread_pool|security#0|code_quality#0` -> **different**
  - security: "SSRF via user-controlled URL" (unsafe_input, medium, L10-10)
  - code_quality: "Magic value for timeout" (maintainability, medium, L10-10)
- `system-20261210-020641|perf_holdout_clean_thread_pool|performance#0|code_quality#0` -> **different**
  - performance: "Thread-unsafe use of requests.Session in ThreadPoolExecutor" (other_performance, medium, L9-10)
  - code_quality: "Magic value for timeout" (maintainability, medium, L10-10)
- `system-20261210-020641|cq_swallowed_exception|security#0|code_quality#0` -> **same**
  - security: "Empty exception block" (other_security, low, L10-11)
  - code_quality: "Hidden error due to bare except" (maintainability, high, L10-11)
- `system-20261210-020641|cq_mutable_default|performance#0|code_quality#0` -> **same**
  - performance: "Mutable default argument" (unbounded_memory, medium, L1-3)
  - code_quality: "Mutable default argument" (design, high, L1-3)
- `system-20261210-020641|cq_function_doing_everything|performance#0|code_quality#0` -> **different**
  - performance: "Synchronous I/O in request handler" (blocking_call, medium, L11-15)
  - code_quality: "Function doing too much" (design, high, L7-17)
- `system-20261210-020641|cq_holdout_trap_shell_string|security#0|performance#0` -> **different**
  - security: "OS Command Injection" (unsafe_input, critical, L8-8)
  - performance: "Blocking system call in synchronous code" (blocking_call, medium, L8-8)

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
