"""Usage limits that protect the small free Gemini quota.

A review is 3 model calls, so three limits apply (all in memory, nothing is stored):

    REVIEWS_PER_VISITOR_PER_HOUR   default 5    per visitor address, rolling hour
    REVIEWS_PER_DAY                default 100  for everyone together, rolling 24 hours
    MAX_CONCURRENT_REVIEWS         default 2    reviews running at the same moment

Only a review that is about to call the model is counted: a bad link, a private
repository or a pull request with nothing to review costs nothing. A refused
request is not counted either. The counters start again when the server restarts,
which is acceptable for one free instance.
"""

import math
import os
import time
from collections import deque
from contextlib import contextmanager
from typing import Callable, Iterator

HOUR = 3600
DAY = 24 * HOUR


class LimitExceeded(Exception):
    def __init__(self, message: str, retry_after: int):
        super().__init__(message)
        self.message = message
        self.retry_after = max(1, retry_after)


def _int_env(name: str, default: int) -> int:
    """A positive whole number from the environment; anything else means the default."""
    try:
        value = int(os.environ.get(name, ""))
    except ValueError:
        return default
    return value if value > 0 else default


def visitor_id(request) -> str:
    """Who is asking. By default the connecting address.

    Behind a proxy that address is the proxy's, so set TRUSTED_PROXY_COUNT to the
    number of proxies in front of the service: the address is then read that many
    entries from the right of X-Forwarded-For (the entries a visitor writes
    themselves are on the left and are never trusted).
    """
    peer = request.client.host if request.client else "unknown"
    trusted = _int_env("TRUSTED_PROXY_COUNT", 0)
    if trusted:
        hops = [hop.strip() for hop in request.headers.get("x-forwarded-for", "").split(",") if hop.strip()]
        if len(hops) >= trusted:
            return hops[-trusted]
    return peer


class UsageLimiter:
    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self.clock = clock
        self._everyone: deque[float] = deque()
        self._by_visitor: dict[str, deque[float]] = {}
        self._running = 0

    def _forget_old(self, now: float) -> None:
        while self._everyone and now - self._everyone[0] >= DAY:
            self._everyone.popleft()
        for visitor in list(self._by_visitor):
            times = self._by_visitor[visitor]
            while times and now - times[0] >= HOUR:
                times.popleft()
            if not times:
                del self._by_visitor[visitor]

    @contextmanager
    def reserve(self, visitor: str) -> Iterator[None]:
        """Count one review for this visitor and hold one running slot until the block ends."""
        now = self.clock()
        per_visitor = _int_env("REVIEWS_PER_VISITOR_PER_HOUR", 5)
        per_day = _int_env("REVIEWS_PER_DAY", 100)
        at_once = _int_env("MAX_CONCURRENT_REVIEWS", 2)
        self._forget_old(now)

        if self._running >= at_once:
            raise LimitExceeded("Other reviews are still running. Please try again in a minute.", 30)
        if len(self._everyone) >= per_day:
            wait = math.ceil(self._everyone[len(self._everyone) - per_day] + DAY - now)
            raise LimitExceeded(
                "This site's daily review limit was reached. It protects a small free AI quota. "
                f"Please try again in about {math.ceil(wait / HOUR)} hour(s).",
                wait,
            )
        mine = self._by_visitor.get(visitor)
        if mine is not None and len(mine) >= per_visitor:
            wait = math.ceil(mine[len(mine) - per_visitor] + HOUR - now)
            raise LimitExceeded(
                f"You reached the limit of {per_visitor} reviews per hour. "
                f"Please try again in {math.ceil(wait / 60)} minute(s).",
                wait,
            )

        self._everyone.append(now)
        self._by_visitor.setdefault(visitor, deque()).append(now)
        self._running += 1
        try:
            yield
        finally:
            self._running -= 1
