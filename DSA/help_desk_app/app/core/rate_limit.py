"""In-memory sliding-window rate limiter.

Counts are per process and reset on restart. Running several workers or instances would need a
shared store (e.g. Redis). Behind a reverse proxy, configure uvicorn's --proxy-headers so the
client IP isn't the proxy's.
"""
import math
import time
from collections import deque

from fastapi import Request

from app.core.errors import RateLimited


class RateLimiter:
    def __init__(self, limit: int, window_seconds: int, clock=time.monotonic):
        self._limit = limit
        self._window = window_seconds
        self._clock = clock
        self._hits: dict[str, deque[float]] = {}
        self._next_sweep = 0.0

    def check(self, key: str) -> None:
        now = self._clock()
        self._sweep(now)
        hits = self._hits.setdefault(key, deque())
        while hits and hits[0] <= now - self._window:
            hits.popleft()
        if len(hits) >= self._limit:
            # rejected attempts aren't recorded, so a blocked client does recover
            raise RateLimited(retry_after=math.ceil(hits[0] + self._window - now))
        hits.append(now)

    def _sweep(self, now: float) -> None:
        # drop idle keys now and then so memory doesn't grow with every IP ever seen
        if now < self._next_sweep:
            return
        self._next_sweep = now + self._window
        for key in [k for k, h in self._hits.items() if not h or h[-1] <= now - self._window]:
            del self._hits[key]


def limit_auth_attempts(request: Request) -> None:
    """Dependency: separate budget per client IP for each protected route."""
    client = request.client.host if request.client else "unknown"
    request.app.state.auth_limiter.check(f"{request.url.path}:{client}")
