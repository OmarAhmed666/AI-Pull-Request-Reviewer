# Evaluation of the PR Reviewer

This folder measures how good the three reviewers are: **security**, **performance** and **code quality**.
Each one reads the same pull request diff on its own and returns a list of findings. There is no manager and no
fourth model call: one review is exactly 3 calls.

## In one picture

```
test case (code before + after)  ->  diff  ->  agents  ->  findings  ->  compare with the expected issues  ->  scores
```

The test cases are small Python changes. Each one has a list of the issues a good reviewer should report. A
"clean" case has none, so any comment on it is a mistake.

## The scores

| Word | Meaning |
|---|---|
| TP | a correct finding |
| FP | a wrong or repeated finding |
| FN | an expected issue that was missed |
| Precision | of all findings, how many are correct |
| Recall | of all expected issues, how many were found |
| F1 | one number combining precision and recall |
| Clean-case FP rate | clean cases that got any comment |

A finding is **correct** when its file, its category and its lines (within 1 line) match an expected issue. Each
expected issue can be matched once. The overall score is computed from all counts together, not by averaging the
agents.

## Three ways of measuring

| Measure | What it checks |
|---|---|
| Case level (`scorecard.py`) | did the agent notice the planted problem? Extra comments are free |
| Strict, each agent alone (`run_evals.py`) | every comment on the agent's own cases |
| Strict, whole system (`run_system_eval.py`) | all three agents on every case, every comment checked |

The case-level method is the lenient one used by many student projects. **The whole-system number is the one that
matches real use**, because on a real pull request all three agents read the same code.

## How the scores improved

All runs use `gemini-3.1-flash-lite`. Whole-system results:

| Step | What changed | Cases | Precision | Recall | F1 |
|---|---|---|---|---|---|
| Baseline | prompts, skills and Ruff hints | 36 | 0.62 | 1.00 | 0.77 |
| Round 1, before | same agents, 13 harder cases added | 49 | 0.61 | 0.98 | 0.75 |
| Round 1, after | clearer "do not report" rules + one code check | 49 | 0.68 | 0.94 | 0.79 |
| Round 2, before | same agents, 14 unseen cases added | 63 | 0.68 | 0.95 | 0.79 |
| Round 2, after | code checks for all three agents | 63 | **0.98** | **0.98** | **0.98** |

On the 14 unseen cases alone, precision went from 0.67 to 1.00 with recall 1.00.

### What was wrong at the start

Each agent was accurate on its own kind of problem, but also commented outside its job. For example, code quality
reported timeouts and status codes as "magic values", security guessed about attacks it could not see, and
performance reported "blocking calls" in code that was not async.

### What fixed it, step by step

1. **Line numbers on the diff** (`pr_previewer_agents/diff_format.py`), so findings point at the right lines.
2. **A skill per agent** with a "what to report" and a "must not report" list.
3. **Ruff hints** for performance and code quality.
4. **Clearer rules** after reading the mistakes. This helped only a little: the model often ignored them.
5. **Code checks** (`pr_previewer_agents/scope_check.py`). This made the large difference. After the model answers,
   Python keeps a finding only if the cited code really holds that kind of problem. Examples:
   - a *magic value* needs a number used in a calculation or a limit;
   - an *unsafe input* finding needs a visible input source or a dangerous operation;
   - a *blocking call* needs an `async` function;
   - an *error handling* finding needs code that catches an error.

   Removed findings are kept in the result with the reason. When the diff does not show the surrounding code
   completely, nothing can be proved and the finding is kept.
6. **Two new code quality categories** (`magic_value`, `error_handling`), so the check knows what a finding claims.

## Read the numbers with care

- The code checks were designed by looking at the mistakes on the first 49 cases, so **0.98 is optimistic**.
- The 14 unseen cases were written before the checks, but by the same author. They are not an independent test.
- The cases are small, single-file Python files. Real pull requests are larger and often show only parts of a file,
  where the code checks cannot run. Expect lower scores there.
- The expected issues and the duplicate judgments were written by one reviewer (an AI assistant).

## Real pull requests

The test cases are new files, so Python can read them whole. A real diff usually shows only pieces of a file. On six
recent pull requests from Flask, HTTPX and Requests, **only 2 of 8 changed Python files could be read** (both version
files). For the other files there are no Ruff hints and the code checks do not run, so the 0.98 above does not apply
to them. Reading the full new version of each changed file would be needed for that; it is not built yet.

`run_real_prs.py` runs the three agents on public pull requests and records what they say, for a person to judge:

```powershell
python -m evals.run_real_prs pallets/flask#6133 psf/requests#6767
```

The diff is untrusted input: it is parsed, never executed, and file paths that leave the temporary folder are skipped.

## Files

| File | What it does |
|---|---|
| `cases_security.py`, `cases_performance.py`, `cases_code_quality.py` | 12 cases for each agent |
| `cases_holdout.py`, `cases_holdout2.py` | 13 and 14 extra cases with expected issues for all agents |
| `system_labels.py` | extra expected issues, needed when every agent reads every case |
| `dataset.py` | turns a case into a diff and finds the expected lines |
| `scoring.py` | matches findings with expected issues and computes the scores |
| `run_evals.py` | each agent alone |
| `run_system_eval.py` | all three agents together, with time and tokens |
| `system_report.py` | writes the reports; makes no model calls |
| `scorecard.py` | the case-level table |
| `run_real_prs.py` | the three agents on real public pull requests |
| `system_adjudications.json` | which findings from two agents describe the same problem |
| `results/` | the saved answers of every run |
| `reports/` | the reports built from those answers |
| `test_*.py` | offline tests of the scoring |

## How to run

From the repository root, with `GOOGLE_API_KEY` and `LLM_MODEL` set in `pr_previewer_agents/.env`.

Each agent alone (36 calls):

```powershell
python -m evals.run_evals
```

The whole system on all 63 cases (189 calls for each run):

```powershell
python -m evals.run_system_eval --set all
```

Build the case-level table from a saved run (no calls):

```powershell
python -m evals.scorecard evals/results/20261211-150009.json
```

Compare saved runs before and after a change (no calls):

```powershell
python -m evals.system_report --before evals/results/system-20261211-144838.json --after evals/results/system-20261211-152243.json
```

Offline tests (no calls):

```powershell
$env:LLM_MODEL="test-model"; python -m unittest evals.test_evals evals.test_system_eval pr_previewer_agents.test_scope_check pr_previewer_agents.test_parallel_review
```

The runs use the free Gemini quota. They stop at the first "quota exhausted" error and never retry it.
