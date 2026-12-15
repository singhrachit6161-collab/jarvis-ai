"""Loopback-only HTTP API used by the JARVIS Flutter desktop app.

Security:
  * binds to 127.0.0.1 only;
  * every request needs the random bearer token written to the per-user agent.json (0600), so other
    users of the PC and web pages in a browser cannot call it (no CORS headers are ever sent);
  * the API exposes chat, voice and status. Automation still goes through PermissionManager, which
    validates arguments, honours the automation switch / emergency stop, asks for confirmation and logs.
"""

from __future__ import annotations

import asyncio
import hmac
import json
import logging
import queue
import threading
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.state_manager import AIState
from core.ai_engine import Callbacks

log = logging.getLogger("jarvis.local_api")


class ChatIn(BaseModel):
    text: str = Field(min_length=1, max_length=8000)
    conversation_id: str | None = None


class ListenIn(BaseModel):
    language: str = "auto"


class SpeakIn(BaseModel):
    text: str = Field(min_length=1, max_length=8000)
    language: str | None = None
    wait: bool = True


class PairIn(BaseModel):
    server_url: str = Field(pattern=r"^https?://", max_length=300)
    access_token: str = Field(min_length=10, max_length=8000)
    device_name: str = Field(default="My PC", max_length=60)


class AutomationIn(BaseModel):
    enabled: bool


class AutoModeIn(BaseModel):
    enabled: bool
    remote: bool = False


