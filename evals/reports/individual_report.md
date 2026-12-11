# Report 1: individual agent evaluation

Each agent runs **alone** on its own 12 cases (6 with planted issues, 4 clean, 2 added later), with its existing labels.
Source: `evals/results/20261210-014058.json`, model `gemini-3.1-flash-lite`, 36 LLM calls, started 2026-12-09T23:35:49+00:00.

## Results

| Agent | Cases | Failed | TP | FP | FN | Precision | Recall | F1 | FDR | Clean-case FP rate |
|---|---|---|---|---|---|---|---|---|---|---|
| security | 12 | 0 | 7 | 0 | 0 | 1.00 | 1.00 | 1.00 | 0.00 | 0.00 |
| performance | 12 | 0 | 7 | 2 | 0 | 0.78 | 1.00 | 0.88 | 0.22 | 0.20 |
| code_quality | 12 | 0 | 9 | 1 | 0 | 0.90 | 1.00 | 0.95 | 0.10 | 0.00 |

FDR (false discovery rate) = wrong findings / all findings = 1 - precision.
Clean-case FP rate = clean cases with at least one finding / clean cases.

## By category

| Agent | Category | Expected | Found | Recall | False findings |
|---|---|---|---|---|---|
| security | sql_injection | 1 | 1 | 1.00 | 0 |
| security | hardcoded_secret | 1 | 1 | 1.00 | 0 |
| security | unsafe_input | 4 | 4 | 1.00 | 0 |
| security | exposed_credential | 1 | 1 | 1.00 | 0 |
| security | other_security | 0 | - | not tested | 0 |
| performance | algorithmic_complexity | 2 | 2 | 1.00 | 0 |
| performance | io_in_loop | 2 | 2 | 1.00 | 1 |
| performance | blocking_call | 1 | 1 | 1.00 | 0 |
| performance | unbounded_memory | 2 | 2 | 1.00 | 0 |
| performance | scalability | 0 | - | not tested | 0 |
| performance | other_performance | 0 | 0 | n/a | 1 |
| code_quality | naming | 1 | 1 | 1.00 | 0 |
| code_quality | readability | 0 | - | not tested | 0 |
| code_quality | design | 3 | 3 | 1.00 | 0 |
| code_quality | duplication | 1 | 1 | 1.00 | 0 |
| code_quality | maintainability | 4 | 4 | 1.00 | 1 |
| code_quality | other_quality | 0 | - | not tested | 0 |

## Every false positive and miss

- `perf_blocking_http_in_async`: performance: "N+1 network requests" (io_in_loop, high, L8-10)
- `perf_holdout_clean_thread_pool`: performance: "Thread-unsafe use of requests.Session in ThreadPoolExecutor" (other_performance, medium, L9-10)
- `cq_duplicated_validation`: code_quality: "Magic value for password length" (maintainability, low, L8-16)

## Time

| Agent | Median seconds per case | Slowest |
|---|---|---|
| security | 1.6 | 7.4 |
| performance | 1.8 | 5.3 |
| code_quality | 4.0 | 7.6 |

Token counts are not available here: the individual pipeline does not record them. Report 2 has them.

## Reading these results

- On their own cases the agents find every planted issue, and security has no false findings.
- **Performance scored lower than in the previous run (precision 0.78, was 0.88) with nothing changed.** The new false
  finding reports the same HTTP loop a second time, as "N+1 network requests". This is run-to-run variation, and it
  shows that one run of 12 cases can move by 0.1.
- These cases were also used while tuning code quality, so its score here is optimistic. Report 2 shows what happens
  on cases the agents were not tuned on.
