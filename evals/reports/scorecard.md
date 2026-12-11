# Scorecard (reference method)

Source: `20261211-150009.json`, model `gemini-3.1-flash-lite`, 36 LLM calls.

| Agent | Cases | Caught | Missed | Clean cases flagged | Precision | Recall | F1 |
|---|---|---|---|---|---|---|---|
| security | 12 | 7 | 0 | 0 / 5 | 100.0% | 100.0% | 100.0% |
| performance | 12 | 7 | 0 | 0 / 5 | 100.0% | 100.0% | 100.0% |
| code_quality | 12 | 7 | 0 | 0 / 5 | 100.0% | 100.0% | 100.0% |
| **overall** | 36 | 21 | 0 | 0 / 15 | 100.0% | 100.0% | 100.0% |

Overall false-positive rate: 0.0% of clean cases.

## The same agents, three ways of measuring

| Measure | Precision | Recall | F1 |
|---|---|---|---|
| 1. Reference method (table above) | 100.0% | 100.0% | 100.0% |
| 2. Strict, each agent on its own cases | 100.0% | 100.0% | 100.0% |
| 3. Strict, all agents on every case | 98.1% | 98.1% | 98.1% |

- **Reference method:** one point per case. Extra or wrong comments on a case with a planted bug are free.
- **Strict, own cases:** every comment is checked (file, line, category); each wrong or repeated one counts.
- **Strict, whole system:** the same check, with all three agents reviewing every case, as on a real pull request.

The lower rows are not a worse reviewer. They count mistakes the first row cannot see.