def create_app(core, link, voice, token: str, platform: str) -> FastAPI:
    app = FastAPI(title="JARVIS desktop agent", docs_url=None, redoc_url=None, openapi_url=None)
    voice_lock = threading.Lock()

    def auth(request: Request) -> None:
        h = request.headers.get("authorization", "")
        if not h.startswith("Bearer ") or not hmac.compare_digest(h[7:].encode(), token.encode()):
            raise HTTPException(401, "Unauthorized")
        # Reject browser cross-origin calls outright (DNS-rebinding / drive-by requests).
        origin = request.headers.get("origin")
        if origin and not origin.startswith(("http://127.0.0.1", "http://localhost")):
            raise HTTPException(403, "Forbidden origin")

    guard = [Depends(auth)]

    @app.get("/health", dependencies=guard)
    def health() -> dict[str, Any]:
        ok, detail = core.engine.provider.health()
        return {
            "ok": True,
            "brain_ready": ok,
            "brain_detail": detail,
            "model": core.settings.ai.model,
            "automation": bool(core.settings.automation.enabled),
            "auto_mode": bool(core.settings.automation.auto_mode),
            "auto_mode_remote": bool(core.settings.automation.auto_mode_remote),
            "stopped": core.permissions.stopped,
            "paired": link.paired,
            "paired_user": link.user_id,
            "cloud_connected": link.connected,
            "cloud_error": link.last_error,
            "platform": platform,
        }

    @app.get("/status", dependencies=guard)
    def status() -> dict[str, Any]:
        from agent.cloud_link import pc_status
        return pc_status(core.monitor) | {"speaking": voice.speaking if voice else False}

    @app.get("/voice/status", dependencies=guard)
    def voice_status() -> dict[str, Any]:
        if voice is None:
            return {"available": False}
        return {"available": True, **voice.status()}

    # ---------------- pairing ----------------
    @app.post("/pair", dependencies=guard)
    def pair(body: PairIn) -> dict[str, Any]:
        import httpx
        try:
            return link.pair(body.server_url, body.access_token, body.device_name, platform)
        except httpx.HTTPStatusError as e:
            raise HTTPException(400, f"Server refused pairing ({e.response.status_code}).") from e
        except httpx.HTTPError as e:
            raise HTTPException(502, f"Cannot reach JARVIS server: {e}") from e

    @app.post("/unpair", dependencies=guard)
    def unpair() -> dict[str, Any]:
        link.unpair()
        return {"ok": True}

    # ---------------- automation switch / emergency stop ----------------
    @app.post("/stop", dependencies=guard)
    def stop() -> dict[str, Any]:
        core.permissions.emergency_stop()
        core.engine.cancel()
        if voice:
            voice.stop_speaking()
            voice.cancel_listen()
        return {"stopped": True}

    @app.post("/resume", dependencies=guard)
    def resume() -> dict[str, Any]:
        core.permissions.reset_stop()
        return {"stopped": False}

    @app.post("/automation", dependencies=guard)
    def automation(body: AutomationIn) -> dict[str, Any]:
        from app.config import save_settings
        core.settings.automation.enabled = body.enabled
        save_settings(core.settings)
        return {"automation": body.enabled}

    @app.post("/auto-mode", dependencies=guard)
    def auto_mode(body: AutoModeIn) -> dict[str, Any]:
        from app.config import save_settings
        a = core.settings.automation
        a.auto_mode = body.enabled
        a.auto_mode_remote = body.enabled and body.remote
        save_settings(core.settings)
        core.permissions._write("auto_mode", {"enabled": a.auto_mode, "remote": a.auto_mode_remote}, "changed", "")
        return {"auto_mode": a.auto_mode, "auto_mode_remote": a.auto_mode_remote}

    # ---------------- chat (local brain) ----------------
    @app.post("/chat", dependencies=guard)
    async def chat(body: ChatIn) -> StreamingResponse:
        q: queue.Queue[dict | None] = queue.Queue()

        def emit(ev: dict) -> None:
            q.put(ev)

        cb = Callbacks(
            on_state=lambda s, d="": emit({"type": "state", "state": s.value if isinstance(s, AIState) else str(s), "detail": d}),
            on_token=lambda t: emit({"type": "token", "text": t}),
            on_tool=lambda name, result, ok: emit({"type": "tool", "name": name, "status": "done" if ok else "failed",
                                                   "result": result[:500]}),
        )

        def work() -> None:
            try:
                reply = core.engine.process(body.text, cb)
                conv = link.sync_exchange(body.conversation_id, body.text, reply.text, reply.language) if not reply.error else body.conversation_id
                if reply.error:
                    emit({"type": "error", "error": reply.text, "conversation_id": conv})
                else:
                    emit({"type": "done", "text": reply.text, "language": reply.language,
                          "conversation_id": conv, "provider": f"local · {core.settings.ai.model}"})
            except Exception as e:  # noqa: BLE001
                log.exception("chat failed")
                emit({"type": "error", "error": str(e)})
            finally:
                q.put(None)

        threading.Thread(target=work, name="local-chat", daemon=True).start()

        async def gen():
            yield f"data: {json.dumps({'type': 'meta', 'conversation_id': body.conversation_id, 'provider': 'local · ' + core.settings.ai.model})}\n\n"
            while True:
                ev = await asyncio.to_thread(q.get)
                if ev is None:
                    break
                yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"

        return StreamingResponse(gen(), media_type="text/event-stream")

    # ---------------- voice ----------------
    def _need_voice():
        if voice is None:
            raise HTTPException(503, "Voice is not available on this PC (audio libraries missing).")
        return voice

    @app.post("/voice/listen", dependencies=guard)
    async def listen(body: ListenIn) -> dict[str, Any]:
        from voice.engine import VoiceError
        v = _need_voice()
        if not voice_lock.acquire(blocking=False):
            raise HTTPException(409, "Already listening.")
        try:
            text, lang = await asyncio.to_thread(v.listen_once, body.language)
        except VoiceError as e:
            raise HTTPException(503, str(e)) from e
        finally:
            voice_lock.release()
        return {"text": text, "language": lang}

    @app.post("/voice/speak", dependencies=guard)
    async def speak(body: SpeakIn) -> dict[str, Any]:
        from voice.engine import VoiceError
        v = _need_voice()
        v.stop_speaking()                      # a new reply interrupts the previous one
        if body.wait:
            try:
                finished = await asyncio.to_thread(v.speak, body.text, body.language)
            except VoiceError as e:
                raise HTTPException(503, str(e)) from e
            return {"finished": finished}

        def bg() -> None:
            try:
                v.speak(body.text, body.language)
            except VoiceError as e:
                log.warning("speak failed: %s", e)
        threading.Thread(target=bg, daemon=True).start()
        return {"started": True}

    @app.post("/voice/stop", dependencies=guard)
    def voice_stop() -> dict[str, Any]:
        if voice:
            voice.stop_speaking()
            voice.cancel_listen()
        return {"ok": True}

    return app
