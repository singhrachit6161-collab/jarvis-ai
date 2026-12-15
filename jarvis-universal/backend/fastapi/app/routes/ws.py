"""WebSocket endpoint for real-time events.

Protocol (JSON messages):
  client -> {"type":"auth","token":"<access token or device token>","device_id":"<uuid, apps only>"}   (first, within 10 s)
  server -> {"type":"ready","user_id":...,"device_id":...,"online":[device ids]}
  client -> {"type":"ping"}                         server -> {"type":"pong"}
  client -> {"type":"status","status":{...}}        (battery, cpu, ... shared with the user's other devices)
  server -> events: device.status, message.new, conversation.updated, memory.changed, task.new, task.updated,
            device.revoked, stop, revoked
The token is sent in the first message rather than the URL so it never lands in access logs.
"""

from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app import db
from app.deps import principal_from_tokens
from app.hub import Connection, hub
from app.security import AuthError

router = APIRouter(tags=["realtime"])
log = logging.getLogger("jarvis.ws")


async def _set_online(user_id: str, device_id: str, online: bool, status: dict | None = None) -> None:
    async with db.user_tx(user_id) as conn:
        await conn.execute(
            "update jarvis.devices set online = $2, last_seen = now(), status = coalesce($3, status) where id = $1::uuid",
            device_id, online, status)


@router.websocket("/v1/ws")
async def websocket(ws: WebSocket) -> None:
    await ws.accept()
    try:
        first = await asyncio.wait_for(ws.receive_json(), timeout=10)
        if first.get("type") != "auth":
            raise AuthError("First message must be auth.")
        p = await principal_from_tokens(str(first.get("token") or ""), first.get("device_id") or None)
    except (asyncio.TimeoutError, AuthError, ValueError, WebSocketDisconnect, KeyError, TypeError) as e:
        try:
            await ws.send_json({"type": "error", "error": str(e) or "Authentication failed."})
            await ws.close(code=4001)
        except Exception:  # noqa: BLE001
            pass
        return

    conn = Connection(ws=ws, user_id=p.user_id, device_id=p.device_id)
    hub.add(conn)
    if p.device_id:
        await _set_online(p.user_id, p.device_id, True)
        await hub.publish(p.user_id, {"type": "device.status", "device_id": p.device_id, "online": True}, exclude_conn=conn.id)
    await conn.send({"type": "ready", "user_id": p.user_id, "device_id": p.device_id,
                     "online": sorted(hub.online_devices(p.user_id))})
    try:
        while True:
            msg = await ws.receive_json()
            kind = msg.get("type") if isinstance(msg, dict) else None
            if kind == "ping":
                await conn.send({"type": "pong"})
            elif kind == "status" and p.device_id and isinstance(msg.get("status"), dict):
                status = {k: v for k, v in list(msg["status"].items())[:20] if isinstance(v, (int, float, str, bool))}
                await _set_online(p.user_id, p.device_id, True, status)
                await hub.publish(p.user_id, {"type": "device.status", "device_id": p.device_id, "online": True,
                                              "status": status}, exclude_conn=conn.id)
    except (WebSocketDisconnect, RuntimeError, ValueError):
        pass
    finally:
        hub.remove(conn)
        if p.device_id and not hub.is_online(p.user_id, p.device_id):
            try:
                await _set_online(p.user_id, p.device_id, False)
            except Exception:  # noqa: BLE001 - device may have been revoked/deleted meanwhile
                pass
            await hub.publish(p.user_id, {"type": "device.status", "device_id": p.device_id, "online": False})
