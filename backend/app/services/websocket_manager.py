"""Unified WebSocket manager for /ws/live."""

from __future__ import annotations

import asyncio
from typing import Any, Dict, Set
from fastapi import WebSocket


class WebSocketManager:
    """Manages active /ws/live WebSocket clients and broadcasts updates safely."""

    def __init__(self) -> None:
        self._connections: Set[WebSocket] = set()
        self._lock = asyncio.Lock()

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        async with self._lock:
            self._connections.add(websocket)

    async def disconnect(self, websocket: WebSocket) -> None:
        async with self._lock:
            self._connections.discard(websocket)

    @property
    def client_count(self) -> int:
        return len(self._connections)

    async def broadcast_json(self, message: Dict[str, Any]) -> None:
        """Broadcast a JSON message to all connected clients, pruning dead sockets."""
        async with self._lock:
            targets = list(self._connections)

        if not targets:
            return

        dead: list[WebSocket] = []
        for ws in targets:
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)

        if dead:
            async with self._lock:
                for ws in dead:
                    self._connections.discard(ws)
