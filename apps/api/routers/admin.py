"""Platform-admin endpoints — tenants management and audit log.

See PRD §F1 (Identity & Access). Every endpoint requires
``require_platform_admin``; cross-tenant exposure is intentional here because
the operator is a global super-user.
"""
from __future__ import annotations

import json
from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from apps.api.deps import require_platform_admin
from packages.common.errors import ConflictError, NotFoundError, ValidationFailedError
from packages.common.ids import new_id
from packages.common.time import utc_now_iso
from packages.db.models import Permission, Role, RolePermission, Tenant, User
from packages.db.session import get_db
from packages.security.audit import record_audit
from packages.security.crypto import generate_dek, seal_with_kek


router = APIRouter(tags=["Admin"])


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------


class TenantOut(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    name: str
    slug: str
    status: str
    created_at: str
    updated_at: str
    deleted_at: Optional[str] = None


class CreateTenantBody(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    name: str
    slug: str
    status: Literal["active", "suspended", "archived"] = "active"


class UpdateTenantBody(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    name: Optional[str] = None
    slug: Optional[str] = None
    status: Optional[Literal["active", "suspended", "archived"]] = None


class AuditEntryOut(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    tenant_id: Optional[str] = None
    actor_user_id: Optional[str] = None
    action: str
    target_type: Optional[str] = None
    target_id: Optional[str] = None
    metadata: Optional[dict[str, Any]] = None
    ip_address: Optional[str] = None
    user_agent: Optional[str] = None
    created_at: str


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


_ENSURE_TENANT_KEYS_SQL = text(
    """
    CREATE TABLE IF NOT EXISTS tenant_keys (
        tenant_id TEXT PRIMARY KEY,
        dek_enc BLOB NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """
)

_INSERT_TENANT_KEY_SQL = text(
    "INSERT INTO tenant_keys (tenant_id, dek_enc, created_at, updated_at) "
    "VALUES (:tenant_id, :dek_enc, :created_at, :updated_at)"
)


def _to_tenant_out(t: Tenant) -> TenantOut:
    return TenantOut(
        id=t.id,
        name=t.name,
        slug=t.slug,
        status=t.status,
        created_at=t.created_at,
        updated_at=t.updated_at,
        deleted_at=t.deleted_at,
    )


def _client_addr(request: Request) -> tuple[Optional[str], Optional[str]]:
    ip = request.client.host if request.client else None
    ua = request.headers.get("user-agent")
    return ip, ua


# ---------------------------------------------------------------------------
# Tenants
# ---------------------------------------------------------------------------


@router.get("/tenants", response_model=list[TenantOut])
async def list_tenants(
    _: User = Depends(require_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> list[TenantOut]:
    stmt = select(Tenant).where(Tenant.deleted_at.is_(None)).order_by(
        Tenant.created_at.desc()
    )
    result = await db.execute(stmt)
    return [_to_tenant_out(t) for t in result.scalars().all()]


@router.post("/tenants", response_model=TenantOut, status_code=201)
async def create_tenant(
    body: CreateTenantBody,
    request: Request,
    actor: User = Depends(require_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> TenantOut:
    # Uniqueness check on name and slug.
    dup = await db.execute(
        select(Tenant).where(
            (Tenant.name == body.name) | (Tenant.slug == body.slug),
            Tenant.deleted_at.is_(None),
        )
    )
    if dup.scalar_one_or_none() is not None:
        raise ConflictError("Tenant name or slug already exists")

    now = utc_now_iso()
    tenant = Tenant(
        id=new_id(),
        name=body.name,
        slug=body.slug,
        status=body.status,
        created_at=now,
        updated_at=now,
    )
    db.add(tenant)
    await db.flush()

    # Generate per-tenant DEK, seal with KEK, store in tenant_keys.
    await db.execute(_ENSURE_TENANT_KEYS_SQL)
    dek = generate_dek()
    sealed = seal_with_kek(dek)
    await db.execute(
        _INSERT_TENANT_KEY_SQL,
        {
            "tenant_id": tenant.id,
            "dek_enc": sealed,
            "created_at": now,
            "updated_at": now,
        },
    )

    ip, ua = _client_addr(request)
    await record_audit(
        db,
        tenant_id=tenant.id,
        actor_user_id=actor.id,
        action="tenant.create",
        target_type="tenant",
        target_id=tenant.id,
        metadata={"name": tenant.name, "slug": tenant.slug},
        ip=ip,
        ua=ua,
    )
    await db.commit()
    return _to_tenant_out(tenant)


@router.patch("/tenants/{tenant_id}", response_model=TenantOut)
async def update_tenant(
    tenant_id: str,
    body: UpdateTenantBody,
    request: Request,
    actor: User = Depends(require_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> TenantOut:
    tenant = await db.get(Tenant, tenant_id)
    if tenant is None or tenant.deleted_at is not None:
        raise NotFoundError("Tenant not found")

    changes: dict[str, Any] = {}
    if body.name is not None and body.name != tenant.name:
        tenant.name = body.name
        changes["name"] = body.name
    if body.slug is not None and body.slug != tenant.slug:
        tenant.slug = body.slug
        changes["slug"] = body.slug
    if body.status is not None and body.status != tenant.status:
        tenant.status = body.status
        changes["status"] = body.status

    tenant.updated_at = utc_now_iso()
    await db.flush()

    ip, ua = _client_addr(request)
    await record_audit(
        db,
        tenant_id=tenant.id,
        actor_user_id=actor.id,
        action="tenant.update",
        target_type="tenant",
        target_id=tenant.id,
        metadata=changes or None,
        ip=ip,
        ua=ua,
    )
    await db.commit()
    return _to_tenant_out(tenant)


# ---------------------------------------------------------------------------
# Audit log
# ---------------------------------------------------------------------------


_SELECT_AUDIT_SQL = text(
    """
    SELECT id, tenant_id, actor_user_id, action, target_type, target_id,
           metadata_json, ip_address, user_agent, created_at
    FROM audit_log
    WHERE (:tenant_id IS NULL OR tenant_id = :tenant_id)
      AND (:action IS NULL OR action = :action)
      AND (:actor_user_id IS NULL OR actor_user_id = :actor_user_id)
    ORDER BY created_at DESC
    LIMIT :limit OFFSET :offset
    """
)


@router.get("/audit-log", response_model=list[AuditEntryOut])
async def get_audit_log(
    tenant_id: Optional[str] = Query(default=None),
    action: Optional[str] = Query(default=None),
    actor_user_id: Optional[str] = Query(default=None),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
    _: User = Depends(require_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> list[AuditEntryOut]:
    if page < 1 or size < 1 or size > 100:
        raise ValidationFailedError("Invalid pagination parameters")
    offset = (page - 1) * size
    result = await db.execute(
        _SELECT_AUDIT_SQL,
        {
            "tenant_id": tenant_id,
            "action": action,
            "actor_user_id": actor_user_id,
            "limit": size,
            "offset": offset,
        },
    )
    out: list[AuditEntryOut] = []
    for row in result.mappings().all():
        meta_raw = row.get("metadata_json")
        try:
            meta = json.loads(meta_raw) if meta_raw else None
        except (TypeError, ValueError):
            meta = None
        out.append(
            AuditEntryOut(
                id=row["id"],
                tenant_id=row.get("tenant_id"),
                actor_user_id=row.get("actor_user_id"),
                action=row["action"],
                target_type=row.get("target_type"),
                target_id=row.get("target_id"),
                metadata=meta,
                ip_address=row.get("ip_address"),
                user_agent=row.get("user_agent"),
                created_at=row["created_at"],
            )
        )
    return out


# ---------------------------------------------------------------------------
# Roles & Permissions (PRD §F1)
# ---------------------------------------------------------------------------


class RoleOut(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str
    tenant_id: Optional[str] = None
    name: str
    description: Optional[str] = None


class CreateRoleBody(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    name: str
    description: Optional[str] = None
    tenant_id: Optional[str] = None  # None = system role


class UpdateRoleBody(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    name: Optional[str] = None
    description: Optional[str] = None


class PermissionOut(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str
    code: str
    description: Optional[str] = None


class AssignPermissionsBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    permission_ids: list[str]


def _role_to_out(r: Role) -> RoleOut:
    return RoleOut(
        id=r.id,
        tenant_id=r.tenant_id,
        name=r.name,
        description=getattr(r, "description", None),
    )


@router.get("/roles", response_model=list[RoleOut])
async def list_roles(
    tenant_id: Optional[str] = Query(default=None),
    _: User = Depends(require_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> list[RoleOut]:
    stmt = select(Role)
    if tenant_id is not None:
        # tenant-scoped roles for one tenant, plus system roles (tenant_id NULL)
        stmt = stmt.where((Role.tenant_id == tenant_id) | (Role.tenant_id.is_(None)))
    result = await db.execute(stmt.order_by(Role.tenant_id, Role.name))
    return [_role_to_out(r) for r in result.scalars().all()]


@router.post("/roles", response_model=RoleOut, status_code=201)
async def create_role(
    body: CreateRoleBody,
    request: Request,
    user: User = Depends(require_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> RoleOut:
    role = Role(
        id=new_id(),
        tenant_id=body.tenant_id,
        name=body.name,
        description=body.description,
    )
    db.add(role)
    try:
        await db.flush()
    except Exception as exc:  # noqa: BLE001
        raise ConflictError(f"Role name conflict: {exc}") from exc

    ip, ua = _client_addr(request)
    await record_audit(
        db,
        tenant_id=body.tenant_id,
        actor_user_id=user.id,
        action="role.create",
        target_type="role",
        target_id=role.id,
        ip=ip,
        ua=ua,
    )
    await db.commit()
    return _role_to_out(role)


@router.patch("/roles/{role_id}", response_model=RoleOut)
async def update_role(
    role_id: str,
    body: UpdateRoleBody,
    request: Request,
    user: User = Depends(require_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> RoleOut:
    role = await db.get(Role, role_id)
    if role is None:
        raise NotFoundError(f"Role {role_id} not found")
    if body.name is not None:
        role.name = body.name
    if body.description is not None:
        role.description = body.description
    await db.flush()

    ip, ua = _client_addr(request)
    await record_audit(
        db,
        tenant_id=role.tenant_id,
        actor_user_id=user.id,
        action="role.update",
        target_type="role",
        target_id=role.id,
        ip=ip,
        ua=ua,
    )
    await db.commit()
    return _role_to_out(role)


@router.delete("/roles/{role_id}", status_code=204)
async def delete_role(
    role_id: str,
    request: Request,
    user: User = Depends(require_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> None:
    role = await db.get(Role, role_id)
    if role is None:
        raise NotFoundError(f"Role {role_id} not found")
    # System roles are protected.
    if role.tenant_id is None and role.name in {"platform_admin", "tenant_admin", "member", "viewer"}:
        raise ValidationFailedError("System roles cannot be deleted")
    await db.delete(role)

    ip, ua = _client_addr(request)
    await record_audit(
        db,
        tenant_id=role.tenant_id,
        actor_user_id=user.id,
        action="role.delete",
        target_type="role",
        target_id=role_id,
        ip=ip,
        ua=ua,
    )
    await db.commit()


@router.get("/permissions", response_model=list[PermissionOut])
async def list_permissions(
    _: User = Depends(require_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> list[PermissionOut]:
    result = await db.execute(select(Permission).order_by(Permission.code))
    return [
        PermissionOut(id=p.id, code=p.code, description=p.description)
        for p in result.scalars().all()
    ]


@router.get("/roles/{role_id}/permissions", response_model=list[PermissionOut])
async def role_permissions(
    role_id: str,
    _: User = Depends(require_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> list[PermissionOut]:
    stmt = (
        select(Permission)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .where(RolePermission.role_id == role_id)
        .order_by(Permission.code)
    )
    result = await db.execute(stmt)
    return [
        PermissionOut(id=p.id, code=p.code, description=p.description)
        for p in result.scalars().all()
    ]


@router.post("/roles/{role_id}/permissions", response_model=list[PermissionOut])
async def set_role_permissions(
    role_id: str,
    body: AssignPermissionsBody,
    request: Request,
    user: User = Depends(require_platform_admin),
    db: AsyncSession = Depends(get_db),
) -> list[PermissionOut]:
    """Replace the permission set for a role with ``body.permission_ids``."""
    role = await db.get(Role, role_id)
    if role is None:
        raise NotFoundError(f"Role {role_id} not found")

    # Validate every supplied permission exists.
    if body.permission_ids:
        result = await db.execute(
            select(Permission).where(Permission.id.in_(body.permission_ids))
        )
        existing = {p.id: p for p in result.scalars().all()}
        missing = set(body.permission_ids) - existing.keys()
        if missing:
            raise NotFoundError(f"Permissions not found: {sorted(missing)}")

    # Wipe + re-add (simple, atomic within commit).
    await db.execute(
        text("DELETE FROM role_permissions WHERE role_id = :rid"),
        {"rid": role_id},
    )
    for pid in body.permission_ids:
        db.add(RolePermission(role_id=role_id, permission_id=pid))

    ip, ua = _client_addr(request)
    await record_audit(
        db,
        tenant_id=role.tenant_id,
        actor_user_id=user.id,
        action="role.permissions.set",
        target_type="role",
        target_id=role_id,
        metadata={"permission_ids": body.permission_ids},
        ip=ip,
        ua=ua,
    )
    await db.commit()

    # Return the updated permission set.
    stmt = (
        select(Permission)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .where(RolePermission.role_id == role_id)
        .order_by(Permission.code)
    )
    result = await db.execute(stmt)
    return [
        PermissionOut(id=p.id, code=p.code, description=p.description)
        for p in result.scalars().all()
    ]
