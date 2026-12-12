"""FastAPI service. Stateless: nothing is stored between requests.

    python -m uvicorn app.main:app --reload

One review is exactly 3 LLM calls. There is no score, verdict, or extra call,
and a quota error is shown to the user, never retried.
"""

import asyncio
import logging
import os
from pathlib import Path
from typing import AsyncIterator

import httpx
from fastapi import Depends, FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from pr_previewer_agents.execution import review_diff

from .github import FetchError, fetch_diff, fetch_sources, parse_pr_url, prepare_diff
from .limits import LimitExceeded, UsageLimiter, visitor_id

STATIC = Path(__file__).with_name("static")
logger = logging.getLogger(__name__)
limiter = UsageLimiter()  # in memory only: the service stays stateless

app = FastAPI(title="AI Pull Request Reviewer", docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


class ReviewRequest(BaseModel):
    pr_url: str = Field(max_length=300)


async def http_client() -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(timeout=30, follow_redirects=True) as client:
        yield client


def review_timeout() -> float:
    return float(os.environ.get("REVIEW_TIMEOUT_SECONDS") or 120)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    # Findings contain text taken from strangers' code: only our own scripts may run.
    response.headers["Content-Security-Policy"] = "default-src 'self'; base-uri 'none'; frame-ancestors 'none'"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


@app.exception_handler(FetchError)
async def fetch_error(_: Request, exc: FetchError) -> JSONResponse:
    return JSONResponse({"detail": exc.message}, status_code=exc.status)


@app.exception_handler(LimitExceeded)
async def limit_exceeded(_: Request, exc: LimitExceeded) -> JSONResponse:
    # Our own limit, not Gemini's: no model call was made and nothing is retried.
    return JSONResponse({"detail": exc.message}, status_code=429, headers={"Retry-After": str(exc.retry_after)})


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")


@app.post("/api/review")
async def review(request: Request, body: ReviewRequest, client: httpx.AsyncClient = Depends(http_client)):
    pr = parse_pr_url(body.pr_url)
    prepared = prepare_diff(await fetch_diff(client, pr))
    if not prepared.text:
        # Nothing to send: do not spend quota.
        raise FetchError(422, "This pull request has no reviewable changes (only lock, generated, or binary files).")

    try:
        # Counted only now, right before the model calls: earlier failures cost the visitor nothing.
        with limiter.reserve(visitor_id(request)):
            sources = await fetch_sources(client, pr, prepared.files)
            reports = await asyncio.wait_for(review_diff(prepared.text, sources=sources), review_timeout())
    except asyncio.TimeoutError:
        return JSONResponse({"detail": "The review took too long. Try again."}, status_code=504)
    except LimitExceeded:
        raise
    except Exception:  # agent failures are already inside the reports; this is anything else
        logger.exception("review failed")
        return JSONResponse({"detail": "The review failed on the server."}, status_code=500)

    return {
        "pr": {"repo": f"{pr.owner}/{pr.repo}", "number": pr.number, "url": pr.url},
        "reviewed_files": prepared.files,
        "skipped_files": prepared.skipped,
        "left_out_files": prepared.left_out,
        "truncated": prepared.truncated,
        **{name: result.model_dump(mode="json") for name, result in reports.items()},
    }
