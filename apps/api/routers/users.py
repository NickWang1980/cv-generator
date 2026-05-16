"""Tenant-scoped user management — list, create, update, delete, role assignment.

See PRD §F1 (Identity & Access). All write operations require the
``user.manage`` permission; the password-rotation self-service endpoint
(``POST /users/me/password``) is open to the authenticated user.
"""
from __future__ import annotations

import json
from typing import Any, Optional

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, EmailStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.api.deps import get_current_user, require_permission
from packages.common.errors import (
    ConflictError,
    NotFoundError,
    TenantIsolationError,
    ValidationFailedError,
)
from packages.common.ids import new_id
from packages.common.time import utc_now_iso
from packages.db.models import Role, User, UserRole
from packages.db.session import get_db
from packages.security.audit import record_audit
from packages.security.passwords import hash_password, verify_password


router = APIRouter(tags=["Users"])


# ---------------------------------------------------------------------------
# Request / response models
# ---------------------------------------------------------------------------


class UserOut(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    tenant_id: str
    username: str
    email: str
    display_name: Optional[str] = None
    is_platform_admin: bool = False
    mfa_enabled: bool = False
    last_login_at: Optional[str] = None
    preferences: dict[str, Any] = {}
    created_at: str
    updated_at: str


class CreateUserBody(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    username: str
    email: EmailStr
    password: str
    display_name: Optional[str] = None
    force_password_reset: bool = True


class UpdateUserBody(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    email: Optional[EmailStr] = None
    display_name: Optional[str] = None
    password: Optional[str] = None
    mfa_enabled: Optional[bool] = None


class AssignRolesBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role_ids: list[str]


class PasswordChangeBody(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    # Optional: only enforced when the user is NOT in forced-rotation mode.
    # The forced-rotation flow runs immediately after a fresh login, so
    # requiring the user to retype their just-typed password is gratuitous.
    current_password: Optional[str] = None
    new_password: str


class DeletedOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    deleted: bool = True


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _to_out(user: User) -> UserOut:
    try:
        prefs = json.loads(user.preferences_json) if user.preferences_json else {}
    except (TypeError, ValueError):
        prefs = {}
    return UserOut(
        id=user.id,
        tenant_id=user.tenant_id,
        username=user.username,
        email=user.email,
        display_name=user.display_name,
        is_platform_admin=bool(user.is_platform_admin),
        mfa_enabled=bool(user.mfa_enabled),
        last_login_at=user.last_login_at,
        preferences=prefs,
        created_at=user.created_at,
        updated_at=user.updated_at,
    )


async def _load_user_for_tenant(
    db: AsyncSession, user_id: str, tenant_id: str
) -> User:
    user = await db.get(User, user_id)
    if user is None or user.deleted_at is not None:
        raise NotFoundError("User not found")
    if user.tenant_id != tenant_id:
        raise TenantIsolationError()
    return user


def _client_addr(request: Request) -> tuple[Optional[str], Optional[str]]:
    ip = request.client.host if request.client else None
    ua = request.headers.get("user-agent")
    return ip, ua


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.get("/users", response_model=list[UserOut])
async def list_users(
    actor: User = Depends(require_permission("user.manage")),
    db: AsyncSession = Depends(get_db),
) -> list[UserOut]:
    stmt = (
        select(User)
        .where(User.tenant_id == actor.tenant_id, User.deleted_at.is_(None))
        .order_by(User.created_at.desc())
    )
    result = await db.execute(stmt)
    return [_to_out(u) for u in result.scalars().all()]


@router.post("/users", response_model=UserOut, status_code=201)
async def create_user(
    body: CreateUserBody,
    request: Request,
    actor: User = Depends(require_permission("user.manage")),
    db: AsyncSession = Depends(get_db),
) -> UserOut:
    # Uniqueness check inside the tenant.
    dup = await db.execute(
        select(User).where(
            User.tenant_id == actor.tenant_id,
            (User.username == body.username) | (User.email == body.email),
            User.deleted_at.is_(None),
        )
    )
    if dup.scalar_one_or_none() is not None:
        raise ConflictError("Username or email already exists in tenant")

    now = utc_now_iso()
    prefs = {"must_change_password": bool(body.force_password_reset)}
    user = User(
        id=new_id(),
        tenant_id=actor.tenant_id,
        email=str(body.email),
        username=body.username,
        password_hash=hash_password(body.password),
        display_name=body.display_name,
        is_platform_admin=0,
        mfa_enabled=0,
        preferences_json=json.dumps(prefs),
        created_at=now,
        updated_at=now,
    )
    db.add(user)
    await db.flush()

    ip, ua = _client_addr(request)
    await record_audit(
        db,
        tenant_id=actor.tenant_id,
        actor_user_id=actor.id,
        action="user.create",
        target_type="user",
        target_id=user.id,
        metadata={"username": user.username, "email": user.email},
        ip=ip,
        ua=ua,
    )
    await db.commit()
    return _to_out(user)


@router.get("/users/{user_id}", response_model=UserOut)
async def get_user(
    user_id: str,
    actor: User = Depends(require_permission("user.manage")),
    db: AsyncSession = Depends(get_db),
) -> UserOut:
    user = await _load_user_for_tenant(db, user_id, actor.tenant_id)
    return _to_out(user)


@router.patch("/users/{user_id}", response_model=UserOut)
async def update_user(
    user_id: str,
    body: UpdateUserBody,
    request: Request,
    actor: User = Depends(require_permission("user.manage")),
    db: AsyncSession = Depends(get_db),
) -> UserOut:
    user = await _load_user_for_tenant(db, user_id, actor.tenant_id)

    changes: dict[str, Any] = {}
    if body.email is not None and body.email != user.email:
        user.email = str(body.email)
        changes["email"] = user.email
    if body.display_name is not None:
        user.display_name = body.display_name
        changes["display_name"] = body.display_name
    if body.password is not None:
        user.password_hash = hash_password(body.password)
        changes["password_changed"] = True
    if body.mfa_enabled is not None:
        user.mfa_enabled = 1 if body.mfa_enabled else 0
        changes["mfa_enabled"] = bool(body.mfa_enabled)

    user.updated_at = utc_now_iso()
    await db.flush()

    ip, ua = _client_addr(request)
    await record_audit(
        db,
        tenant_id=actor.tenant_id,
        actor_user_id=actor.id,
        action="user.update",
        target_type="user",
        target_id=user.id,
        metadata=changes or None,
        ip=ip,
        ua=ua,
    )
    await db.commit()
    return _to_out(user)


@router.delete("/users/{user_id}", response_model=DeletedOut)
async def delete_user(
    user_id: str,
    request: Request,
    actor: User = Depends(require_permission("user.manage")),
    db: AsyncSession = Depends(get_db),
) -> DeletedOut:
    user = await _load_user_for_tenant(db, user_id, actor.tenant_id)
    user.deleted_at = utc_now_iso()
    user.updated_at = user.deleted_at
    await db.flush()

    ip, ua = _client_addr(request)
    await record_audit(
        db,
        tenant_id=actor.tenant_id,
        actor_user_id=actor.id,
        action="user.delete",
        target_type="user",
        target_id=user.id,
        ip=ip,
        ua=ua,
    )
    await db.commit()
    return DeletedOut()


@router.post("/users/{user_id}/roles", response_model=UserOut)
async def assign_roles(
    user_id: str,
    body: AssignRolesBody,
    request: Request,
    actor: User = Depends(require_permission("user.manage")),
    db: AsyncSession = Depends(get_db),
) -> UserOut:
    """Replace the user's role set with ``body.role_ids``.

    Roles must belong to the same tenant (or be system roles with
    ``tenant_id IS NULL``).
    """
    user = await _load_user_for_tenant(db, user_id, actor.tenant_id)

    # Validate roles belong to the tenant (or are system roles).
    if body.role_ids:
        result = await db.execute(
            select(Role).where(Role.id.in_(body.role_ids))
        )
        rows = result.scalars().all()
        if len(rows) != len(set(body.role_ids)):
            raise NotFoundError("One or more roles not found")
        for role in rows:
            if role.tenant_id is not None and role.tenant_id != actor.tenant_id:
                raise TenantIsolationError()

    # Wipe existing roles and add new ones.
    await db.execute(
        UserRole.__table__.delete().where(UserRole.user_id == user.id)
    )
    for role_id in body.role_ids:
        db.add(UserRole(user_id=user.id, role_id=role_id))
    user.updated_at = utc_now_iso()
    await db.flush()

    ip, ua = _client_addr(request)
    await record_audit(
        db,
        tenant_id=actor.tenant_id,
        actor_user_id=actor.id,
        action="user.assign_roles",
        target_type="user",
        target_id=user.id,
        metadata={"role_ids": body.role_ids},
        ip=ip,
        ua=ua,
    )
    await db.commit()
    return _to_out(user)


@router.post("/users/me/password", response_model=UserOut)
async def change_my_password(
    body: PasswordChangeBody,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserOut:
    """Change the current user's password.

    Used by the forced-rotation flow when ``must_change_password`` is true on
    the user's preferences. During forced rotation ``current_password`` may
    be omitted (the user has just authenticated). Outside of forced rotation
    ``current_password`` is required and must verify.
    """
    try:
        prefs_pre = json.loads(user.preferences_json) if user.preferences_json else {}
    except (TypeError, ValueError):
        prefs_pre = {}
    forced_rotation = bool(prefs_pre.get("must_change_password", False))

    if not forced_rotation:
        if not body.current_password or not verify_password(
            body.current_password, user.password_hash
        ):
            raise ValidationFailedError("Current password is incorrect")

    if not body.new_password or len(body.new_password) < 8:
        raise ValidationFailedError("New password must be at least 8 characters")

    # Reject the bootstrap default and trivial values regardless of who is
    # changing — the forced-rotation flow exists precisely to retire admin123.
    forbidden = {"admin", "admin123", "password", user.username.lower()}
    if body.new_password.lower() in forbidden:
        raise ValidationFailedError(
            "Choose a new password — the default 'admin123', your username, "
            "and common values are not allowed."
        )
    if verify_password(body.new_password, user.password_hash):
        raise ValidationFailedError(
            "New password must be different from the current password."
        )

    user.password_hash = hash_password(body.new_password)
    prefs = dict(prefs_pre)
    prefs.pop("must_change_password", None)
    user.preferences_json = json.dumps(prefs)
    user.updated_at = utc_now_iso()
    await db.flush()

    ip, ua = _client_addr(request)
    await record_audit(
        db,
        tenant_id=user.tenant_id,
        actor_user_id=user.id,
        action="user.password_change",
        target_type="user",
        target_id=user.id,
        ip=ip,
        ua=ua,
    )
    await db.commit()
    return _to_out(user)
