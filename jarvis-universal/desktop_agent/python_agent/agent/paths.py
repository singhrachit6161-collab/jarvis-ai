"""Per-user locations and secret storage for the desktop agent."""

from __future__ import annotations

import json
import os
import secrets
import sys
from pathlib import Path
from typing import Any

SERVICE = "jarvis-desktop-agent"


def config_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")) / "JARVIS"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "jarvis"
    base.mkdir(parents=True, exist_ok=True)
    return base


def _write_private(path: Path, data: dict[str, Any]) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    if sys.platform != "win32":
        os.chmod(tmp, 0o600)        # on Windows, %APPDATA% is already private to the user
    tmp.replace(path)


def local_api_config(port: int) -> dict[str, Any]:
    """Create a fresh random token for the localhost API on every start and publish it for the
    Flutter app. Only the same OS user can read the file."""
    cfg = {"port": port, "token": secrets.token_urlsafe(32), "pid": os.getpid()}
    _write_private(config_dir() / "agent.json", cfg)
    return cfg


def clear_local_api_config() -> None:
    try:
        (config_dir() / "agent.json").unlink()
    except FileNotFoundError:
        pass


# ---- cloud link (server url, device id, device token) ----
def _keyring():
    try:
        import keyring  # Windows Credential Manager / macOS Keychain / Secret Service
        keyring.get_keyring()
        return keyring
    except Exception:  # noqa: BLE001
        return None


def load_link() -> dict[str, Any] | None:
    f = config_dir() / "cloud.json"
    if not f.exists():
        return None
    data = json.loads(f.read_text(encoding="utf-8"))
    token = data.pop("device_token", None)
    kr = _keyring()
    if kr and not token:
        try:
            token = kr.get_password(SERVICE, data.get("device_id", ""))
        except Exception:  # noqa: BLE001
            token = None
    if not token:
        return None
    data["device_token"] = token
    return data


def save_link(server_url: str, user_id: str, device_id: str, device_token: str) -> None:
    data: dict[str, Any] = {"server_url": server_url, "user_id": user_id, "device_id": device_id}
    kr = _keyring()
    stored = False
    if kr:
        try:
            kr.set_password(SERVICE, device_id, device_token)
            stored = True
        except Exception:  # noqa: BLE001
            stored = False
    if not stored:
        data["device_token"] = device_token   # fallback: private file (0600 / user profile)
    _write_private(config_dir() / "cloud.json", data)


def clear_link() -> None:
    link = load_link()
    kr = _keyring()
    if link and kr:
        try:
            kr.delete_password(SERVICE, link["device_id"])
        except Exception:  # noqa: BLE001
            pass
    try:
        (config_dir() / "cloud.json").unlink()
    except FileNotFoundError:
        pass
