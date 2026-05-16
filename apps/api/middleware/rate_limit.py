"""Simple in-memory per-user token-bucket rate limiter.

Default policy per PRD §12: ``60 req/min`` per user, keyed by ``user_id``
when authenticated and by remote IP otherwise. State is process-local; for a
multi-replica deployment swap this for a Redis-backed implementation.
"""
from __future__ import annotations

import time
from collections import defaultdict
from threading import Lock

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp

_CAPACITY = 60          # tokens (= requests per refill window)
_REFILL_SECONDS = 60.0  # window length


class _Bucket:
    __slots__ = ("tokens", "updated_at")

    def __init__(self) -> None:
        self.tokens: float = float(_CAPACITY)
        self.updated_at: float = time.monotonic()


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Reject requests above ``_CAPACITY`` per ``_REFILL_SECONDS`` per key."""

    def __init__(self, app: ASGIApp) -> None:
        super().__init__(app)
        self._buckets: dict[str, _Bucket] = defaultdict(_Bucket)
        self._lock = Lock()

    def _key(self, request: Request) -> str:
        uid = getattr(request.state, "user_id", None)
        if uid:
            return f"u:{uid}"
        if request.client:
            return f"ip:{request.client.host}"
        return "ip:unknown"

    def _consume(self, key: str) -> bool:
        now = time.monotonic()
        with self._lock:
            bucket = self._buckets[key]
            elapsed = now - bucket.updated_at
            bucket.tokens = min(
                float(_CAPACITY),
                bucket.tokens + elapsed * (_CAPACITY / _REFILL_SECONDS),
            )
            bucket.updated_at = now
            if bucket.tokens >= 1.0:
                bucket.tokens -= 1.0
                return True
            return False

    async def dispatch(self, request: Request, call_next) -> Response:
        if not self._consume(self._key(request)):
            return JSONResponse(
                status_code=429,
                content={
                    "error": {
                        "code": "rate_limited",
                        "message": "Too many requests",
                    }
                },
                headers={"Retry-After": str(int(_REFILL_SECONDS))},
            )
        return await call_next(request)
