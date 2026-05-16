"""FastAPI dependency-injection helpers.

Provides authentication, tenant scoping and permission checks shared by all
routers under ``apps.api.routers.*``.
"""
from __future__ import annotations

from typing import Callable

from fastapi import Depends, Header
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from packages.common.errors import ForbiddenError, UnauthorizedError
from packages.db.models import (
    Permission,
    Role,
    RolePermission,
    Tenant,
    User,
    UserRole,
)
from packages.db.session import get_db
from packages.security.jwt import decode_token


def _extract_bearer(authorization: str | None) -> str:
    if not authorization:
        raise UnauthorizedError("Authorization header missing")
    parts = authorization.split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        raise UnauthorizedError("Invalid Authorization header")
    return parts[1].strip()


async def get_current_user(
    authorization: str | None = Header(default=None),
    db: AsyncSession = Depends(get_db),
) -> User:
    """Return the ``User`` row identified by the bearer JWT.

    Raises ``UnauthorizedError`` for missing, malformed, expired or unknown
    tokens.
    """
    token = _extract_bearer(authorization)
    payload = decode_token(token)
    if payload.get("type") != "access":
        raise UnauthorizedError("Access token required")
    user_id = payload.get("sub")
    if not user_id:
        raise UnauthorizedError("Token missing subject")

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if user is None or user.deleted_at is not None:
        raise UnauthorizedError("User not found")
    return user


async def get_current_tenant(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Tenant:
    """Return the ``Tenant`` row that owns the current user."""
    result = await db.execute(select(Tenant).where(Tenant.id == user.tenant_id))
    tenant = result.scalar_one_or_none()
    if tenant is None:
        raise UnauthorizedError("Tenant not found")
    return tenant


async def get_tenant_id(user: User = Depends(get_current_user)) -> str:
    """Convenience dependency that yields the current ``tenant_id``."""
    return user.tenant_id


def require_permission(perm_code: str) -> Callable:
    """Dependency factory checking that the user has ``perm_code``.

    Platform admins bypass the check.
    """

    async def _checker(
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> User:
        if user.is_platform_admin == 1:
            return user
        stmt = (
            select(Permission.code)
            .join(RolePermission, RolePermission.permission_id == Permission.id)
            .join(Role, Role.id == RolePermission.role_id)
            .join(UserRole, UserRole.role_id == Role.id)
            .where(UserRole.user_id == user.id, Permission.code == perm_code)
        )
        result = await db.execute(stmt)
        if result.first() is None:
            raise ForbiddenError(f"Missing required permission: {perm_code}")
        return user

    return _checker


def require_platform_admin(user: User = Depends(get_current_user)) -> User:
    """Shortcut dependency that fails unless ``user.is_platform_admin == 1``."""
    if user.is_platform_admin != 1:
        raise ForbiddenError("Platform admin privileges required")
    return user
