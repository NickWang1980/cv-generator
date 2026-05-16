"""WebSocket connection manager.

Tracks active connections grouped by an arbitrary channel string so that
publishers (e.g. Celery workers via Redis pub/sub) can broadcast a single
JSON message to every subscriber of the channel.
"""
from __future__ import annotations

import asyncio
from collections import defaultdict
from typing import Any

from fastapi import WebSocket

from packages.common.logging import get_logger

_logger = get_logger("apps.api.ws.manager")


class ConnectionManager:
    """Track WebSocket subscribers per channel and broadcast messages."""

    def __init__(self) -> None:
        self._channels: dict[str, set[WebSocket]] = defaultdict(set)
        self._lock = asyncio.Lock()

    async def connect(self, ws: WebSocket, channel: str) -> None:
        """Register an already-accepted WebSocket against ``channel``."""
        async with self._lock:
            self._channels[channel].add(ws)
        _logger.debug("ws_connected", channel=channel, total=len(self._channels[channel]))

    async def disconnect(self, ws: WebSocket, channel: str | None = None) -> None:
        """Remove a WebSocket from one or all channels."""
        async with self._lock:
            if channel is not None:
                self._channels.get(channel, set()).discard(ws)
                if not self._channels.get(channel):
                    self._channels.pop(channel, None)
            else:
                empty: list[str] = []
                for chan, sockets in self._channels.items():
                    sockets.discard(ws)
                    if not sockets:
                        empty.append(chan)
                for chan in empty:
                    self._channels.pop(chan, None)
        _logger.debug("ws_disconnected", channel=channel)

    async def broadcast(self, channel: str, message: Any) -> None:
        """Send ``message`` as JSON to every subscriber of ``channel``."""
        async with self._lock:
            targets = list(self._channels.get(channel, set()))
        dead: list[WebSocket] = []
        for ws in targets:
            try:
                await ws.send_json(message)
            except Exception as exc:  # noqa: BLE001 - record and drop
                _logger.debug("ws_send_failed", error=str(exc))
                dead.append(ws)
        if dead:
            async with self._lock:
                for ws in dead:
                    self._channels.get(channel, set()).discard(ws)


# Singleton — both apply.py and search.py share the same manager so that an
# eventual non-pubsub publisher (e.g. an in-process worker) could push to it
# directly.
manager = ConnectionManager()

__all__ = ["ConnectionManager", "manager"]
