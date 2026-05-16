"""Audit-trail middleware.

Records a row in ``audit_log`` for every mutating (POST/PATCH/PUT/DELETE)
request that returns a 2xx response. The write is fired-and-forgotten via
``asyncio.create_task`` so it never blocks the user-facing response.

Auth endpoints (``/api/v1/auth/*``) are skipped — the auth router itself
records logins/logouts with richer context.
"""
from __future__ import annotations

import asyncio

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response
from starlette.types import ASGIApp

from packages.common.logging import get_logger
from packages.db.session import SessionLocal
from packages.security.audit import record_audit

_logger = get_logger("apps.api.middleware.audit")

_MUTATING_METHODS = frozenset({"POST", "PATCH", "PUT", "DELETE"})
_SKIP_PREFIXES = ("/api/v1/auth", "/ws", "/docs", "/openapi.json", "/health")


async def _persist_audit(
    *,
    tenant_id: str | None,
    actor_user_id: str | None,
    action: str,
    ip: str | None,
    ua: str | None,
) -> None:
    try:
        async with SessionLocal() as db:
            await record_audit(
                db,
                tenant_id=tenant_id,
                actor_user_id=actor_user_id,
                action=action,
                ip=ip,
                ua=ua,
            )
            await db.commit()
    except Exception as exc:  # noqa: BLE001 - best-effort
        _logger.warning("audit_write_failed", action=action, error=str(exc))


class AuditMiddleware(BaseHTTPMiddleware):
    """Schedule an audit write after each successful mutating request."""

    def __init__(self, app: ASGIApp) -> None:
        super().__init__(app)

    async def dispatch(self, request: Request, call_next) -> Response:
        response = await call_next(request)

        method = request.method.upper()
        path = request.url.path

        if method not in _MUTATING_METHODS:
            return response
        if any(path.startswith(p) for p in _SKIP_PREFIXES):
            return response
        if not (200 <= response.status_code < 300):
            return response

        tenant_id = getattr(request.state, "tenant_id", None)
        actor_user_id = getattr(request.state, "user_id", None)
        ip = request.client.host if request.client else None
        ua = request.headers.get("user-agent")
        action = f"{method.lower()} {path}"

        # Fire-and-forget — keep the request loop unblocked.
        asyncio.create_task(
            _persist_audit(
                tenant_id=tenant_id,
                actor_user_id=actor_user_id,
                action=action,
                ip=ip,
                ua=ua,
            )
        )
        return response
