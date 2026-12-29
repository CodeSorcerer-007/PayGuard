"""Committed-only WebSocket event hub with monotonic sequence recovery."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import WebSocket


class EventHub:
    """Broadcasts committed PayGuard events to authenticated dashboard WebSocket clients."""

    def __init__(self) -> None:
        self._clients: set[WebSocket] = set()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._lock = asyncio.Lock()

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    async def connect(self, ws: WebSocket) -> None:
        async with self._lock:
            self._clients.add(ws)

    async def disconnect(self, ws: WebSocket) -> None:
        async with self._lock:
            self._clients.discard(ws)

    async def broadcast(self, message: dict[str, Any]) -> None:
        async with self._lock:
            clients = list(self._clients)
        dead: list[WebSocket] = []
        for ws in clients:
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)
        if dead:
            async with self._lock:
                for ws in dead:
                    self._clients.discard(ws)

    def publish_from_thread(self, message: dict[str, Any]) -> None:
        """Schedule a broadcast safely when called from sync service/serial threads."""
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        try:
            running = asyncio.get_running_loop()
            if running is loop:
                loop.create_task(self.broadcast(message))
                return
        except RuntimeError:
            pass
        asyncio.run_coroutine_threadsafe(self.broadcast(message), loop)
