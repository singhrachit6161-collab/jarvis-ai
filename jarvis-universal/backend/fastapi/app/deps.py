"""Request authentication: a user access token (apps) or a device token (desktop agent)."""

from __future__ import annotations

from typing import Any

from fastapi import Header, HTTPException, status

from app import db
from app.security import DEVICE_TOKEN_PREFIX, AuthError, Principal, hash_device_token, verify_access_token


async def principal_from_tokens(bearer: str | None, device_id: str | None = None) -> Principal:
    if not bearer:
        raise AuthError("Missing credentials.")
    if bearer.startswith(DEVICE_TOKEN_PREFIX):
        async with db.system_tx() as conn:
            r = await conn.fetchrow(
                "select id, user_id from jarvis.devices where token_hash = $1 and revoked_at is null",
                hash_device_token(bearer))
        if not r:
            raise AuthError("Unknown or revoked device.")
        return Principal(user_id=str(r["user_id"]), device_id=str(r["id"]), via_device_token=True)

    p = verify_access_token(bearer)
    if device_id:
        # An app signed in as the user names the device it runs on; it must be theirs and not revoked.
        async with db.user_tx(p.user_id) as conn:
            ok = await conn.fetchval("select 1 from jarvis.devices where id = $1::uuid and revoked_at is null", device_id)
        if not ok:
            raise AuthError("This device was revoked or does not belong to you. Register it again.")
        p.device_id = device_id
    return p


async def current_principal(
    authorization: str | None = Header(default=None),
    x_device_id: str | None = Header(default=None),
) -> Principal:
    token = authorization[7:].strip() if authorization and authorization.lower().startswith("bearer ") else None
    try:
        return await principal_from_tokens(token, x_device_id)
    except AuthError as e:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(e)) from e
    except ValueError as e:  # malformed uuid in X-Device-Id
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Malformed device id.") from e


async def audit(user_id: str, device_id: str | None, action: str, detail: dict[str, Any] | None = None, ok: bool = True) -> None:
    async with db.user_tx(user_id) as conn:
        await conn.execute(
            "insert into jarvis.activity_log(user_id, device_id, action, detail, ok) values ($1::uuid, $2::uuid, $3, $4, $5)",
            user_id, device_id, action, detail or {}, ok)
