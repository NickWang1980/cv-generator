from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from fastapi import FastAPI, Request
    from fastapi.responses import JSONResponse


class AppError(Exception):
    """Base application error.

    Attributes:
        code: Machine-readable error code (e.g. 'not_found').
        status_code: HTTP status to return.
        message: Human-readable error message.
    """

    code: str = "app_error"
    status_code: int = 400
    message: str = "Application error"

    def __init__(
        self,
        message: str | None = None,
        *,
        code: str | None = None,
        status_code: int | None = None,
    ) -> None:
        if message is not None:
            self.message = message
        if code is not None:
            self.code = code
        if status_code is not None:
            self.status_code = status_code
        super().__init__(self.message)


class NotFoundError(AppError):
    code = "not_found"
    status_code = 404
    message = "Resource not found"


class UnauthorizedError(AppError):
    code = "unauthorized"
    status_code = 401
    message = "Authentication required"


class ForbiddenError(AppError):
    code = "forbidden"
    status_code = 403
    message = "Access denied"


class ConflictError(AppError):
    code = "conflict"
    status_code = 409
    message = "Resource conflict"


class ValidationFailedError(AppError):
    code = "validation_failed"
    status_code = 422
    message = "Validation failed"


class TenantIsolationError(AppError):
    """Always returns 404 to avoid leaking the existence of cross-tenant rows."""

    code = "not_found"
    status_code = 404
    message = "Resource not found"


class RateLimitedError(AppError):
    code = "rate_limited"
    status_code = 429
    message = "Too many requests"


class IntegrationError(AppError):
    code = "integration_error"
    status_code = 502
    message = "Upstream integration failure"


def register_error_handlers(app: "FastAPI") -> None:
    """Register FastAPI handlers that render AppError subclasses as JSON."""
    from fastapi import Request
    from fastapi.responses import JSONResponse

    async def _handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": exc.code, "message": exc.message}},
        )

    app.add_exception_handler(AppError, _handle_app_error)
