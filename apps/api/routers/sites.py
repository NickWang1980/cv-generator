"""Site configuration + credential connect/disconnect.

See PRD §F3 (Matrix Job Search) and §F7 (Settings). Tenant admins enable or
disable job-board adapters here; per-user credentials are managed under
``site_credentials`` rows with encrypted fields.
"""
from __future__ import annotations

import json
import secrets
from typing import Any, Optional

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.api.deps import get_current_user, require_permission
from packages.common.errors import (
    NotFoundError,
    TenantIsolationError,
    ValidationFailedError,
)
from packages.common.ids import new_id
from packages.common.time import utc_now_iso
from packages.db.models import SiteConfig, SiteCredential, User
from packages.db.session import get_db
from packages.security.audit import record_audit


router = APIRouter(tags=["Sites"])


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------


class SiteOut(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    tenant_id: str
    site_code: str
    display_name: str
    base_url: str
    search_url_template: Optional[str] = None
    is_enabled: bool
    scraper_module: str
    config: Optional[dict[str, Any]] = None
    rate_limit_per_min: Optional[int] = None
    created_at: str
    updated_at: str
    credential_status: Optional[str] = None
    last_login_at: Optional[str] = None


class UpdateSiteBody(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    display_name: Optional[str] = None
    base_url: Optional[str] = None
    search_url_template: Optional[str] = None
    is_enabled: Optional[bool] = None
    scraper_module: Optional[str] = None
    config: Optional[dict[str, Any]] = None
    rate_limit_per_min: Optional[int] = None


class ConnectOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_token: str
    expires_in: int
    site_credential_id: str
    status: str = "connecting"


class DisconnectOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    disconnected: bool = True


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _client_addr(request: Request) -> tuple[Optional[str], Optional[str]]:
    ip = request.client.host if request.client else None
    ua = request.headers.get("user-agent")
    return ip, ua


def _parse_config(raw: Optional[str]) -> Optional[dict[str, Any]]:
    if not raw:
        return None
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return None


async def _site_to_out(
    db: AsyncSession, site: SiteConfig, user_id: str
) -> SiteOut:
    cred_stmt = select(SiteCredential).where(
        SiteCredential.site_config_id == site.id,
        SiteCredential.owner_user_id == user_id,
    )
    cred = (await db.execute(cred_stmt)).scalar_one_or_none()
    return SiteOut(
        id=site.id,
        tenant_id=site.tenant_id,
        site_code=site.site_code,
        display_name=site.display_name,
        base_url=site.base_url,
        search_url_template=site.search_url_template,
        is_enabled=bool(site.is_enabled),
        scraper_module=site.scraper_module,
        config=_parse_config(site.config_json),
        rate_limit_per_min=site.rate_limit_per_min,
        created_at=site.created_at,
        updated_at=site.updated_at,
        credential_status=cred.status if cred else None,
        last_login_at=cred.last_login_at if cred else None,
    )


async def _load_site(
    db: AsyncSession, site_id: str, tenant_id: str
) -> SiteConfig:
    site = await db.get(SiteConfig, site_id)
    if site is None:
        raise NotFoundError("Site not found")
    if site.tenant_id != tenant_id:
        raise TenantIsolationError()
    return site


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.get("/sites", response_model=list[SiteOut])
async def list_sites(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[SiteOut]:
    stmt = (
        select(SiteConfig)
        .where(SiteConfig.tenant_id == user.tenant_id)
        .order_by(SiteConfig.display_name.asc())
    )
    result = await db.execute(stmt)
    return [await _site_to_out(db, s, user.id) for s in result.scalars().all()]


@router.patch("/sites/{site_id}", response_model=SiteOut)
async def update_site(
    site_id: str,
    body: UpdateSiteBody,
    request: Request,
    user: User = Depends(require_permission("site.manage")),
    db: AsyncSession = Depends(get_db),
) -> SiteOut:
    site = await _load_site(db, site_id, user.tenant_id)

    changes: dict[str, Any] = {}
    if body.display_name is not None:
        site.display_name = body.display_name
        changes["display_name"] = body.display_name
    if body.base_url is not None:
        site.base_url = body.base_url
        changes["base_url"] = body.base_url
    if body.search_url_template is not None:
        site.search_url_template = body.search_url_template
        changes["search_url_template"] = body.search_url_template
    if body.is_enabled is not None:
        site.is_enabled = 1 if body.is_enabled else 0
        changes["is_enabled"] = bool(body.is_enabled)
    if body.scraper_module is not None:
        site.scraper_module = body.scraper_module
        changes["scraper_module"] = body.scraper_module
    if body.config is not None:
        site.config_json = json.dumps(body.config, ensure_ascii=False)
        changes["config"] = body.config
    if body.rate_limit_per_min is not None:
        site.rate_limit_per_min = body.rate_limit_per_min
        changes["rate_limit_per_min"] = body.rate_limit_per_min
    site.updated_at = utc_now_iso()
    await db.flush()

    ip, ua = _client_addr(request)
    await record_audit(
        db,
        tenant_id=user.tenant_id,
        actor_user_id=user.id,
        action="site.update",
        target_type="site_config",
        target_id=site.id,
        metadata=changes or None,
        ip=ip,
        ua=ua,
    )
    await db.commit()
    return await _site_to_out(db, site, user.id)


@router.post("/sites/{site_id}/connect", response_model=ConnectOut)
async def connect_site(
    site_id: str,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ConnectOut:
    """Issue a short-lived session token used by the headed Playwright login
    window to register cookies after the user signs in interactively.

    For now we only persist a placeholder ``site_credentials`` row with
    ``status='connecting'`` and return the token; the worker process
    validates and re-encrypts the cookies once the login completes.
    """
    site = await _load_site(db, site_id, user.tenant_id)

    cred_stmt = select(SiteCredential).where(
        SiteCredential.site_config_id == site.id,
        SiteCredential.owner_user_id == user.id,
    )
    cred = (await db.execute(cred_stmt)).scalar_one_or_none()

    if cred is None:
        cred = SiteCredential(
            id=new_id(),
            tenant_id=user.tenant_id,
            owner_user_id=user.id,
            site_config_id=site.id,
            status="disconnected",
        )
        db.add(cred)

    cred.status = "disconnected"  # will be set to 'connected' by worker
    # Mark as connecting via the special "expired" sentinel is incorrect — we
    # have to stay within the schema's CHECK constraint; "disconnected" is the
    # safe placeholder while the headed login is in flight.
    token = secrets.token_urlsafe(32)
    cred.last_validated_at = utc_now_iso()
    await db.flush()

    ip, ua = _client_addr(request)
    await record_audit(
        db,
        tenant_id=user.tenant_id,
        actor_user_id=user.id,
        action="site.connect",
        target_type="site_credential",
        target_id=cred.id,
        metadata={"site_id": site.id, "site_code": site.site_code},
        ip=ip,
        ua=ua,
    )
    await db.commit()
    return ConnectOut(
        session_token=token,
        expires_in=600,
        site_credential_id=cred.id,
    )


@router.post("/sites/{site_id}/disconnect", response_model=DisconnectOut)
async def disconnect_site(
    site_id: str,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DisconnectOut:
    site = await _load_site(db, site_id, user.tenant_id)

    cred_stmt = select(SiteCredential).where(
        SiteCredential.site_config_id == site.id,
        SiteCredential.owner_user_id == user.id,
    )
    cred = (await db.execute(cred_stmt)).scalar_one_or_none()
    if cred is None:
        raise NotFoundError("No active credential to disconnect")

    cred.username_enc = None
    cred.password_enc = None
    cred.cookies_enc = None
    cred.status = "disconnected"
    cred.last_validated_at = utc_now_iso()
    await db.flush()

    ip, ua = _client_addr(request)
    await record_audit(
        db,
        tenant_id=user.tenant_id,
        actor_user_id=user.id,
        action="site.disconnect",
        target_type="site_credential",
        target_id=cred.id,
        metadata={"site_id": site.id, "site_code": site.site_code},
        ip=ip,
        ua=ua,
    )
    await db.commit()
    return DisconnectOut()
