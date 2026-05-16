"""Per-user preferences endpoints.

See PRD §F7 (Settings). The ``users.preferences_json`` blob is the canonical
store for everything user-scoped that doesn't merit its own table — theme,
default profile, locale, auto-apply confirmation toggle, captcha wait
timeout, and headed-mode toggle for the Playwright worker.
"""
from __future__ import annotations

import json
from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from apps.api.deps import get_current_user
from packages.common.errors import ValidationFailedError
from packages.common.time import utc_now_iso
from packages.db.models import User
from packages.db.session import get_db
from packages.security.audit import record_audit


router = APIRouter(tags=["Settings"])


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------


class PreferencesOut(BaseModel):
    """Whitelisted projection of the user's ``preferences_json`` blob."""

    model_config = ConfigDict(extra="allow")

    theme: Literal["system", "light", "dark"] = "system"
    locale: str = "en"
    default_profile_id: Optional[str] = None
    auto_apply_confirm_before_submit: bool = True
    captcha_wait_timeout_seconds: int = Field(default=120, ge=0, le=900)
    headed_mode: bool = False
    must_change_password: bool = False
    extra: dict[str, Any] = Field(default_factory=dict)


class PatchPreferencesBody(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    theme: Optional[Literal["system", "light", "dark"]] = None
    locale: Optional[str] = None
    default_profile_id: Optional[str] = None
    auto_apply_confirm_before_submit: Optional[bool] = None
    captcha_wait_timeout_seconds: Optional[int] = Field(default=None, ge=0, le=900)
    headed_mode: Optional[bool] = None
    extra: Optional[dict[str, Any]] = None


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


_KNOWN_KEYS = {
    "theme",
    "locale",
    "default_profile_id",
    "auto_apply_confirm_before_submit",
    "captcha_wait_timeout_seconds",
    "headed_mode",
    "must_change_password",
}


def _load_prefs(user: User) -> dict[str, Any]:
    try:
        return json.loads(user.preferences_json) if user.preferences_json else {}
    except (TypeError, ValueError):
        return {}


def _project(prefs: dict[str, Any]) -> PreferencesOut:
    return PreferencesOut(
        theme=prefs.get("theme") or "system",
        locale=prefs.get("locale") or "en",
        default_profile_id=prefs.get("default_profile_id"),
        auto_apply_confirm_before_submit=bool(
            prefs.get("auto_apply_confirm_before_submit", True)
        ),
        captcha_wait_timeout_seconds=int(prefs.get("captcha_wait_timeout_seconds", 120)),
        headed_mode=bool(prefs.get("headed_mode", False)),
        must_change_password=bool(prefs.get("must_change_password", False)),
        extra={k: v for k, v in prefs.items() if k not in _KNOWN_KEYS},
    )


def _client_addr(request: Request) -> tuple[Optional[str], Optional[str]]:
    ip = request.client.host if request.client else None
    ua = request.headers.get("user-agent")
    return ip, ua


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.get("/settings", response_model=PreferencesOut)
async def get_settings_endpoint(
    user: User = Depends(get_current_user),
) -> PreferencesOut:
    return _project(_load_prefs(user))


@router.patch("/settings", response_model=PreferencesOut)
async def patch_settings(
    body: PatchPreferencesBody,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PreferencesOut:
    prefs = _load_prefs(user)
    changes: dict[str, Any] = {}

    data = body.model_dump(exclude_unset=True)
    extra_update = data.pop("extra", None)
    for key, value in data.items():
        prefs[key] = value
        changes[key] = value

    if extra_update is not None:
        if not isinstance(extra_update, dict):
            raise ValidationFailedError("extra must be a JSON object")
        for k, v in extra_update.items():
            if k in _KNOWN_KEYS:
                raise ValidationFailedError(
                    f"extra cannot contain reserved key: {k}"
                )
            prefs[k] = v
            changes[f"extra.{k}"] = v

    user.preferences_json = json.dumps(prefs, ensure_ascii=False)
    user.updated_at = utc_now_iso()

    ip, ua = _client_addr(request)
    await record_audit(
        db,
        tenant_id=user.tenant_id,
        actor_user_id=user.id,
        action="settings.update",
        target_type="user",
        target_id=user.id,
        metadata=changes or None,
        ip=ip,
        ua=ua,
    )
    await db.commit()
    return _project(prefs)
