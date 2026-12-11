# AI Pull Request Reviewer

Paste a public GitHub pull request link. Three independent AI reviewers (security, performance, code quality) read
the same diff in parallel, and their findings are shown side by side. One review is exactly 3 model calls: no manager,
no overall score.

## Settings

| Variable | Needed | Meaning |
|---|---|---|
| `GOOGLE_API_KEY` | yes | a Gemini API key from AI Studio, without billing |
| `LLM_MODEL` | yes | an exact model ID, such as `gemini-3.1-flash-lite` (no `-latest` names) |
| `GITHUB_TOKEN` | no | raises GitHub's request limit; private repositories are still refused |
| `MAX_DIFF_CHARS` | no | size cap of a diff, default 50000 |
| `REVIEW_TIMEOUT_SECONDS` | no | default 120 |
| `PORT` | no | port inside the container, default 8000 |

For local runs they can be put in `pr_previewer_agents/.env`, which Git and Docker ignore.

## Run locally

```powershell
pip install -r requirements.txt
```

```powershell
python -m uvicorn app.main:app
```

Then open http://127.0.0.1:8000.

## Run with Docker

```powershell
docker build -t pr-reviewer .
```

```powershell
docker run --rm -p 8000:8000 -e GOOGLE_API_KEY -e LLM_MODEL pr-reviewer
```

`GET /health` answers `{"status": "ok"}`. The service stores nothing.

## Folders

| Folder | What is in it |
|---|---|
| `app/` | the web service and page |
| `pr_previewer_agents/` | the three reviewers and the code that runs them |
| `evals/` | how the reviewers are measured: see [evals/README.md](evals/README.md) |

## Limits

- Free quota: 500 model requests a day for `gemini-3.1-flash-lite` (about 160 reviews), shared by everyone who uses
  the same key. There is no per-user limit yet.
- Large pull requests are only partly reviewed, and the page says so.
- The code checks that remove wrong comments work only where the diff shows enough of a Python file.
- Gemini's free tier may use the submitted code to improve Google's products.
