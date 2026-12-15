"""Real-time hub: tracks connected devices per user and pushes events to them over WebSockets.

Single-process. To run several backend workers, put a pub/sub (e.g. Redis or Supabase Realtime) behind
`publish` so every worker sees every event; the API does not change.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from dataclasses import dataclass, field
from typing import Any

from fastapi import WebSocket

log = logging.getLogger("jarvis.hub")


@dataclass
class Connection:
    ws: WebSocket
    user_id: str
    device_id: str | None
    id: str = field(default_factory=lambda: uuid.uuid4().hex)

    async def send(self, event: dict[str, Any]) -> bool:
        try:
            await self.ws.send_json(event)
            return True
        except Exception:  # noqa: BLE001 - a dead socket is cleaned up by its reader loop
            return False


class Hub:
    def __init__(self) -> None:
        self._by_user: dict[str, dict[str, Connection]] = {}
        self._waiters: dict[str, asyncio.Future] = {}   # task id -> future resolved when the task finishes

    def add(self, c: Connection) -> None:
        self._by_user.setdefault(c.user_id, {})[c.id] = c

    def remove(self, c: Connection) -> None:
        conns = self._by_user.get(c.user_id, {})
        conns.pop(c.id, None)
        if not conns:
            self._by_user.pop(c.user_id, None)

    def online_devices(self, user_id: str) -> set[str]:
        return {c.device_id for c in self._by_user.get(user_id, {}).values() if c.device_id}

    def is_online(self, user_id: str, device_id: str) -> bool:
        return device_id in self.online_devices(user_id)

    async def publish(self, user_id: str, event: dict[str, Any], *, exclude_conn: str | None = None) -> int:
        sent = 0
        for c in list(self._by_user.get(user_id, {}).values()):
            if c.id != exclude_conn and await c.send(event):
                sent += 1
        return sent

    async def send_to_device(self, user_id: str, device_id: str, event: dict[str, Any]) -> bool:
        ok = False
        for c in list(self._by_user.get(user_id, {}).values()):
            if c.device_id == device_id:
                ok = await c.send(event) or ok
        return ok

    async def kick_device(self, user_id: str, device_id: str, reason: str) -> None:
        for c in list(self._by_user.get(user_id, {}).values()):
            if c.device_id == device_id:
                await c.send({"type": "revoked", "reason": reason})
                try:
                    await c.ws.close(code=4003, reason=reason)
                except Exception:  # noqa: BLE001
                    pass
                self.remove(c)

    # ---- waiting for remote task completion (used by the AI when it runs a command on another device) ----
    def expect(self, task_id: str) -> asyncio.Future:
        fut = asyncio.get_running_loop().create_future()
        self._waiters[task_id] = fut
        return fut

    def resolve(self, task_id: str, task: dict[str, Any]) -> None:
        fut = self._waiters.pop(task_id, None)
        if fut and not fut.done():
            fut.set_result(task)

    def forget(self, task_id: str) -> None:
        self._waiters.pop(task_id, None)


hub = Hub()
