"""In-memory recent messages and websocket listeners."""
from __future__ import annotations

import asyncio
from collections import deque
from typing import Any

from app.config import settings


class AlertHub:
    def __init__(self) -> None:
        self.recent: deque[dict[str, Any]] = deque(maxlen=settings.RECENT_LIMIT)
        self._clients: set[Any] = set()
        self._loop: asyncio.AbstractEventLoop | None = None

    def bind(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def recent_messages(self) -> list[dict[str, Any]]:
        return [item for item in self.recent if not item.get("silent")]

    async def connect(self, websocket: Any) -> None:
        self._clients.add(websocket)

    def disconnect(self, websocket: Any) -> None:
        self._clients.discard(websocket)

    def publish(self, event: dict[str, Any]) -> None:
        if not event.get("silent"):
            self.recent.append(event)
        loop = self._loop
        if loop is None or not loop.is_running():
            return
        asyncio.run_coroutine_threadsafe(self._broadcast(event), loop)

    def clear(self, ids: list[str]) -> None:
        """Take resolved messages off the dashboard."""
        if not ids:
            return
        gone = set(ids)
        for item in [item for item in self.recent if item.get("id") in gone]:
            self.recent.remove(item)
        self.publish({"id": f"clear:{ids[0]}", "kind": "cleared", "silent": True, "clears": list(ids)})

    async def _broadcast(self, event: dict[str, Any]) -> None:
        dead: list[Any] = []
        for websocket in list(self._clients):
            try:
                await websocket.send_json(event)
            except Exception:
                dead.append(websocket)
        for websocket in dead:
            self._clients.discard(websocket)


hub = AlertHub()
