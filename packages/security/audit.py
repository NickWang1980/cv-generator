from __future__ import annotations

import json
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from packages.common.ids import new_id
from packages.common.time import utc_now_iso

_INSERT_AUDIT_SQL = text(
    """
    INSERT INTO audit_log (
        id, tenant_id, actor_user_id, action,
        target_type, target_id, metadata_json,
        ip_address, user_agent, created_at
    ) VALUES (
        :id, :tenant_id, :actor_user_id, :action,
        :target_type, :target_id, :metadata_json,
        :ip_address, :user_agent, :created_at
    )
    """
)


async def record_audit(
    db: AsyncSession,
    *,
    tenant_id: str | None,
    actor_user_id: str | None,
    action: str,
    target_type: str | None = None,
    target_id: str | None = None,
    metadata: dict[str, Any] | None = None,
    ip: str | None = None,
    ua: str | None = None,
) -> None:
    """Insert a single row into the ``audit_log`` table.

    Caller is responsible for committing the surrounding transaction.
    """
    metadata_json = json.dumps(metadata, ensure_ascii=False) if metadata else None
    await db.execute(
        _INSERT_AUDIT_SQL,
        {
            "id": new_id(),
            "tenant_id": tenant_id,
            "actor_user_id": actor_user_id,
            "action": action,
            "target_type": target_type,
            "target_id": target_id,
            "metadata_json": metadata_json,
            "ip_address": ip,
            "user_agent": ua,
            "created_at": utc_now_iso(),
        },
    )
