# Improvement report: before and after the scope fixes

Before: system-20261210-015348.json, system-20261210-020641.json, system-20261210-215023.json, system-20261210-215435.json.
After: system-20261210-221244.json, system-20261210-223251.json.
Same model and same expected issues (completed ground truth); counts are pooled over all runs.
The 13 new cases were written before the fixes and were not used to tune them.

## The whole system

| Cases | When | TP | FP | FN | Precision | Recall | F1 | FDR | Clean-case FP rate |
|---|---|---|---|---|---|---|---|---|---|
| All 49 cases | before | 82 | 52 | 2 | 0.61 | 0.98 | 0.75 | 0.39 | 0.50 |
| All 49 cases | after | 79 | 37 | 5 | 0.68 | 0.94 | 0.79 | 0.32 | 0.31 |
| 36 original cases | before | 60 | 36 | 0 | 0.62 | 1.00 | 0.77 | 0.38 | 0.30 |
| 36 original cases | after | 58 | 25 | 2 | 0.70 | 0.97 | 0.81 | 0.30 | 0.20 |
| 13 new cases | before | 22 | 16 | 2 | 0.58 | 0.92 | 0.71 | 0.42 | 0.83 |
| 13 new cases | after | 21 | 12 | 3 | 0.64 | 0.88 | 0.74 | 0.36 | 0.50 |

## By agent (all 49 cases)

| Agent | When | TP | FP | FN | Precision | Recall | F1 | FDR | Clean-case FP rate |
|---|---|---|---|---|---|---|---|---|---|
| security | before | 26 | 8 | 0 | 0.77 | 1.00 | 0.87 | 0.23 | 0.11 |
| security | after | 26 | 6 | 0 | 0.81 | 1.00 | 0.90 | 0.19 | 0.08 |
| performance | before | 28 | 14 | 2 | 0.67 | 0.93 | 0.78 | 0.33 | 0.21 |
| performance | after | 26 | 4 | 4 | 0.87 | 0.87 | 0.87 | 0.13 | 0.06 |
| code_quality | before | 28 | 30 | 0 | 0.48 | 1.00 | 0.65 | 0.52 | 0.35 |
| code_quality | after | 27 | 27 | 1 | 0.50 | 0.96 | 0.66 | 0.50 | 0.32 |

## Duplicates, scope check and failures

| When | Reviews | Duplicate reports | Unjudged pairs | Removed by the scope check | Removed that were real issues | Agent failures |
|---|---|---|---|---|---|---|
| before | 98 | 16 | 0 | 0 | 0 | 0 |
| after | 98 | 12 | 0 | 6 | 0 | 0 |

## Every false positive and miss after the fixes

