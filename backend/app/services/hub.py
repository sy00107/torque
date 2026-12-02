"""WebSocket 허브. 어느 스레드에서든 publish() 로 장비 패널 갱신을 푸시한다."""
import asyncio
import json

from fastapi import WebSocket
from starlette.concurrency import run_in_threadpool

from ..database import db
from . import snapshot


class Hub:
    def __init__(self):
        self.loop: asyncio.AbstractEventLoop | None = None
        self.clients: set[WebSocket] = set()

    def publish(self, device_id: str, event: dict | None = None):
        if self.loop is None or self.loop.is_closed():
            return
        asyncio.run_coroutine_threadsafe(self._broadcast(device_id, event), self.loop)

    async def _broadcast(self, device_id, event):
        if not self.clients:
            return
        snap = await run_in_threadpool(self._snap, device_id)
        await self._send_all({"type": "device", "device": snap, "event": event})

    @staticmethod
    def _snap(device_id):
        with db.read() as conn:
            return snapshot.device_snapshot(conn, device_id)

    async def _send_all(self, payload):
        text = json.dumps(payload, ensure_ascii=False)
        dead = []
        for ws in list(self.clients):
            try:
                await ws.send_text(text)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.clients.discard(ws)


hub = Hub()
