import time
from collections import deque
from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Request

from app.api.deps import CurrentUser
from app.core.config import Settings, get_settings
from app.core.errors import AppError

WINDOW_SECONDS = 60.0
_PRUNE_EVERY = 1000


class SlidingWindowLimiter:
    """In-memory limiter: state is per process, so each worker enforces its own budget."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._hits: dict[str, deque[float]] = {}
        self._calls = 0

    def check(self, key: str, limit: int, window: float = WINDOW_SECONDS) -> float | None:
        """Record a hit; return seconds until allowed again if the key is over its limit."""
        now = self._clock()
        self._calls += 1
        if self._calls % _PRUNE_EVERY == 0:
            self._prune(now, window)
        hits = self._hits.setdefault(key, deque())
        while hits and hits[0] <= now - window:
            hits.popleft()
        if len(hits) >= limit:
            return hits[0] + window - now
        hits.append(now)
        return None

    def _prune(self, now: float, window: float) -> None:
        stale = [k for k, h in self._hits.items() if not h or h[-1] <= now - window]
        for key in stale:
            del self._hits[key]


def _enforce(request: Request, settings: Settings, scope: str, key: str, limit: int) -> None:
    if not settings.rate_limit_enabled:
        return
    limiter: SlidingWindowLimiter = request.app.state.rate_limiter
    retry_after = limiter.check(f"{scope}:{key}", limit)
    if retry_after is not None:
        seconds = max(1, int(retry_after) + 1)
        raise AppError(
            429,
            "rate_limited",
            "Too many requests. Please slow down and try again shortly.",
            headers={"Retry-After": str(seconds)},
        )


def limit_by_ip(scope: str, limit_attr: str) -> Callable[..., None]:
    def dependency(request: Request, settings: Annotated[Settings, Depends(get_settings)]) -> None:
        host = request.client.host if request.client else "unknown"
        _enforce(request, settings, scope, host, getattr(settings, limit_attr))

    return dependency


def limit_by_user(scope: str, limit_attr: str) -> Callable[..., None]:
    def dependency(
        request: Request,
        user: CurrentUser,
        settings: Annotated[Settings, Depends(get_settings)],
    ) -> None:
        _enforce(request, settings, scope, str(user.uid), getattr(settings, limit_attr))

    return dependency
