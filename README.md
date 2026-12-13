# AI Pull Request Reviewer

[![CI](https://github.com/OmarAhmed666/AI-Pull-Request-Reviewer/actions/workflows/ci.yml/badge.svg)](https://github.com/OmarAhmed666/AI-Pull-Request-Reviewer/actions/workflows/ci.yml)

A personal project: paste a public GitHub pull request link and three AI reviewers (**security**, **performance** and
**code quality**) read the same changes at the same time. Their findings are shown side by side, each with the file,
lines, quoted code, explanation and a suggested fix.

Built with **Google ADK** and the **Gemini free tier**, on a budget of $0.

## 🔗 Live demo: [pr-reviewer-multi-agents-system.vercel.app](https://pr-reviewer-multi-agents-system.vercel.app)

To try it, paste this [demo pull request](https://github.com/OmarAhmed666/AI-Pull-Request-Reviewer/pull/3). Its bugs
were planted on purpose:

```
https://github.com/OmarAhmed666/AI-Pull-Request-Reviewer/pull/3
```

The demo runs on a free AI quota. If a reviewer says the quota is used up, try again later.

**Contents:** [The idea](#the-idea) · [Architecture](#architecture) · [Evaluation](#evaluation) ·
[Tools and frameworks](#tools-and-frameworks) · [Run it](#run-it) · [Limits and next steps](#limits-and-next-steps)

## The idea

One general "review my code" prompt tends to mix everything together and comment on whatever it notices. This project
splits the work into three narrow reviewers that are each told what to report **and what not to report**, and then
checks their answers with ordinary Python code.

Design rules:

- **One review is exactly 3 model calls.** No manager, router or summarizing agent.
- **The reviewers are independent.** None of them sees another's answer.
- **Structured output only.** Each reviewer returns a validated schema, never free text to be parsed.
- **No overall score or verdict.** The findings are the product; a person decides.
- **Free only.** No paid model, no billing account, no automatic retry when the quota is used up.

## Architecture

```mermaid
flowchart LR
    U[Web page] -->|pull request link| API[FastAPI]
    API -->|diff, fetched once| GH[(GitHub API)]
    API --> P[Prepare: skip lock and<br/>generated files, cap size,<br/>number the lines]
    P --> R[Ruff hints]
    subgraph ADK [Google ADK ParallelAgent]
        S[Security agent]
        Pf[Performance agent]
        Q[Code quality agent]
    end
    P --> S
    P --> Pf
    P --> Q
    R -.hints.-> Pf
    R -.hints.-> Q
    S --> C[Code check of each finding]
    Pf --> C
    Q --> C
    C -->|three reports| U
```

### What happens in one review

1. **Fetch.** The link is validated and the diff is downloaded once. Private repositories are refused.
2. **Prepare.** Lock, generated and binary files are skipped. Very large diffs are cut, and the page says so. Every line
   gets its number, so findings can point at the right place.
3. **Hints.** The new version of each changed Python file is downloaded so that Ruff, a static analysis tool, can read
   it whole. Its hints go to the performance and code quality reviewers. The reviewers still receive only the diff, and
   the code is parsed, never executed.
4. **Review.** ADK runs the three agents in parallel. Each has its own instructions, its own *skill* (review knowledge
   in a `SKILL.md` folder) and its own report schema.
5. **Check.** Python keeps a finding only if the cited code can really hold that kind of problem. For example, a
   "blocking call" needs an `async` function. Removed findings are listed with the reason.
6. **Show.** Each reviewer has its own panel and status. If one fails, the other two are still shown.

| Reviewer | Looks for |
|---|---|
| Security | SQL injection, hardcoded secrets, unsafe input, exposed credentials |
| Performance | costly algorithms, database or network calls in loops, blocking calls, unbounded memory use |
| Code quality | naming, readability, design, duplication, magic values, error handling |

The skills are loaded into each agent's instructions instead of being offered as an ADK tool, because a tool call would
add a model call to every review.

### Folders

| Folder | What is in it |
|---|---|
| `app/` | web service, GitHub fetcher, usage limits, web page |
| `pr_previewer_agents/` | the three agents, their skills, schemas, Ruff step, code checks, parallel execution |
| `evals/` | test cases, scoring, saved runs and reports ([details](evals/README.md)) |

## Evaluation

The reviewers were measured before being trusted. A test case is a small Python change with a list of the problems a
good reviewer should report. A "clean" case has none, so any comment on it is a mistake.

A finding counts as **correct** only when its file, category and lines (within 1 line) match an expected problem.
All runs use `gemini-3.1-flash-lite`.

### The improvement, step by step

All three agents review every case, as they would on a real pull request.

| Step | What changed | Cases | Precision | Recall | F1 |
|---|---|---|---|---|---|
| Baseline | prompts, skills and Ruff hints | 36 | 0.62 | 1.00 | 0.77 |
| Round 1, before | 13 harder cases added | 49 | 0.61 | 0.98 | 0.75 |
| Round 1, after | clearer "do not report" rules and one code check | 49 | 0.68 | 0.94 | 0.79 |
| Round 2, before | 14 unseen cases added | 63 | 0.68 | 0.95 | 0.79 |
| Round 2, after | code checks for all three agents | 63 | **0.98** | **0.98** | **0.98** |

### Before and after, per agent (63 cases)

| Agent | Precision | Recall | F1 |
|---|---|---|---|
| Security | 0.75 → 0.97 | 1.00 → 1.00 | 0.86 → 0.98 |
| Performance | 0.82 → 0.97 | 0.88 → 0.94 | 0.85 → 0.95 |
| Code quality | 0.57 → 1.00 | 0.98 → 1.00 | 0.72 → 1.00 |

False positives fell from 47 to 2, and clean cases that received any comment fell from 38% to 0%.

### What made the difference

1. **Numbered diff lines**, so findings point at the right lines.
2. **A skill per agent** with a "what to report" and a "must not report" list.
3. **Ruff hints** for performance and code quality.
4. **Clearer rules** written after reading the mistakes. This helped only a little, because the model often ignored them.
5. **Code checks after the model answers.** This made the large difference.
6. **Two new categories** (`magic_value`, `error_handling`), so the check knows what a finding claims.

The main problem at the start was that each agent commented outside its own job: code quality called timeouts "magic
values", security guessed about attacks it could not see, and performance reported blocking calls in code that was not
asynchronous.

### Comparison with a reference project

[Ahmed3280/PR_Reviewer](https://github.com/Ahmed3280/PR_Reviewer) is a similar project built with LangGraph, with a
manager step that gives a verdict. It counts one point per test case and ignores extra comments on a case with a planted
problem. The same lenient method was applied here:

| | Reference project (its README) | This project |
|---|---|---|
| Cases | 34 (25 planted, 9 clean) | 36 (21 planted, 15 clean) |
| Security F1 | 100% | 100% |
| Third agent F1 | Style 100% | Code quality 100% |
| Remaining agent F1 | Tests 85.7% | Performance 100% |
| Clean cases flagged | 1 of 9 (11.1%) | 0 of 15 |

**This is not a head-to-head result.** The test cases, one of the three agents and the model are different. The same
answers of this project also score 98% under the strict method that checks every comment, which is the more useful
number.

### Read the numbers with care

- The code checks were designed after looking at the mistakes on the first 49 cases, so **0.98 is optimistic**.
- The test cases are small single-file Python files, written by the same author as the checks. An AI assistant wrote
  the expected issues and judged which reports were duplicates. They are not an independent test.

### Real pull requests

Six recent pull requests from Flask, Requests, HTTPX and Typer were reviewed (18 model calls, no failures):

- The reviewers made **4 comments** in total, and no security comment.
- A first, AI-assisted reading found all four **doubtful**: calling a shared helper was reported as duplication,
  ordinary waiting for data as a possible blocking problem, and thin forwarding methods as duplicated logic. A
  maintainer has not judged them.
- **None of the 17 changed Python files could be read in full** from the diff, so there were no Ruff hints and the code
  checks did not run.

**Fix since that run:** the app now downloads the full new version of each changed Python file for Ruff and the code
checks (the reviewers still receive only the diff). In one rerun of the same six pull requests all 17 files were read,
2 comments were shown and 2 were removed by the code checks. The model's answers vary between runs, and nobody has
verified which comments were right.

So the scores above describe small test files. They should not be expected on large real projects yet.

## Tools and frameworks

| Purpose | Used |
|---|---|
| Language | Python 3.12 |
| Agents | Google ADK 2.15.1 (`ParallelAgent`, `LlmAgent`, skills) |
| Model | Gemini API free tier, `gemini-3.1-flash-lite` |
| Structured reports | Pydantic |
| Static analysis | Ruff (Pylint was measured and dropped: no gain in recall, more false positives) |
| Web service | FastAPI, Uvicorn, httpx |
| Web page | plain HTML, CSS and JavaScript, no build step; Google Sans Flex font, served by the app |
| Hosting | Vercel (free Hobby plan) |
| Packaging and checks | Docker, GitHub Actions, 60 offline tests with `unittest` |
| Development assistant | Claude Code |

`ParallelAgent` is deprecated in ADK. It was chosen on purpose, pinned to one version and kept in its own module so it
can be replaced.

## Run it

```powershell
pip install -r requirements.txt
```

Put a Gemini API key (from AI Studio, without billing) and the model in `pr_previewer_agents/.env`, which Git and
Docker ignore:

```
GOOGLE_API_KEY=your_key
LLM_MODEL=gemini-3.1-flash-lite
```

```powershell
python -m uvicorn app.main:app
```

Then open http://127.0.0.1:8000.

With Docker:

```powershell
docker build -t pr-reviewer .
```

```powershell
docker run --rm -p 8000:8000 -e GOOGLE_API_KEY -e LLM_MODEL pr-reviewer
```

### Settings

| Variable | Needed | Meaning |
|---|---|---|
| `GOOGLE_API_KEY` | yes | Gemini API key |
| `LLM_MODEL` | yes | an exact model ID (no `-latest` names) |
| `GITHUB_TOKEN` | no | raises GitHub's request limit; private repositories are still refused |
| `MAX_DIFF_CHARS` | no | size cap of a diff, default 50000 |
| `REVIEW_TIMEOUT_SECONDS` | no | default 120 |
| `PORT` | no | port inside the container, default 8000 |
| `REVIEWS_PER_VISITOR_PER_HOUR` | no | default 5 |
| `REVIEWS_PER_DAY` | no | for everyone together, default 100 |
| `MAX_CONCURRENT_REVIEWS` | no | default 2 |
| `TRUSTED_PROXY_COUNT` | no | proxies in front of the service, default 0 |

### Deploy on Vercel

Import the repository on [vercel.com](https://vercel.com), choose the **FastAPI** preset (Vercel finds `app/main.py` by
itself), add `GOOGLE_API_KEY`, `LLM_MODEL` and `TRUSTED_PROXY_COUNT=1` under **Settings → Environment Variables**, then
deploy. The app does not start without `LLM_MODEL`, and new variables apply only after a redeploy.

## Safety

- The diff is untrusted input: it is parsed, never executed, and shown on the page as plain text only, under a strict
  Content-Security-Policy.
- Keys are read from environment variables and are not in the code or the Docker image.
- Usage limits protect the free quota. They are kept in memory, so they restart with the server. Behind a proxy, set
  `TRUSTED_PROXY_COUNT`, or all visitors share one allowance.
- **The code you submit goes to Gemini's free tier, which may use it to improve Google's products.** Only public pull
  requests are accepted.

## Limits and next steps

- On Vercel the usage limits are weak: each running copy of the app counts on its own. The Gemini quota itself is the
  real limit.
- Whether Ruff runs on Vercel has not been confirmed. Reviews work without it, but with no tool hints.
- Cloudflare's free Workers plan cannot run this app (its CPU and size limits are too small), and its container service
  is paid.
- Review quality on large real projects has not been measured.
- An independent test set is needed, written and judged by people who did not build the code checks.
- Free quota: about 500 model requests a day for this model (about 160 reviews), shared by everyone using the key.
- AI reviews can be wrong or miss problems. "No issues found" does not mean the code is safe.