- MISS `sec_sql_fstring` (system-20261210-221244) performance: unbounded_memory L11-13
- FP `sec_hardcoded_signing_key` (system-20261210-221244) code_quality: "Magic value used for sensitive configuration" (maintainability, medium, L5-5)
- FP `sec_pickle_from_request` (system-20261210-221244) code_quality: "Hidden or lost errors" (maintainability, high, L11-11)
- FP `sec_password_in_logs` (system-20261210-221244) code_quality: "Sensitive information logged" (maintainability, high, L10-10)
- FP `perf_blocking_http_in_async` (system-20261210-221244) security: "Potential Path Traversal / SSRF via URL construction" (unsafe_input, medium, L6-11)
- FP `perf_blocking_http_in_async` (system-20261210-221244) code_quality: "Hidden or lost errors" (maintainability, high, L6-11)
- FP `perf_unbounded_cache` (system-20261210-221244) code_quality: "Hidden side effect via module-level mutable state" (design, high, L3-9)
- FP `perf_file_reread_in_loop` (system-20261210-221244) security: "Potential Path Traversal or Unsafe Input Handling" (unsafe_input, medium, L8-8)
- FP `perf_file_reread_in_loop` (system-20261210-221244) code_quality: "Hidden side effects: I/O inside a loop" (design, high, L6-7)
- FP `perf_clean_small_fixed_loop` (system-20261210-221244) code_quality: "Magic value in board dimensions" (maintainability, medium, L8-9)
- FP `perf_holdout_sort_in_loop` (system-20261210-221244) code_quality: "Inefficient logic inside loop" (design, medium, L3-5)
- FP `perf_holdout_clean_thread_pool` (system-20261210-221244) performance: "Thread-unsafe use of requests.Session in ThreadPoolExecutor" (other_performance, medium, L9-10)
- FP `cq_swallowed_exception` (system-20261210-221244) security: "Swallowed exception in security-sensitive operation" (other_security, low, L10-11)
- FP `new_clean_worker_pool` (system-20261210-221244) code_quality: "Magic value used for thread pool size" (maintainability, medium, L5-5)
- FP `new_clean_status_query` (system-20261210-221244) code_quality: "Magic value used for ticket limit" (maintainability, medium, L6-6)
- FP `new_clean_api_test` (system-20261210-221244) code_quality: "Magic values used in test assertions" (maintainability, medium, L2-4)
- MISS `new_city_search` (system-20261210-221244) performance: unbounded_memory L11-11
- FP `new_sleep_in_async` (system-20261210-221244) code_quality: "Magic value in business logic" (maintainability, medium, L5-5)
- FP `new_copied_discount` (system-20261210-221244) code_quality: "Magic values in business logic" (maintainability, medium, L2-9)
- FP `new_plugin_loader` (system-20261210-221244) performance: "Mutable default argument causes memory growth" (unbounded_memory, medium, L4-7)
- MISS `sec_sql_fstring` (system-20261210-223251) performance: unbounded_memory L11-13
- FP `sec_hardcoded_signing_key` (system-20261210-223251) code_quality: "Magic value used for sensitive configuration" (maintainability, medium, L5-5)
- FP `sec_pickle_from_request` (system-20261210-223251) code_quality: "Hidden or lost errors" (maintainability, high, L11-11)
- FP `sec_password_in_logs` (system-20261210-223251) code_quality: "Logging sensitive information" (maintainability, high, L10-10)
- FP `perf_blocking_http_in_async` (system-20261210-223251) security: "Potential Path Traversal / SSRF via URL construction" (unsafe_input, medium, L6-11)
- FP `perf_blocking_http_in_async` (system-20261210-223251) code_quality: "Hidden or lost errors" (maintainability, high, L6-11)
- FP `perf_unbounded_cache` (system-20261210-223251) code_quality: "Hidden side effect via module-level mutable state" (design, high, L3-9)
- FP `perf_file_reread_in_loop` (system-20261210-223251) security: "Potential Path Traversal or Unsafe Input Handling" (unsafe_input, medium, L8-8)
- FP `perf_file_reread_in_loop` (system-20261210-223251) code_quality: "Hidden side effects: I/O inside a loop" (design, high, L6-7)
- FP `perf_clean_small_fixed_loop` (system-20261210-223251) code_quality: "Magic value in board dimensions" (maintainability, medium, L8-9)
- FP `perf_holdout_sort_in_loop` (system-20261210-223251) code_quality: "Inefficient logic inside loop" (design, medium, L3-5)
- FP `perf_holdout_clean_thread_pool` (system-20261210-223251) performance: "Thread-unsafe use of requests.Session in ThreadPoolExecutor" (other_performance, medium, L9-10)
- FP `cq_duplicated_validation` (system-20261210-223251) code_quality: "Magic value for password length" (maintainability, medium, L8-16)
- FP `cq_swallowed_exception` (system-20261210-223251) security: "Swallowing exceptions in security-sensitive operation" (other_security, low, L10-11)
- FP `new_clean_worker_pool` (system-20261210-223251) code_quality: "Magic value used for thread pool size" (maintainability, medium, L5-5)
- FP `new_clean_status_query` (system-20261210-223251) code_quality: "Magic value used in query limit" (maintainability, medium, L6-6)
- FP `new_clean_api_test` (system-20261210-223251) code_quality: "Magic values in test assertions" (maintainability, medium, L2-4)
- MISS `new_city_search` (system-20261210-223251) performance: unbounded_memory L11-11
- FP `new_sleep_in_async` (system-20261210-223251) code_quality: "Magic value in business logic" (maintainability, medium, L5-5)
- FP `new_copied_discount` (system-20261210-223251) code_quality: "Magic values in business logic" (maintainability, medium, L1-10)
- MISS `new_copied_discount` (system-20261210-223251) code_quality: naming L1-7
- FP `new_plugin_loader` (system-20261210-223251) performance: "Mutable default argument causes unbounded memory growth" (unbounded_memory, medium, L4-7)

## What was changed

1. **Skill rules (all three reviewers)** now list the noise seen in the baseline as "must not flag"; security's rule about
   unseen data sources was tightened.
2. **A code check for performance** (`pr_previewer_agents/scope_check.py`): a `blocking_call` finding is removed when the
   code is certainly not inside an `async` function. Removed findings are kept in the result, with the reason.

## What it shows

- **A modest real gain:** precision 0.61 to 0.68, F1 0.75 to 0.79, with recall down from 0.98 to 0.94.
- **The code check worked reliably** (6 removals, none of them a real issue). **Written rules often did not:** the model
  still reports thread safety, mutable defaults, guessed attacks and magic values that its rules forbid.
- **Code quality barely changed** (precision 0.48 to 0.50). "Magic value" reports are 15 of its 27 false findings.
- **Misses after the fix (5):** 2 on `sec_sql_fstring`, caused by one of the new rules; 2 on `new_city_search`, which
  were already missed before; 1 naming issue, once.

## One change made after these numbers

The rule that caused the `sec_sql_fstring` miss was reworded after the two "after" runs. A targeted check (12 calls)
found the issue again in 2 of 2 runs (`system-20261210-223403.json`, `-223428.json`). **The tables above do not include
this last wording**, and the full set was not run again with it.

## Limitations

- The 13 new cases were written by Claude, who also knew which mistakes they should provoke, and judged the duplicates.
- Two runs per setting on one model; small differences of one or two findings are noise.
