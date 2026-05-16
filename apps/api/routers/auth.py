"""Authentication endpoints — login, refresh, logout, current-user lookup.

See PRD §F1 (Identity & Access) and §8 (API surface). All endpoints live under
``/api/v1``; tokens are HS256 JWTs issued by :mod:`packages.security.jwt`.
"""
from __future__ import annotations

import json
from typing import Any, Optional

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from apps.api.deps import get_current_user
from packages.common.config import get_settings
from packages.common.errors import UnauthorizedError
from packages.common.time import utc_now_iso
from packages.db.models import (
    Permission,
    Role,
    RolePermission,
    Tenant,
    User,
    UserRole,
)
from packages.db.session import get_db
from packages.security.audit import record_audit
from packages.security.jwt import (
    create_access_token,
    create_refresh_token,
    decode_token,
)
from packages.security.passwords import verify_password


router = APIRouter(tags=["Auth"])


# ---------------------------------------------------------------------------
# Local response/request models (login + refresh)
# ---------------------------------------------------------------------------


class LoginBody(BaseModel):
    """POST /auth/login body."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    username: str
    password: str
    tenant_slug: Optional[str] = None
    mfa_code: Optional[str] = None


class LoginOut(BaseModel):
    """POST /auth/login response."""

    model_config = ConfigDict(extra="forbid")

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    user_id: str
    tenant_id: str
    must_change_password: bool = False


class RefreshBody(BaseModel):
    """POST /auth/refresh body."""

    model_config = ConfigDict(extra="forbid")

    refresh_token: str


class RefreshOut(BaseModel):
    """POST /auth/refresh response."""

    model_config = ConfigDict(extra="forbid")

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int


class LogoutOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    revoked: bool = True


class MeOut(BaseModel):
    model_config = ConfigDict(extra="allow")

    user_id: str
    tenant_id: str
    username: str
    email: str
    display_name: Optional[str] = None
    is_platform_admin: bool = False
    must_change_password: bool = False
    permissions: list[str] = []
    preferences: dict[str, Any] = {}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


_ENSURE_REVOKED_TOKENS_SQL = text(
    """
    CREATE TABLE IF NOT EXISTS revoked_tokens (
        jti TEXT PRIMARY KEY,
        revoked_at TEXT NOT NULL
    )
    """
)

_INSERT_REVOKED_JTI_SQL = text(
    "INSERT OR IGNORE INTO revoked_tokens (jti, revoked_at) VALUES (:jti, :revoked_at)"
)

_CHECK_REVOKED_JTI_SQL = text("SELECT 1 FROM revoked_tokens WHERE jti = :jti LIMIT 1")


async def _ensure_revoked_table(db: AsyncSession) -> None:
    """Create the revoked-tokens helper table on first call.

    Uses a raw ``CREATE TABLE IF NOT EXISTS`` because this table is auxiliary
    to JWT verification and not part of the canonical schema.
    """
    await db.execute(_ENSURE_REVOKED_TOKENS_SQL)


async def _is_jti_revoked(db: AsyncSession, jti: str) -> bool:
    await _ensure_revoked_table(db)
    result = await db.execute(_CHECK_REVOKED_JTI_SQL, {"jti": jti})
    return result.first() is not None


async def _permissions_for_user(db: AsyncSession, user_id: str) -> list[str]:
    stmt = (
        select(Permission.code)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .join(Role, Role.id == RolePermission.role_id)
        .join(UserRole, UserRole.role_id == Role.id)
        .where(UserRole.user_id == user_id)
        .distinct()
    )
    result = await db.execute(stmt)
    return [r[0] for r in result.all()]


def _must_change_password(user: User) -> bool:
    if not user.preferences_json:
        return False
    try:
        prefs = json.loads(user.preferences_json)
    except (TypeError, ValueError):
        return False
    return bool(prefs.get("must_change_password", False))


def _client_addr(request: Request) -> tuple[Optional[str], Optional[str]]:
    ip = request.client.host if request.client else None
    ua = request.headers.get("user-agent")
    return ip, ua


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.post("/auth/login", response_model=LoginOut)
async def login(
    body: LoginBody,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> LoginOut:
    """Validate username + password and issue access/refresh tokens.

    The optional ``tenant_slug`` field disambiguates duplicate usernames across
    tenants. The response includes ``must_change_password`` when the user's
    ``preferences_json`` contains ``must_change_password: true``.
    """
    settings = get_settings()

    stmt = select(User).where(User.username == body.username, User.deleted_at.is_(None))
    if body.tenant_slug:
        stmt = stmt.join(Tenant, Tenant.id == User.tenant_id).where(
            Tenant.slug == body.tenant_slug
        )

    result = await db.execute(stmt)
    candidates = result.scalars().all()

    user: Optional[User] = None
    for candidate in candidates:
        if verify_password(body.password, candidate.password_hash):
            user = candidate
            break

    if user is None:
        raise UnauthorizedError("Invalid username or password")

    perms = await _permissions_for_user(db, user.id)
    access_token = create_access_token(
        subject=user.id,
        claims={"tenant_id": user.tenant_id, "perms": perms},
    )
    refresh_token = create_refresh_token(subject=user.id)

    user.last_login_at = utc_now_iso()
    user.updated_at = utc_now_iso()

    ip, ua = _client_addr(request)
    await record_audit(
        db,
        tenant_id=user.tenant_id,
        actor_user_id=user.id,
        action="auth.login",
        target_type="user",
        target_id=user.id,
        ip=ip,
        ua=ua,
    )
    await db.commit()

    return LoginOut(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=settings.jwt_access_ttl_seconds,
        user_id=user.id,
        tenant_id=user.tenant_id,
        must_change_password=_must_change_password(user),
    )


@router.post("/auth/refresh", response_model=RefreshOut)
async def refresh(
    body: RefreshBody,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> RefreshOut:
    """Rotate a refresh token: issue a fresh pair and revoke the old jti."""
    payload = decode_token(body.refresh_token)
    if payload.get("type") != "refresh":
        raise UnauthorizedError("Refresh token required")
    old_jti = payload.get("jti")
    sub = payload.get("sub")
    if not sub or not old_jti:
        raise UnauthorizedError("Malformed refresh token")

    if await _is_jti_revoked(db, old_jti):
        raise UnauthorizedError("Refresh token revoked")

    result = await db.execute(select(User).where(User.id == sub))
    user = result.scalar_one_or_none()
    if user is None or user.deleted_at is not None:
        raise UnauthorizedError("User not found")

    settings = get_settings()
    perms = await _permissions_for_user(db, user.id)
    new_access = create_access_token(
        subject=user.id,
        claims={"tenant_id": user.tenant_id, "perms": perms},
    )
    new_refresh = create_refresh_token(subject=user.id)

    # Revoke the old refresh-token jti so it can't be reused (rotation).
    await db.execute(
        _INSERT_REVOKED_JTI_SQL,
        {"jti": old_jti, "revoked_at": utc_now_iso()},
    )
    ip, ua = _client_addr(request)
    await record_audit(
        db,
        tenant_id=user.tenant_id,
        actor_user_id=user.id,
        action="auth.refresh",
        target_type="user",
        target_id=user.id,
        ip=ip,
        ua=ua,
    )
    await db.commit()

    return RefreshOut(
        access_token=new_access,
        refresh_token=new_refresh,
        expires_in=settings.jwt_access_ttl_seconds,
    )


@router.post("/auth/logout", response_model=LogoutOut)
async def logout(
    body: RefreshBody,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> LogoutOut:
    """Revoke the supplied refresh token's jti."""
    payload = decode_token(body.refresh_token)
    if payload.get("type") != "refresh":
        raise UnauthorizedError("Refresh token required")
    jti = payload.get("jti")
    if not jti:
        raise UnauthorizedError("Malformed refresh token")

    await _ensure_revoked_table(db)
    await db.execute(
        _INSERT_REVOKED_JTI_SQL,
        {"jti": jti, "revoked_at": utc_now_iso()},
    )

    ip, ua = _client_addr(request)
    await record_audit(
        db,
        tenant_id=user.tenant_id,
        actor_user_id=user.id,
        action="auth.logout",
        target_type="user",
        target_id=user.id,
        ip=ip,
        ua=ua,
    )
    await db.commit()
    return LogoutOut(revoked=True)


@router.get("/me", response_model=MeOut)
async def me(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MeOut:
    """Return the current user + tenant + permission summary."""
    perms = await _permissions_for_user(db, user.id)
    try:
        prefs = json.loads(user.preferences_json) if user.preferences_json else {}
    except (TypeError, ValueError):
        prefs = {}
    return MeOut(
        user_id=user.id,
        tenant_id=user.tenant_id,
        username=user.username,
        email=user.email,
        display_name=user.display_name,
        is_platform_admin=bool(user.is_platform_admin),
        must_change_password=bool(prefs.get("must_change_password", False)),
        permissions=perms,
        preferences=prefs,
    )
