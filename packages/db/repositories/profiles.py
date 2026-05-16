"""Repository for the `profiles` table."""
from __future__ import annotations

from typing import Optional, Sequence

from sqlalchemy import select, update

from packages.db.models import Profile
from packages.db.repositories.base import BaseRepository, _utcnow_iso


class ProfileRepository(BaseRepository[Profile]):
    model = Profile

    async def list_for_user(
        self, tenant_id: str, user_id: str
    ) -> Sequence[Profile]:
        stmt = select(Profile).where(
            Profile.tenant_id == tenant_id,
            Profile.owner_user_id == user_id,
            Profile.deleted_at.is_(None),
        )
        result = await self.db.execute(stmt)
        return result.scalars().all()

    async def get_default_for_user(
        self, tenant_id: str, user_id: str
    ) -> Optional[Profile]:
        stmt = (
            select(Profile)
            .where(
                Profile.tenant_id == tenant_id,
                Profile.owner_user_id == user_id,
                Profile.deleted_at.is_(None),
                Profile.is_default == 1,
            )
            .limit(1)
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def set_default(self, profile_id: str, user_id: str) -> Optional[Profile]:
        """Mark `profile_id` as the default for `user_id`, clearing the flag
        on every other profile owned by the same user atomically within the
        current transaction."""
        target = await self.get(profile_id)
        if target is None or target.owner_user_id != user_id:
            return None

        now = _utcnow_iso()

        # Clear is_default on sibling profiles.
        clear_stmt = (
            update(Profile)
            .where(
                Profile.owner_user_id == user_id,
                Profile.tenant_id == target.tenant_id,
                Profile.id != profile_id,
                Profile.is_default == 1,
            )
            .values(is_default=0, updated_at=now)
            .execution_options(synchronize_session=False)
        )
        await self.db.execute(clear_stmt)

        # Set is_default on the target profile.
        set_stmt = (
            update(Profile)
            .where(Profile.id == profile_id)
            .values(is_default=1, updated_at=now)
            .execution_options(synchronize_session=False)
        )
        await self.db.execute(set_stmt)

        await self.db.flush()
        return await self.get(profile_id)
