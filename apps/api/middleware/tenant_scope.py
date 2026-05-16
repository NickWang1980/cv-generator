"""Tenant-scope middleware.

Decodes the bearer JWT on incoming requests (if any) and stashes the
``tenant_id`` and ``user_id`` on ``request.state`` so downstream code and
middleware can read them without re-parsing the token.

Tenant isolation enforcement at the data layer raises
``TenantIsolationError`` which the registered error handlers convert to 404 —
no special handling is required here beyond letting that propagate.
"""
from __future__ import annotations

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response
from starlette.types import ASGIApp

from packages.common.logging import get_logger
from packages.security.jwt import decode_token

_logger = get_logger("apps.api.middleware.tenant_scope")


class TenantScopeMiddleware(BaseHTTPMiddleware):
    """Populate ``request.state.tenant_id`` and ``request.state.user_id``."""

    def __init__(self, app: ASGIApp) -> None:
        super().__init__(app)

    async def dispatch(self, request: Request, call_next) -> Response:
        request.state.tenant_id = None
        request.state.user_id = None

        auth = request.headers.get("authorization")
        if auth:
            parts = auth.split(None, 1)
            if len(parts) == 2 and parts[0].lower() == "bearer":
                token = parts[1].strip()
                if token:
                    try:
                        payload = decode_token(token)
                    except Exception as exc:  # noqa: BLE001 - silent for non-auth paths
                        _logger.debug("tenant_scope_decode_failed", error=str(exc))
                    else:
                        request.state.user_id = payload.get("sub")
                        request.state.tenant_id = payload.get("tenant_id")

        return await call_next(request)
