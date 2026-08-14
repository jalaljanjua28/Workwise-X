from __future__ import annotations

import threading
import time
from dataclasses import dataclass

from fastapi import HTTPException, status


@dataclass
class _Window:
    started_at: float
    count: int


class FixedWindowRateLimiter:
    """Small in-memory rate limiter suitable as a lightweight instance-local abuse brake.

    Limits apply per container instance. For strict global enforcement, replace
    this class with Memorystore/Redis or API Gateway quotas in a later version.
    """

    def __init__(self) -> None:
        self._windows: dict[str, _Window] = {}
        self._lock = threading.Lock()
        self._last_cleanup = time.monotonic()

    def check(self, key: str, *, limit: int, window_seconds: int) -> None:
        now = time.monotonic()
        with self._lock:
            if now - self._last_cleanup > max(window_seconds, 300):
                self._cleanup(now, window_seconds)
                self._last_cleanup = now

            window = self._windows.get(key)
            if window is None or now - window.started_at >= window_seconds:
                self._windows[key] = _Window(started_at=now, count=1)
                return

            if window.count >= limit:
                retry_after = max(1, int(window_seconds - (now - window.started_at)))
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Too many requests. Please try again later.",
                    headers={"Retry-After": str(retry_after)},
                )
            window.count += 1

    def _cleanup(self, now: float, max_age: int) -> None:
        stale = [
            key
            for key, window in self._windows.items()
            if now - window.started_at > max_age * 2
        ]
        for key in stale:
            self._windows.pop(key, None)
