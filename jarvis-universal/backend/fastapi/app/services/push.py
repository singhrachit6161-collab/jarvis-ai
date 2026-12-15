"""Push notifications to iPhones through Apple Push Notification service (token-based auth).

Optional: needs an Apple Developer Program membership and an APNs key (.p8). Configure APNS_KEY_FILE,
APNS_KEY_ID, APNS_TEAM_ID, APNS_TOPIC (the app's bundle id) and APNS_SANDBOX in .env. Without them, push is
off and everything else keeps working (devices that are online get events over the WebSocket).

Only used for notes/reminders sent to a device that is offline. Commands are never delivered by push:
a remote command runs only on a device that is online, authenticated and authorized.
"""

from __future__ import annotations

import logging
import re
import time
from pathlib import Path

import httpx
import jwt

from app import db
from app.config import settings

log = logging.getLogger("jarvis.push")
TOKEN_RE = re.compile(r"^[0-9a-f]{64,200}$")
_jwt_cache: tuple[float, str] | None = None
_client: httpx.AsyncClient | None = None


def enabled() -> bool:
    return bool(settings.apns_key_file and settings.apns_key_id and settings.apns_team_id and settings.apns_topic)


def _provider_token() -> str:
    """APNs provider JWT (ES256), reused for 50 minutes (Apple allows up to 60)."""
    global _jwt_cache
    now = time.time()
    if _jwt_cache and now - _jwt_cache[0] < 3000:
        return _jwt_cache[1]
    key = Path(settings.apns_key_file).read_text()
    token = jwt.encode({"iss": settings.apns_team_id, "iat": int(now)}, key, algorithm="ES256",
                       headers={"kid": settings.apns_key_id})
    _jwt_cache = (now, token)
    return token


def _host() -> str:
    return "https://api.sandbox.push.apple.com" if settings.apns_sandbox else "https://api.push.apple.com"


async def send(device_token: str, title: str, body: str, data: dict | None = None) -> tuple[bool, str]:
    """Returns (delivered_to_apns, reason)."""
    global _client
    if not enabled():
        return False, "push not configured"
    if not TOKEN_RE.match(device_token or ""):
        return False, "invalid device token"
    if _client is None:
        _client = httpx.AsyncClient(http2=True, timeout=10)
    payload = {"aps": {"alert": {"title": title[:120], "body": body[:500]}, "sound": "default"}, **(data or {})}
    try:
        r = await _client.post(
            f"{_host()}/3/device/{device_token}", json=payload,
            headers={"authorization": f"bearer {_provider_token()}", "apns-topic": settings.apns_topic,
                     "apns-push-type": "alert", "apns-priority": "10"})
    except (httpx.HTTPError, OSError, ValueError) as e:
        log.warning("APNs request failed: %s", e)
        return False, str(e)
    if r.status_code == 200:
        return True, "sent"
    reason = (r.json() if r.content else {}).get("reason", str(r.status_code))
    return False, reason


async def notify_device(user_id: str, device_id: str, title: str, body: str, data: dict | None = None) -> bool:
    """Push to one of the user's devices if it has an APNs token. Clears tokens Apple reports as dead."""
    if not enabled():
        return False
    async with db.user_tx(user_id) as conn:
        token = await conn.fetchval(
            "select push_token from jarvis.devices where id = $1::uuid and revoked_at is null and platform = 'ios'", device_id)
    if not token:
        return False
    ok, reason = await send(token, title, body, data)
    if not ok and reason in ("BadDeviceToken", "Unregistered", "DeviceTokenNotForTopic"):
        async with db.user_tx(user_id) as conn:
            await conn.execute("update jarvis.devices set push_token = null where id = $1::uuid", device_id)
    return ok
