import logging
from collections import defaultdict

from fastapi import WebSocket

logger = logging.getLogger(__name__)


class ConnectionManager:
    def __init__(self):
        self._batch_connections: dict[int, list[WebSocket]] = defaultdict(list)
        self._global_connections: list[WebSocket] = []

    async def connect_batch(self, batch_id: int, ws: WebSocket):
        await ws.accept()
        self._batch_connections[batch_id].append(ws)

    async def connect_global(self, ws: WebSocket):
        await ws.accept()
        self._global_connections.append(ws)

    def disconnect_batch(self, batch_id: int, ws: WebSocket):
        conns = self._batch_connections.get(batch_id, [])
        if ws in conns:
            conns.remove(ws)

    def disconnect_global(self, ws: WebSocket):
        if ws in self._global_connections:
            self._global_connections.remove(ws)

    async def send_to_batch(self, batch_id: int, data: dict):
        dead = []
        for ws in self._batch_connections.get(batch_id, []):
            try:
                await ws.send_json(data)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect_batch(batch_id, ws)

    async def send_to_global(self, data: dict):
        dead = []
        for ws in self._global_connections:
            try:
                await ws.send_json(data)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self._global_connections.remove(ws)


manager = ConnectionManager()
