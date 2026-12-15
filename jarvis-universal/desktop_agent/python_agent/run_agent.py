"""JARVIS desktop agent (headless).

Runs the local brain (Ollama), Windows automation, voice and the secure link to the JARVIS server.
The Flutter desktop app talks to it over 127.0.0.1 with a per-user token.

  python run_agent.py                 start the agent (default port 8765)
  python run_agent.py --port 8800
  python run_agent.py --status        print pairing / brain status and exit
  python run_agent.py --unpair        forget the server pairing on this PC

Pairing normally happens automatically when you sign in to the desktop app.
"""

from __future__ import annotations

import argparse
import logging
import platform as pyplatform
import signal
import socket
import sys
from logging.handlers import RotatingFileHandler

from app.config import LOG_DIR, MODELS_DIR, ensure_dirs, load_env, load_settings


def _setup_logging(verbose: bool) -> None:
    ensure_dirs()
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    root = logging.getLogger()
    root.setLevel(logging.DEBUG if verbose else logging.INFO)
    fh = RotatingFileHandler(LOG_DIR / "agent.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    fh.setFormatter(fmt)
    sh = logging.StreamHandler()
    sh.setFormatter(fmt)
    root.addHandler(fh)
    root.addHandler(sh)
    logging.getLogger("httpx").setLevel(logging.WARNING)


def _platform() -> str:
    s = sys.platform
    return "windows" if s.startswith("win") else "macos" if s == "darwin" else "linux"


def _port_free(port: int) -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) != 0


def main() -> int:
    ap = argparse.ArgumentParser(description="JARVIS desktop agent")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--unpair", action="store_true")
    ap.add_argument("--no-voice", action="store_true", help="disable microphone / speech")
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args()

    load_env()
    _setup_logging(a.verbose)
    log = logging.getLogger("jarvis.agent")

    from agent import paths
    if a.unpair:
        paths.clear_link()
        print("Pairing removed. Remove the device from the app's Devices list too, if it is still shown.")
        return 0

    settings = load_settings()
    from app.container import build_core
    core = build_core(settings)

    if a.status:
        ok, detail = core.engine.provider.health()
        link = paths.load_link()
        print(f"Brain: {'ready' if ok else 'not ready'} - {detail}")
        print(f"Paired: {'yes, ' + link['server_url'] if link else 'no'}")
        print(f"Automation: {'on' if settings.automation.enabled else 'off'}")
        core.shutdown()
        return 0

    if not _port_free(a.port):
        log.error("Port %d is already in use. Is another JARVIS agent running?", a.port)
        return 1

    from agent import confirm
    core.permissions.confirm = confirm.tool_confirm

    voice = None
    if not a.no_voice:
        try:
            from voice.engine import VoiceEngine
            voice = VoiceEngine(settings.voice, MODELS_DIR)
        except Exception as e:  # noqa: BLE001
            log.warning("Voice disabled: %s", e)

    from agent.cloud_link import CloudLink, run_in_thread
    link = CloudLink(core)
    run_in_thread(link)

    cfg = paths.local_api_config(a.port)
    from agent.local_api import create_app
    app = create_app(core, link, voice, cfg["token"], _platform())

    if voice and settings.voice.wake_word_enabled:
        from core.ai_engine import Callbacks

        def on_wake() -> None:
            # Wake word only starts listening; it does not bypass any permission.
            try:
                text, lang = voice.listen_once("auto")
                if text:
                    reply = core.engine.process(text, Callbacks(), lang)
                    if reply.text:
                        voice.speak(reply.text, reply.language)
            except Exception as e:  # noqa: BLE001
                log.warning("Wake-word turn failed: %s", e)
        voice.start_wake_word(on_wake)

    import uvicorn
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=a.port, log_level="warning", access_log=False))

    def shutdown(*_):
        server.should_exit = True
    signal.signal(signal.SIGTERM, shutdown)

    log.info("JARVIS agent on 127.0.0.1:%d (%s, %s)", a.port, pyplatform.node(), settings.ai.model)
    try:
        server.run()
    finally:
        link.stop()
        if voice:
            voice.stop_wake_word()
            voice.stop_speaking()
        paths.clear_local_api_config()
        core.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
