"""Permission checks, user confirmation, emergency stop and the action log."""

from __future__ import annotations

import json
import logging
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from core.tool_registry import Risk, Tool, ToolError, ToolRegistry, validate_args

log = logging.getLogger(__name__)

# confirm(tool, args, summary) -> bool   (blocks the calling worker thread, never the UI)
ConfirmCallback = Callable[[Tool, dict[str, Any], str], bool]


class PermissionManager:
    def __init__(self, settings, log_file: Path, confirm: ConfirmCallback | None = None, db=None) -> None:
        self.settings = settings          # AutomationSettings (live object; changes apply immediately)
        self.log_file = log_file
        self.confirm = confirm            # set by the UI; None = deny everything that needs confirmation
        self.db = db                      # optional Database for task history
        self._stop = threading.Event()
        self._lock = threading.Lock()
        log_file.parent.mkdir(parents=True, exist_ok=True)

    # ---- emergency stop ---------------------------------------------------
    def emergency_stop(self) -> None:
        self._stop.set()
        self._write("EMERGENCY_STOP", {}, "triggered", "")

    def reset_stop(self) -> None:
        self._stop.clear()

    @property
    def stopped(self) -> bool:
        return self._stop.is_set()

    def check_stop(self) -> None:
        if self._stop.is_set():
            raise ToolError("Emergency stop is active. Press Resume to allow actions again.")

    # ---- policy -----------------------------------------------------------
    def category_allowed(self, tool: Tool) -> tuple[bool, str]:
        s = self.settings
        if tool.category in ("automation", "keyboard", "browser", "files", "system") and not s.enabled:
            return False, "Computer automation is turned off in Settings."
        if tool.category == "keyboard" and not (s.allow_keyboard_mouse or getattr(s, "auto_mode", False)):
            return False, "Keyboard and mouse control is turned off in Settings → Automation."
        if tool.category == "browser" and not s.allow_browser_automation:
            return False, "Browser automation is turned off in Settings → Automation."
        if tool.category == "files" and not s.allow_file_read:
            return False, "File access is turned off in Settings → Automation."
        return True, ""

    def auto_approves(self, tool: Tool, origin: str) -> bool:
        """Auto mode skips the pop-up for CONFIRM actions only. DANGEROUS actions (delete, power) always ask."""
        s = self.settings
        if tool.risk != Risk.CONFIRM or not getattr(s, "auto_mode", False):
            return False
        return origin == "local" or bool(getattr(s, "auto_mode_remote", False))

    def run(self, registry: ToolRegistry, name: str, raw_args: Any, origin: str = "local") -> str:
        """Validate, check permission, confirm if needed, execute, log. Returns text for the AI.

        origin is "local" (voice/chat on this PC) or "remote" (a command from another device)."""
        tool = registry.get(name)
        if tool is None or not tool.enabled():
            self._write(name, raw_args, "rejected", "unknown tool")
            raise ToolError(f"Unknown or disabled tool: {name}")
        args = validate_args(tool.parameters, raw_args)
        self.check_stop()
        ok, why = self.category_allowed(tool)
        if not ok:
            self._write(name, args, "blocked", why)
            raise ToolError(why)
        summary = tool.summary(args)
        if self.auto_approves(tool, origin):
            self._write(name, args, "auto-approved", f"{summary} (auto mode, {origin})")
        elif tool.risk in (Risk.CONFIRM, Risk.DANGEROUS):
            approved = bool(self.confirm and self.confirm(tool, args, summary))
            if not approved:
                self._write(name, args, "denied", summary)
                raise ToolError("The user did not approve this action.")
        self.check_stop()
        start = time.time()
        try:
            result = tool.handler(**args)
        except ToolError as exc:
            self._write(name, args, "failed", str(exc))
            raise
        except Exception as exc:
            log.exception("Tool %s crashed", name)
            self._write(name, args, "failed", repr(exc))
            raise ToolError(f"{name} failed: {exc}") from None
        text = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False, default=str)
        self._write(name, args, "ok", f"{time.time() - start:.2f}s {text[:300]}")
        return text

    # ---- action log -------------------------------------------------------
    def _write(self, tool: str, args: Any, status: str, detail: str) -> None:
        line = json.dumps(
            {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "tool": tool, "args": args, "status": status, "detail": detail},
            ensure_ascii=False,
            default=str,
        )
        with self._lock:
            with self.log_file.open("a", encoding="utf-8") as f:
                f.write(line + "\n")
        if self.db is not None:
            try:
                self.db.log_task(tool, json.dumps(args, ensure_ascii=False, default=str), status, detail)
            except Exception:
                pass
