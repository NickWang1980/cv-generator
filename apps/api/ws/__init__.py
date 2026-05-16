"""WebSocket routing for the openJobsPredator API.

Exposes ``ws_router`` which is mounted at ``/ws`` by ``apps.api.main``.
Endpoints:

* ``ws://.../ws/search/{run_id}``  — search-run progress stream
* ``ws://.../ws/apply/{job_id}``   — application-run progress stream
* ``ws://.../ws/import/{job_id}``  — profile-import progress stream

All endpoints expect a JWT in the ``?token=`` query parameter for auth.
"""
from __future__ import annotations

from fastapi import APIRouter

from apps.api.ws.apply import router as _apply_router
from apps.api.ws.import_progress import router as _import_router
from apps.api.ws.search import router as _search_router

ws_router = APIRouter()
ws_router.include_router(_search_router)
ws_router.include_router(_apply_router)
ws_router.include_router(_import_router)

__all__ = ["ws_router"]
