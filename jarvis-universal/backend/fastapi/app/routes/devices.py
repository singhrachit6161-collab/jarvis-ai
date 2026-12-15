"""Device registration, listing, status and remote revocation."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import db
from app.deps import audit, current_principal
from app.hub import hub
from app.security import Principal, new_device_token

router = APIRouter(prefix="/v1/devices", tags=["devices"])

COLS = "id, name, platform, kind, capabilities, status, online, last_seen, revoked_at, created_at"


class DeviceIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    platform: Literal["windows", "android", "ios", "macos", "linux", "web"]
    kind: Literal["app", "agent"] = "app"
    # What this device can do when another device sends it a command, e.g. ["open_app", "notify"].
    capabilities: list[str] = Field(default_factory=list, max_length=100)


@router.post("")
async def register(body: DeviceIn, p: Principal = Depends(current_principal)) -> dict:
    if p.via_device_token:
        raise HTTPException(403, "A device cannot register other devices. Sign in as the user.")
    token, token_hash = new_device_token()
    caps = [c for c in body.capabilities if c.replace("_", "").isalnum() and len(c) <= 64]
    async with db.user_tx(p.user_id) as conn:
        r = await conn.fetchrow(
            f"insert into jarvis.devices(user_id, name, platform, kind, capabilities, token_hash) "
            f"values ($1::uuid, $2, $3, $4, $5, $6) returning {COLS}",
            p.user_id, body.name.strip(), body.platform, body.kind, caps, token_hash)
    dev = db.row(r)
    await audit(p.user_id, dev["id"], "device.register", {"name": dev["name"], "platform": dev["platform"]})
    # The token is shown once. The server keeps only its SHA-256 hash.
    return {"device": dev, "device_token": token}


@router.get("")
async def list_devices(p: Principal = Depends(current_principal)) -> list[dict]:
    async with db.user_tx(p.user_id) as conn:
        rs = db.rows(await conn.fetch(f"select {COLS} from jarvis.devices where revoked_at is null order by created_at", ))
    online = hub.online_devices(p.user_id)
    for d in rs:
        d["online"] = d["id"] in online
        d["this_device"] = d["id"] == p.device_id
    return rs


class DevicePatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    capabilities: list[str] | None = Field(default=None, max_length=100)
    # APNs token (iOS). Only the device itself may set it; "" clears it. Never returned by the API.
    push_token: str | None = Field(default=None, pattern=r"^([0-9a-f]{64,200})?$")


@router.patch("/{device_id}")
async def update(device_id: str, body: DevicePatch, p: Principal = Depends(current_principal)) -> dict:
    if p.via_device_token and p.device_id != device_id:
        raise HTTPException(403, "A device can only update itself.")
    if body.push_token is not None and p.device_id != device_id:
        raise HTTPException(403, "Only the device itself can register its push token.")
    async with db.user_tx(p.user_id) as conn:
        r = await conn.fetchrow(
            f"update jarvis.devices set name = coalesce($2, name), capabilities = coalesce($3, capabilities), "
            f"push_token = case when $4::text is null then push_token else nullif($4::text, '') end "
            f"where id = $1::uuid and revoked_at is null returning {COLS}",
            device_id, body.name, body.capabilities, body.push_token)
    if not r:
        raise HTTPException(404, "Device not found.")
    return db.row(r)


@router.delete("/{device_id}")
async def revoke(device_id: str, p: Principal = Depends(current_principal)) -> dict:
    """Remote revocation: the device's token stops working at once and its live connection is closed."""
    if p.via_device_token and p.device_id != device_id:
        raise HTTPException(403, "Only the user (or the device itself) can revoke a device.")
    async with db.user_tx(p.user_id) as conn:
        r = await conn.fetchrow(
            "update jarvis.devices set revoked_at = now(), online = false where id = $1::uuid and revoked_at is null "
            "returning id, name", device_id)
        if r:
            await conn.execute("update jarvis.tasks set status = 'cancelled', result = 'Device revoked.' "
                               "where target_device = $1::uuid and status in ('pending','sent','awaiting_confirmation')",
                               device_id)
    if not r:
        raise HTTPException(404, "Device not found.")
    await hub.kick_device(p.user_id, device_id, "revoked")
    await hub.publish(p.user_id, {"type": "device.revoked", "device_id": device_id})
    await audit(p.user_id, p.device_id, "device.revoke", {"device_id": device_id, "name": r["name"]})
    return {"revoked": device_id}
