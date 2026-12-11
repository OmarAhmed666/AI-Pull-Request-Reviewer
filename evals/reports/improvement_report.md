# Improvement report: before and after

Before: system-20261210-221244.json, system-20261210-223251.json, system-20261211-144838.json, system-20261211-145407.json.
After: system-20261211-152243.json, system-20261211-154834.json.
Same model and same expected issues (completed ground truth); counts are pooled over all runs.
The newest unseen cases were written before the latest changes and no rule was tuned on their results.

## The whole system

| Cases | When | TP | FP | FN | Precision | Recall | F1 | FDR | Clean-case FP rate |
|---|---|---|---|---|---|---|---|---|---|
| All 63 cases | before | 99 | 47 | 5 | 0.68 | 0.95 | 0.79 | 0.32 | 0.38 |
| All 63 cases | after | 102 | 2 | 2 | 0.98 | 0.98 | 0.98 | 0.02 | 0.00 |
| 36 original cases | before | 58 | 25 | 2 | 0.70 | 0.97 | 0.81 | 0.30 | 0.20 |
| 36 original cases | after | 60 | 2 | 0 | 0.97 | 1.00 | 0.98 | 0.03 | 0.00 |
| 13 cases added first | before | 21 | 12 | 3 | 0.64 | 0.88 | 0.74 | 0.36 | 0.50 |
| 13 cases added first | after | 22 | 0 | 2 | 1.00 | 0.92 | 0.96 | 0.00 | 0.00 |
| 14 newest unseen cases | before | 20 | 10 | 0 | 0.67 | 1.00 | 0.80 | 0.33 | 0.60 |
| 14 newest unseen cases | after | 20 | 0 | 0 | 1.00 | 1.00 | 1.00 | 0.00 | 0.00 |

## By agent (all cases)

| Agent | When | TP | FP | FN | Precision | Recall | F1 | FDR | Clean-case FP rate |
|---|---|---|---|---|---|---|---|---|---|
| security | before | 30 | 10 | 0 | 0.75 | 1.00 | 0.86 | 0.25 | 0.10 |
| security | after | 30 | 1 | 0 | 0.97 | 1.00 | 0.98 | 0.03 | 0.01 |
| performance | before | 28 | 6 | 4 | 0.82 | 0.88 | 0.85 | 0.18 | 0.06 |
| performance | after | 30 | 1 | 2 | 0.97 | 0.94 | 0.95 | 0.03 | 0.01 |
| code_quality | before | 41 | 31 | 1 | 0.57 | 0.98 | 0.72 | 0.43 | 0.31 |
| code_quality | after | 42 | 0 | 0 | 1.00 | 1.00 | 1.00 | 0.00 | 0.00 |

## Duplicates, scope check and failures

| When | Reviews | Duplicate reports | Unjudged pairs | Removed by the scope check | Removed that were real issues | Agent failures |
|---|---|---|---|---|---|---|
| before | 126 | 14 | 0 | 8 | 0 | 0 |
| after | 126 | 3 | 0 | 55 | 0 | 1 |

## Every false positive and miss after the fixes

- FP `cq_mutable_default` (system-20261211-152243) security: "Mutable default argument" (other_security, medium, L1-1)
- FP `cq_function_doing_everything` (system-20261211-152243) performance: "Synchronous I/O in request handler" (io_in_loop, medium, L11-15)
- MISS `new_city_search` (system-20261211-152243) performance: unbounded_memory L11-11
- MISS `new_city_search` (system-20261211-154834) performance: unbounded_memory L11-11

## What changed in this round

- **A code check for every reviewer** (`pr_previewer_agents/scope_check.py`). A finding is kept only if the code it cites
  really holds that kind of problem: for example, a magic value needs a number used in a calculation or threshold, an
  "unsafe input" finding needs a visible input source or a dangerous operation, and a blocking call needs an async
  function. Removed findings stay in the result with the reason. Nothing is removed when the surrounding code is not
  visible in the diff.
- **Two new code quality categories**, `magic_value` and `error_handling`, so the check knows what a finding claims.
  Existing labels now also accept them.
- Still three independent agents, three calls per review, no manager.

## How to read the numbers

- The checks were designed by looking at the mistakes on the first 49 cases, so those rows are **optimistic**.
- The 14 newest cases were written before the checks and no rule was tuned on their results, but the same author wrote
  both and knew the plan. They are not an independent test.
- The cases are small, single-file Python. A check can silence a real problem that no case contains, for example a
  design problem inside a short function, or an injection that reaches the code through a plain parameter.
- Security reports the swallowed signature check and code quality reports it too; the labels expect both, so it is
  counted as a repeated report but not as a mistake.
- One call of the 378 in the second "after" run was refused by the free quota (performance, last case).
