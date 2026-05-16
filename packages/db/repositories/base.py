"""Generic tenant-scoped repository base for SQLAlchemy 2.x async."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Generic, Mapping, Optional, Sequence, Type, TypeVar

from sqlalchemy import Select, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from packages.db.models import Base

T = TypeVar("T", bound=Base)


def _utcnow_iso() -> str:
    """UTC ISO-8601 timestamp; matches the PRD convention for `*_at` columns."""
    return datetime.now(timezone.utc).isoformat()


class BaseRepository(Generic[T]):
    """Common CRUD helpers with tenant scoping and soft-delete awareness.

    Concrete repositories must set `model` to the mapped class they manage.
    """

    model: Type[T]

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    # ------------------------------------------------------------------ scope
    def _scope(self, stmt: Select, tenant_id: str) -> Select:
        """Apply the standard tenant + soft-delete filter to a SELECT.

        Adds `WHERE tenant_id = :tid AND deleted_at IS NULL` only for columns
        that actually exist on the model; otherwise filters are skipped.
        """
        cols = self.model.__table__.c
        if "tenant_id" in cols:
            stmt = stmt.where(cols.tenant_id == tenant_id)
        if "deleted_at" in cols:
            stmt = stmt.where(cols.deleted_at.is_(None))
        return stmt

    # --------------------------------------------------------------- reads
    async def get(self, id: str) -> Optional[T]:
        return await self.db.get(self.model, id)

    async def list(self, filters: Optional[Mapping[str, Any]] = None) -> Sequence[T]:
        """List rows matching `filters` (column == value). Soft-deleted rows
        are excluded automatically when the model has a `deleted_at` column.
        """
        stmt: Select = select(self.model)
        cols = self.model.__table__.c
        if "deleted_at" in cols:
            stmt = stmt.where(cols.deleted_at.is_(None))
        for key, value in (filters or {}).items():
            if key in cols:
                stmt = stmt.where(cols[key] == value)
        result = await self.db.execute(stmt)
        return result.scalars().all()

    # --------------------------------------------------------------- writes
    async def create(self, obj: T) -> T:
        self.db.add(obj)
        await self.db.flush()
        return obj

    async def update(self, id: str, **fields: Any) -> Optional[T]:
        cols = self.model.__table__.c
        if "updated_at" in cols and "updated_at" not in fields:
            fields["updated_at"] = _utcnow_iso()
        if not fields:
            return await self.get(id)
        stmt = (
            update(self.model)
            .where(cols.id == id)
            .values(**fields)
            .execution_options(synchronize_session=False)
        )
        await self.db.execute(stmt)
        return await self.get(id)

    async def soft_delete(self, id: str) -> bool:
        """Set `deleted_at` to now. Returns False if the model does not
        support soft-delete (no `deleted_at` column)."""
        cols = self.model.__table__.c
        if "deleted_at" not in cols:
            return False
        values: dict[str, Any] = {"deleted_at": _utcnow_iso()}
        if "updated_at" in cols:
            values["updated_at"] = values["deleted_at"]
        stmt = (
            update(self.model)
            .where(cols.id == id)
            .values(**values)
            .execution_options(synchronize_session=False)
        )
        await self.db.execute(stmt)
        return True
