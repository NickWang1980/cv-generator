"""WebSocket endpoint streaming RPA application progress.

Connects clients to ``/ws/apply/{job_id}?token=<jwt>`` and forwards messages
from the Redis pub/sub channel ``apply:{job_id}``. A message of the shape
``{"type": "captcha_needed", ...}`` is passed through verbatim — the
frontend uses it to show the captcha-pause overlay.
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
_logger = get_logger("apps.api.ws.apply")


def _channel(job_id: str) -> str:
    return f"apply:{job_id}"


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

            # captcha_needed is forwarded verbatim — the frontend triggers
            # a pause UI on this message type.
            if isinstance(payload, dict) and payload.get("type") == "captcha_needed":
                _logger.info(
                    "apply_ws_captcha_needed",
                    channel=channel,
                )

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


@router.websocket("/apply/{job_id}")
async def apply_ws(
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
            # Receive any client messages (e.g. captcha resume signal) and
            # republish onto the same channel so the worker can react.
            text = await ws.receive_text()
            try:
                msg = json.loads(text)
            except json.JSONDecodeError:
                msg = {"raw": text}
            try:
                client = aioredis.from_url(settings.redis_url, decode_responses=True)
                await client.publish(channel, json.dumps(msg))
                await client.close()
            except Exception as exc:  # noqa: BLE001
                _logger.warning("apply_ws_publish_failed", error=str(exc))
    except WebSocketDisconnect:
        _logger.debug("apply_ws_client_disconnected", job_id=job_id)
    except Exception as exc:  # noqa: BLE001
        _logger.warning("apply_ws_error", job_id=job_id, error=str(exc))
    finally:
        pump_task.cancel()
        try:
            await pump_task
        except (asyncio.CancelledError, Exception):  # noqa: BLE001
            pass
        await manager.disconnect(ws, channel)
