"""WebSocket endpoint streaming ``import_jobs`` progress.

Clients connect to ``/ws/import/{job_id}?token=<jwt>``. The endpoint
subscribes to the Redis pub/sub channel ``import:{job_id}`` and forwards
each JSON message to the connected WebSocket. Matches the search/apply
pattern.
"""
from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect, status
from redis import asyncio as aioredis

from apps.api.ws.manager import manager
from packages.common.config import get_settings
from packages.common.logging import get_logger
from packages.security.jwt import decode_token

router = APIRouter()
_logger = get_logger("apps.api.ws.import_progress")


def _channel(job_id: str) -> str:
    return f"import:{job_id}"


async def _authenticate(ws: WebSocket, token: str | None) -> dict | None:
    if not token:
        await ws.close(code=status.WS_1008_POLICY_VIOLATION)
        return None
    try:
        return decode_token(token)
    except Exception as exc:  # noqa: BLE001
        _logger.debug("ws_auth_failed", error=str(exc))
        await ws.close(code=status.WS_1008_POLICY_VIOLATION)
        return None


async def _pubsub_pump(redis_url: str, channel: str, ws: WebSocket) -> None:
    client = aioredis.from_url(redis_url, decode_responses=True)
    pubsub = client.pubsub()
    await pubsub.subscribe(channel)
    try:
        async for raw in pubsub.listen():
            if raw is None:
                continue
            if raw.get("type") != "message":
                continue
            data = raw.get("data")
            try:
                payload = json.loads(data) if isinstance(data, str) else data
            except json.JSONDecodeError:
                payload = {"raw": data}
            await ws.send_json(payload)
            await manager.broadcast(channel, payload)
    finally:
        try:
            await pubsub.unsubscribe(channel)
            await pubsub.close()
        except Exception:  # noqa: BLE001
            pass
        try:
            await client.close()
        except Exception:  # noqa: BLE001
            pass


@router.websocket("/import/{job_id}")
async def import_ws(
    ws: WebSocket,
    job_id: str,
    token: str | None = Query(default=None),
) -> None:
    await ws.accept()
    payload = await _authenticate(ws, token)
    if payload is None:
        return

    channel = _channel(job_id)
    await manager.connect(ws, channel)

    settings = get_settings()
    pump_task = asyncio.create_task(_pubsub_pump(settings.redis_url, channel, ws))

    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        _logger.debug("import_ws_client_disconnected", job_id=job_id)
    except Exception as exc:  # noqa: BLE001
        _logger.warning("import_ws_error", job_id=job_id, error=str(exc))
    finally:
        pump_task.cancel()
        try:
            await pump_task
        except (asyncio.CancelledError, Exception):  # noqa: BLE001
            pass
        await manager.disconnect(ws, channel)
