"""Repositories for `search_runs` and `search_results`."""
from __future__ import annotations

import json
import uuid
from typing import Any, Mapping, Optional, Sequence

from sqlalchemy import select, update

from packages.db.models import SearchResult, SearchRun
from packages.db.repositories.base import BaseRepository, _utcnow_iso


_SEARCH_RESULT_COLUMNS = {
    "site_config_id",
    "external_id",
    "job_url",
    "job_title",
    "company",
    "location",
    "employment_type",
    "posted_at",
    "salary_text",
    "brief_jd",
    "full_jd",
    "key_skills_json",
    "match_score",
    "match_explain_json",
    "is_hidden",
    "is_starred",
    "raw_html_attachment_id",
}


class SearchRunRepository(BaseRepository[SearchRun]):
    model = SearchRun

    async def create_run(
        self,
        *,
        tenant_id: str,
        owner_user_id: str,
        profile_id: str,
        query_json: Mapping[str, Any] | str,
    ) -> SearchRun:
        payload = (
            query_json if isinstance(query_json, str) else json.dumps(query_json)
        )
        run = SearchRun(
            id=str(uuid.uuid4()),
            tenant_id=tenant_id,
            owner_user_id=owner_user_id,
            profile_id=profile_id,
            query_json=payload,
            status="queued",
            total_found=0,
            created_at=_utcnow_iso(),
        )
        self.db.add(run)
        await self.db.flush()
        return run

    async def update_status(
        self,
        run_id: str,
        status: str,
        totals: Optional[Mapping[str, Any]] = None,
    ) -> Optional[SearchRun]:
        """Update run status and optional totals/timing fields.

        `totals` may include any of: `total_found`, `started_at`, `finished_at`.
        """
        values: dict[str, Any] = {"status": status}
        if totals:
            for key in ("total_found", "started_at", "finished_at"):
                if key in totals:
                    values[key] = totals[key]
        if status == "running" and "started_at" not in values:
            values["started_at"] = _utcnow_iso()
        if status in {"succeeded", "failed", "partial", "cancelled"} and "finished_at" not in values:
            values["finished_at"] = _utcnow_iso()

        stmt = (
            update(SearchRun)
            .where(SearchRun.id == run_id)
            .values(**values)
            .execution_options(synchronize_session=False)
        )
        await self.db.execute(stmt)
        return await self.get(run_id)


class SearchResultRepository(BaseRepository[SearchResult]):
    model = SearchResult

    async def add_result(
        self, run_id: str, listing: Mapping[str, Any]
    ) -> SearchResult:
        """Insert a scraped listing under `run_id`. Unknown keys are ignored
        so callers can pass a raw scraper payload directly."""
        kwargs: dict[str, Any] = {
            k: v for k, v in listing.items() if k in _SEARCH_RESULT_COLUMNS
        }
        # Serialize dict/list values for the *_json columns if provided as objects.
        for json_field in ("key_skills_json", "match_explain_json"):
            v = kwargs.get(json_field)
            if v is not None and not isinstance(v, str):
                kwargs[json_field] = json.dumps(v)

        result = SearchResult(
            id=str(uuid.uuid4()),
            search_run_id=run_id,
            created_at=_utcnow_iso(),
            **kwargs,
        )
        self.db.add(result)
        await self.db.flush()
        return result

    async def list_results(
        self,
        run_id: str,
        sort: str = "match_score",
        filters: Optional[Mapping[str, Any]] = None,
    ) -> Sequence[SearchResult]:
        stmt = select(SearchResult).where(SearchResult.search_run_id == run_id)

        cols = SearchResult.__table__.c
        for key, value in (filters or {}).items():
            if key in cols:
                stmt = stmt.where(cols[key] == value)

        sort_col_name = sort.lstrip("-")
        descending = sort.startswith("-") or sort_col_name == "match_score"
        sort_col = cols.get(sort_col_name, cols.match_score)
        stmt = stmt.order_by(sort_col.desc() if descending else sort_col.asc())

        result = await self.db.execute(stmt)
        return result.scalars().all()
