"""Native confirmation dialog for sensitive actions, shown on the PC that will run them.

Runs in its own thread so it never blocks the agent's event loop. If no display is available
(e.g. a headless server) or the user does not answer in time, the answer is "no".
"""

from __future__ import annotations

import logging
import os
import sys
import threading

log = logging.getLogger("jarvis.confirm")
_lock = threading.Lock()
TIMEOUT_S = 60


def _has_display() -> bool:
    return sys.platform == "win32" or sys.platform == "darwin" or bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def ask(title: str, question: str, timeout: int = TIMEOUT_S) -> bool:
    if os.environ.get("JARVIS_AUTO_CONFIRM") == "deny" or not _has_display():
        return False
    result = {"ok": False}

    def run() -> None:
        try:
            import tkinter as tk
            from tkinter import messagebox
            root = tk.Tk()
            root.withdraw()
            root.attributes("-topmost", True)
            root.after(timeout * 1000, root.destroy)   # auto-deny after the timeout
            result["ok"] = bool(messagebox.askyesno(title, question, parent=root, icon="warning", default="no"))
            try:
                root.destroy()
            except Exception:  # noqa: BLE001
                pass
        except Exception as e:  # noqa: BLE001 - no Tk / no display: deny
            log.warning("Confirmation dialog unavailable: %s", e)

    with _lock:                       # one dialog at a time
        t = threading.Thread(target=run, daemon=True)
        t.start()
        t.join(timeout + 5)
    return result["ok"]


def tool_confirm(tool, args, summary: str) -> bool:
    """PermissionManager confirm callback."""
    danger = getattr(tool, "risk", None)
    level = "This action cannot easily be undone.\n\n" if str(getattr(danger, "value", danger)) == "dangerous" else ""
    return ask("JARVIS – allow this action?", f"{level}{summary}\n\nAllow JARVIS to do this?")
