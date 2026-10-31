"""Single-process in-memory connection manager: device_id -> active socket (SS2)."""
from __future__ import annotations

import asyncio

from fastapi import WebSocket


class ConnectionManager:
    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._sockets: dict[str, WebSocket] = {}
        self._hello_done: set[str] = set()
        self._extensions: dict[str, set[str]] = {}

    async def register(self, device_id: str, ws: WebSocket) -> WebSocket | None:
        """Store new socket; return evicted old socket (caller closes it with 1008)."""
        async with self._lock:
            old = self._sockets.get(device_id)
            self._sockets[device_id] = ws
            self._hello_done.discard(device_id)
            self._extensions.pop(device_id, None)
            return old if old is not ws else None

    async def mark_hello(self, device_id: str, ws: WebSocket, *, extensions: set[str] | None = None) -> bool:
        async with self._lock:
            if self._sockets.get(device_id) is not ws:
                return False
            self._hello_done.add(device_id)
            self._extensions[device_id] = set(extensions or ())
            return True

    async def supports(self, device_id: str, ws: WebSocket, extension: str) -> bool:
        async with self._lock:
            return (self._sockets.get(device_id) is ws and device_id in self._hello_done
                    and extension in self._extensions.get(device_id, set()))

    async def is_ready(self, device_id: str, ws: WebSocket | None = None) -> bool:
        async with self._lock:
            if device_id not in self._hello_done:
                return False
            if ws is not None and self._sockets.get(device_id) is not ws:
                return False
            return True

    async def get(self, device_id: str) -> WebSocket | None:
        async with self._lock:
            ws = self._sockets.get(device_id)
            if ws is None or device_id not in self._hello_done:
                return None
            return ws

    async def unregister(self, device_id: str, ws: WebSocket) -> bool:
        """Remove only if current; returns True when this socket owned the slot."""
        async with self._lock:
            if self._sockets.get(device_id) is ws:
                del self._sockets[device_id]
                self._hello_done.discard(device_id)
                self._extensions.pop(device_id, None)
                return True
            return False
