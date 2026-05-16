from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from jose import JWTError, jwt

from packages.common.config import get_settings
from packages.common.errors import UnauthorizedError
from packages.common.ids import new_id

_ALGORITHM = "HS256"


def _now() -> datetime:
    return datetime.now(UTC)


def _build_token(
    *,
    subject: str,
    claims: dict[str, Any],
    ttl_seconds: int,
    token_type: str,
) -> str:
    settings = get_settings()
    issued_at = _now()
    payload: dict[str, Any] = dict(claims)
    payload.update(
        {
            "sub": subject,
            "iat": int(issued_at.timestamp()),
            "exp": int((issued_at + timedelta(seconds=ttl_seconds)).timestamp()),
            "jti": new_id(),
            "type": token_type,
        }
    )
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=_ALGORITHM)


def create_access_token(
    subject: str,
    claims: dict[str, Any] | None = None,
    ttl_seconds: int | None = None,
) -> str:
    """Create a short-lived access token (HS256)."""
    settings = get_settings()
    ttl = ttl_seconds if ttl_seconds is not None else settings.jwt_access_ttl_seconds
    return _build_token(
        subject=subject,
        claims=claims or {},
        ttl_seconds=ttl,
        token_type="access",
    )


def create_refresh_token(
    subject: str,
    ttl_seconds: int | None = None,
) -> str:
    """Create a long-lived refresh token (HS256)."""
    settings = get_settings()
    ttl = ttl_seconds if ttl_seconds is not None else settings.jwt_refresh_ttl_seconds
    return _build_token(
        subject=subject,
        claims={},
        ttl_seconds=ttl,
        token_type="refresh",
    )


def decode_token(token: str) -> dict[str, Any]:
    """Decode and verify a JWT.

    Raises:
        UnauthorizedError: When the token is malformed, expired, or signed
            with the wrong key.
    """
    settings = get_settings()
    try:
        return jwt.decode(token, settings.jwt_secret_key, algorithms=[_ALGORITHM])
    except JWTError as exc:
        raise UnauthorizedError("Invalid or expired token") from exc
