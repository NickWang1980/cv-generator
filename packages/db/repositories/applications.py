"""Repository for `applications`, `application_events`, `application_artifacts`."""
from __future__ import annotations

import json
import uuid
from typing import Any, Mapping, Optional, Sequence

from sqlalchemy import select

from packages.db.models import Application, ApplicationArtifact, ApplicationEvent
from packages.db.repositories.base import BaseRepository, _utcnow_iso


class ApplicationRepository(BaseRepository[Application]):
    model = Application

    async def list_by_status(
        self,
        tenant_id: str,
        user_id: str,
        status: Optional[str] = None,
    ) -> Sequence[Application]:
        stmt = select(Application).where(
            Application.tenant_id == tenant_id,
            Application.owner_user_id == user_id,
            Application.deleted_at.is_(None),
        )
        if status is not None:
            stmt = stmt.where(Application.status == status)
        stmt = stmt.order_by(Application.updated_at.desc())
        result = await self.db.execute(stmt)
        return result.scalars().all()

    async def add_event(
        self,
        application_id: str,
        event_type: str,
        payload: Optional[Mapping[str, Any]] = None,
    ) -> ApplicationEvent:
        event = ApplicationEvent(
            id=str(uuid.uuid4()),
            application_id=application_id,
            event_type=event_type,
            payload_json=json.dumps(payload) if payload is not None else None,
            created_at=_utcnow_iso(),
        )
        self.db.add(event)
        await self.db.flush()
        return event

    async def attach_artifact(
        self,
        application_id: str,
        attachment_id: str,
        kind: str,
    ) -> ApplicationArtifact:
        artifact = ApplicationArtifact(
            id=str(uuid.uuid4()),
            application_id=application_id,
            attachment_id=attachment_id,
            kind=kind,
        )
        self.db.add(artifact)
        await self.db.flush()
        return artifact
