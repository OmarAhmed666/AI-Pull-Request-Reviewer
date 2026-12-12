"""Fetch one public pull request diff, once (and its changed Python files), and trim it to what is worth reviewing.

The user gives only a pull request URL. The API address is built from its
parts, so no other host can be reached. Private repositories are refused even
when the server has its own GITHUB_TOKEN.
"""

import asyncio
import os
import re
from dataclasses import dataclass, field
from urllib.parse import quote

import httpx

API = "https://api.github.com"
RAW = "https://raw.githubusercontent.com"
MAX_SOURCE_FILES = 20
MAX_SOURCE_BYTES = 400_000
DOWNLOAD_LIMIT_BYTES = 2_000_000
DEFAULT_MAX_DIFF_CHARS = 50_000

PR_URL = re.compile(
    r"^https://github\.com/([A-Za-z0-9][A-Za-z0-9-]{0,38})/([A-Za-z0-9._-]{1,100})/pull/([1-9]\d{0,8})(?:[/?#].*)?$"
)

# Lock files, minified, generated and build output: no useful review, many tokens.
SKIPPED_NAMES = {
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock", "pipfile.lock", "uv.lock",
    "cargo.lock", "composer.lock", "gemfile.lock", "go.sum",
}
SKIPPED_SUFFIXES = (".min.js", ".min.css", ".map", ".pb.go", "_pb2.py", "_pb2_grpc.py", ".snap")
SKIPPED_FOLDERS = {"dist", "build", "node_modules", "vendor", "__generated__", "generated"}


class FetchError(Exception):
    """A problem to show the user, with the HTTP status the API should answer."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


@dataclass(frozen=True)
class PullRequest:
    owner: str
    repo: str
    number: int

    @property
    def url(self) -> str:
        return f"https://github.com/{self.owner}/{self.repo}/pull/{self.number}"


@dataclass
class PreparedDiff:
    text: str = ""
    files: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)  # filtered by name, or binary
    left_out: list[str] = field(default_factory=list)  # did not fit under the size cap
    truncated: bool = False


def parse_pr_url(url: str) -> PullRequest:
    match = PR_URL.match(url.strip())
    if not match or match.group(2) in (".", ".."):
        raise FetchError(400, "Enter a public pull request link like https://github.com/owner/repo/pull/123")
    return PullRequest(match.group(1), match.group(2), int(match.group(3)))


def max_diff_chars() -> int:
    return int(os.environ.get("MAX_DIFF_CHARS") or DEFAULT_MAX_DIFF_CHARS)


def _headers(accept: str) -> dict[str, str]:
    headers = {"Accept": accept, "User-Agent": "ai-pr-reviewer", "X-GitHub-Api-Version": "2022-11-28"}
    if token := os.environ.get("GITHUB_TOKEN"):  # the server's own token, only for a higher rate limit
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _check(response: httpx.Response) -> None:
    if response.status_code == 404:
        raise FetchError(404, "Pull request not found. Only public repositories can be reviewed.")
    if response.status_code in (403, 429) and response.headers.get("x-ratelimit-remaining") == "0":
        raise FetchError(503, "GitHub's hourly request limit for this server is used up. Try again later.")
    if response.status_code == 406:
        raise FetchError(413, "GitHub says this diff is too large to download.")
    if response.status_code >= 400:
        raise FetchError(502, f"GitHub answered with status {response.status_code}.")


async def fetch_diff(client: httpx.AsyncClient, pr: PullRequest) -> str:
    repo_url = f"{API}/repos/{pr.owner}/{pr.repo}"
    try:
        if os.environ.get("GITHUB_TOKEN"):  # a token may see private repositories: check first
            response = await client.get(repo_url, headers=_headers("application/vnd.github+json"))
            _check(response)
            if response.json().get("private") is not False:
                raise FetchError(404, "Pull request not found. Only public repositories can be reviewed.")
        async with client.stream(
            "GET", f"{repo_url}/pulls/{pr.number}", headers=_headers("application/vnd.github.diff")
        ) as response:
            _check(response)
            body = bytearray()
            async for chunk in response.aiter_bytes():
                body += chunk
                if len(body) > DOWNLOAD_LIMIT_BYTES:
                    raise FetchError(413, "This diff is too large to review.")
    except httpx.HTTPError as exc:
        raise FetchError(502, f"Could not reach GitHub ({type(exc).__name__}).") from exc
    return body.decode("utf-8", errors="replace")


async def fetch_sources(client: httpx.AsyncClient, pr: PullRequest, paths: list[str]) -> dict[str, str]:
    """The full new version of the changed Python files, so Ruff and the code checks can read them.

    Best effort: whatever cannot be fetched is left out and the review goes on with
    the diff alone. One API request finds the head commit; the files come from the
    raw host, which does not use up the API limit and is never sent the token.
    """
    wanted = [p for p in paths if p.endswith(".py") and ".." not in p.split("/")][:MAX_SOURCE_FILES]
    if not wanted:
        return {}
    try:
        response = await client.get(
            f"{API}/repos/{pr.owner}/{pr.repo}/pulls/{pr.number}", headers=_headers("application/vnd.github+json")
        )
        response.raise_for_status()
        head = response.json()["head"]
        if head["repo"]["private"] is not False:
            return {}
        base = f"{RAW}/{quote(head['repo']['full_name'])}/{quote(head['sha'])}"
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        return {}

    async def one(path: str) -> str | None:
        try:
            async with client.stream("GET", f"{base}/{quote(path)}", headers={"User-Agent": "ai-pr-reviewer"}) as reply:
                if reply.status_code != 200:
                    return None
                body = bytearray()
                async for chunk in reply.aiter_bytes():
                    body += chunk
                    if len(body) > MAX_SOURCE_BYTES:
                        return None
            return body.decode("utf-8-sig")
        except (httpx.HTTPError, UnicodeDecodeError):
            return None

    texts = await asyncio.gather(*map(one, wanted))
    return {path: text for path, text in zip(wanted, texts) if text is not None}


def _path_of(section: str) -> str:
    header = section.split("\n", 1)[0]
    match = re.match(r'diff --git "?a/.*?"? "?b/(.*?)"?$', header)
    return match.group(1) if match else header


def _is_skipped(path: str, section: str) -> bool:
    parts = path.lower().split("/")
    return (
        parts[-1] in SKIPPED_NAMES
        or parts[-1].endswith(SKIPPED_SUFFIXES)
        or any(part in SKIPPED_FOLDERS for part in parts[:-1])
        or "\nBinary files " in section
        or "\nGIT binary patch" in section
    )


def prepare_diff(diff: str, cap: int | None = None) -> PreparedDiff:
    """Drop unreviewable files, then keep whole files while they fit under the cap."""
    cap = cap or max_diff_chars()
    result = PreparedDiff()
    kept: list[str] = []
    size = 0
    for section in re.split(r"(?m)^(?=diff --git )", diff):
        if not section.startswith("diff --git "):
            continue
        path = _path_of(section)
        if _is_skipped(path, section):
            result.skipped.append(path)
        elif size + len(section) <= cap:
            kept.append(section)
            result.files.append(path)
            size += len(section)
        else:
            result.truncated = True
            if not kept:  # one huge file: review its beginning rather than nothing
                kept.append(section[: section.rfind("\n", 0, cap) + 1])
                result.files.append(path)
                size = cap
            else:
                result.left_out.append(path)
    result.text = "".join(kept)
    return result
