"""Connects the desktop agent to the JARVIS backend as an "agent" device.

- Registers once using the user's session (handed over by the desktop app, or by `--pair`).
- Keeps a WebSocket open, reports PC status, and executes commands other devices send —
  but only actions in REMOTE_ACTIONS, through the same PermissionManager as local use
  (validation, settings, emergency stop, local confirmation dialog, action log).
- Shares memory: memories saved here go to the account; account memories feed local answers.
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
from typing import Any

import httpx

from agent import paths
from core.tool_registry import Risk, ToolError

log = logging.getLogger("jarvis.cloud")

# Actions other devices may trigger here. Deleting files and power actions are local-only.
REMOTE_ACTIONS = [
    "open_app", "open_website", "youtube_search", "google_search_in_browser", "open_folder", "take_screenshot", "look_at_screen",
    "system_status", "search_files", "set_volume", "set_brightness", "play_youtube", "type_text", "press_shortcut",
]


def pc_status(monitor) -> dict[str, Any]:
    snap = monitor.snapshot()
    out: dict[str, Any] = {"cpu": round(snap.get("cpu_percent", 0)), "ram": round(snap.get("ram_percent", 0))}
    bat = snap.get("battery")
    if isinstance(bat, dict) and bat.get("percent") is not None:
        out["battery"] = bat["percent"]
        out["charging"] = bool(bat.get("plugged"))
    return out


class CloudLink:
    def __init__(self, core) -> None:
        self.core = core
        self.link = paths.load_link()
        self.connected = False
        self.last_error = ""
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stop = asyncio.Event()
        self._wake = asyncio.Event()
        self._mem_cache: dict[str, tuple[float, list[str]]] = {}
        core.memory.on_remember = self._push_memory
        core.memory.shared_context = self._shared_memories

    # ---------------- properties ----------------
    @property
    def paired(self) -> bool:
        return bool(self.link)

    @property
    def user_id(self) -> str | None:
        return self.link.get("user_id") if self.link else None

    def capabilities(self) -> list[str]:
        reg = self.core.registry
        return [a for a in REMOTE_ACTIONS if reg.get(a) is not None]

    def _h(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.link['device_token']}"} if self.link else {}

    def _url(self, path: str) -> str:
        return f"{self.link['server_url'].rstrip('/')}{path}"

    # ---------------- pairing ----------------
    def pair(self, server_url: str, access_token: str, device_name: str, platform: str) -> dict[str, Any]:
        server_url = server_url.rstrip("/")
        h = {"Authorization": f"Bearer {access_token}"}
        with httpx.Client(timeout=20) as c:
            me = c.get(f"{server_url}/v1/auth/me", headers=h)
            me.raise_for_status()
            r = c.post(f"{server_url}/v1/devices", headers=h, json={
                "name": f"{device_name} (agent)"[:80], "platform": platform, "kind": "agent", "capabilities": self.capabilities()})
            r.raise_for_status()
        data = r.json()
        old = self.link
        paths.save_link(server_url, me.json()["id"], data["device"]["id"], data["device_token"])
        self.link = paths.load_link()
        if old and old.get("device_id") != data["device"]["id"]:
            try:  # retire the previous registration of this PC
                httpx.delete(f"{old['server_url']}/v1/devices/{old['device_id']}", headers={"Authorization": f"Bearer {old['device_token']}"}, timeout=10)
            except httpx.HTTPError:
                pass
        if self._loop:
            self._loop.call_soon_threadsafe(self._wake.set)
        return {"device_id": data["device"]["id"], "user_id": me.json()["id"]}

    def unpair(self) -> None:
        paths.clear_link()
        self.link = None
        if self._loop:
            self._loop.call_soon_threadsafe(self._wake.set)

    # ---------------- shared memory (called from worker threads) ----------------
    def _push_memory(self, content: str, kind: str) -> None:
        if not self.link:
            return
        httpx.post(self._url("/v1/memories"), headers=self._h(), json={"content": content, "kind": kind}, timeout=8)

    def _shared_memories(self, query: str) -> list[str]:
        if not self.link or not self.connected:
            return []
        hit = self._mem_cache.get(query)
        if hit and time.time() - hit[0] < 60:
            return hit[1]
        r = httpx.get(self._url("/v1/memories"), headers=self._h(), params={"q": query, "limit": 5}, timeout=4)
        out = [m["content"] for m in r.json()] if r.status_code == 200 else []
        self._mem_cache[query] = (time.time(), out)
        return out

    # ---------------- conversation sync (worker threads) ----------------
    def sync_exchange(self, conversation_id: str | None, user_text: str, reply: str, language: str) -> str | None:
        if not self.link:
            return conversation_id
        try:
            with httpx.Client(timeout=10, headers=self._h()) as c:
                if not conversation_id:
                    r = c.post(self._url("/v1/conversations"), json={"title": (user_text.splitlines() or ["Chat"])[0][:60] or "Chat"})
                    r.raise_for_status()
                    conversation_id = r.json()["id"]
                for role, content in (("user", user_text), ("assistant", reply)):
                    c.post(self._url(f"/v1/conversations/{conversation_id}/messages"),
                           json={"role": role, "content": content[:20000], "language": language})
        except httpx.HTTPError as e:
            log.warning("Conversation sync failed: %s", e)
        return conversation_id

    # ---------------- realtime loop ----------------
    async def run(self) -> None:
        import websockets
        self._loop = asyncio.get_running_loop()
        attempt = 0
        while not self._stop.is_set():
            if not self.link:
                self._wake.clear()
                await self._wake.wait()
                self._wake.clear()
                continue
            ws_url = self.link["server_url"].replace("https://", "wss://").replace("http://", "ws://") + "/v1/ws"
            try:
                async with websockets.connect(ws_url, open_timeout=10, ping_interval=25, max_size=2**20) as ws:
                    await ws.send(json.dumps({"type": "auth", "token": self.link["device_token"]}))
                    first = json.loads(await asyncio.wait_for(ws.recv(), 10))
                    if first.get("type") != "ready":
                        raise PermissionError(first.get("error") or "Authentication failed")
                    self.connected, self.last_error, attempt = True, "", 0
                    log.info("Connected to %s as device %s", self.link["server_url"], self.link["device_id"])
                    await self._update_capabilities()
                    status_task = asyncio.create_task(self._status_loop(ws))
                    asyncio.create_task(self._catch_up())
                    try:
                        async for raw in ws:
                            await self._on_event(json.loads(raw))
                            if self._wake.is_set():   # re-paired or unpaired: reconnect
                                self._wake.clear()
                                break
                    finally:
                        status_task.cancel()
            except PermissionError as e:
                self.last_error = f"Rejected by server: {e}. Pair this PC again."
                log.warning(self.last_error)
                if "revoked" in str(e).lower():
                    # Removed from the account (possibly while we were offline): forget the device token.
                    paths.clear_link()
                    self.link = None
                self.connected = False
                self._wake.clear()
                await self._wake.wait()       # wait for a new pairing
                continue
            except Exception as e:  # noqa: BLE001 - network: retry with backoff
                self.last_error = f"{type(e).__name__}: {e}"
            self.connected = False
            attempt += 1
            delay = min(30, 2 ** min(attempt, 5))
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=delay)
                self._wake.clear()
            except asyncio.TimeoutError:
                pass

    async def _update_capabilities(self) -> None:
        async with httpx.AsyncClient(timeout=10, headers=self._h()) as c:
            await c.patch(self._url(f"/v1/devices/{self.link['device_id']}"), json={"capabilities": self.capabilities()})

    async def _status_loop(self, ws) -> None:
        while True:
            try:
                status = await asyncio.to_thread(pc_status, self.core.monitor)
                await ws.send(json.dumps({"type": "status", "status": status}))
            except Exception:  # noqa: BLE001
                pass
            await asyncio.sleep(30)

    async def _catch_up(self) -> None:
        """Commands sent while we were reconnecting."""
        try:
            async with httpx.AsyncClient(timeout=10, headers=self._h()) as c:
                r = await c.get(self._url("/v1/tasks"), params={"mine": "true", "status": "sent"})
            for t in r.json() if r.status_code == 200 else []:
                await self._on_event({"type": "task.new", "task": t})
        except httpx.HTTPError:
            pass

    _seen: set[str] = set()

    async def _on_event(self, ev: dict[str, Any]) -> None:
        kind = ev.get("type")
        log.debug("event %s", kind)
        if kind == "stop":
            self.core.permissions.emergency_stop()
            self.core.engine.cancel()
            log.warning("Emergency stop received from another device")
        elif kind == "revoked":
            log.warning("This PC was removed from the account; unpairing.")
            self.unpair()
        elif kind == "task.new":
            task = ev.get("task") or {}
            if task.get("target_device") == self.link.get("device_id") and task.get("id") not in self._seen:
                self._seen.add(task["id"])
                asyncio.create_task(self._execute(task))

    async def _report(self, task_id: str, status: str, result: str | None = None) -> None:
        async with httpx.AsyncClient(timeout=15, headers=self._h()) as c:
            await c.patch(self._url(f"/v1/tasks/{task_id}"), json={"status": status, "result": (result or "")[:8000] or None})

    async def _execute(self, task: dict[str, Any]) -> None:
        tid = task["id"]
        if task.get("kind") == "notify":
            await self._report(tid, "done", "Shown")   # the desktop app shows it
            return
        payload = task.get("payload") or {}
        action, args = payload.get("action"), payload.get("args") or {}
        if action not in REMOTE_ACTIONS:
            await self._report(tid, "rejected", f"'{action}' cannot be triggered remotely on this PC.")
            return
        tool = self.core.registry.get(action)
        if tool is None:
            await self._report(tid, "rejected", f"'{action}' is not available on this PC.")
            return
        if tool.risk in (Risk.CONFIRM, Risk.DANGEROUS):
            await self._report(tid, "awaiting_confirmation")
        else:
            await self._report(tid, "running")
        try:
            # PermissionManager validates args, applies settings + emergency stop, asks locally, and logs.
            result = await asyncio.to_thread(self.core.permissions.run, self.core.registry, action, args, "remote")
            await self._report(tid, "done", result)
        except ToolError as e:
            status = "rejected" if "approve" in str(e) or "turned off" in str(e) or "Emergency" in str(e) else "failed"
            await self._report(tid, status, str(e))
        except Exception as e:  # noqa: BLE001
            await self._report(tid, "failed", f"{type(e).__name__}: {e}")

    def stop(self) -> None:
        if self._loop:
            self._loop.call_soon_threadsafe(self._stop.set)
            self._loop.call_soon_threadsafe(self._wake.set)


def run_in_thread(link: CloudLink) -> threading.Thread:
    t = threading.Thread(target=lambda: asyncio.run(link.run()), name="cloud-link", daemon=True)
    t.start()
    return t
