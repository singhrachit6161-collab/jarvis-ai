"""Supported system settings: volume, brightness, lock, sleep, shutdown/restart (confirmed)."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys

from core.tool_registry import ToolError

IS_WINDOWS = sys.platform.startswith("win")
DRY_RUN = os.environ.get("JARVIS_DRY_RUN") == "1"
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _run(cmd: list[str]) -> None:
    subprocess.run(cmd, check=True, timeout=15, creationflags=_NO_WINDOW,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class SystemControl:
    def volume(self, action: str, steps: int = 5) -> str:
        if action not in ("up", "down", "mute"):
            raise ToolError("Volume action must be up, down or mute.")
        if DRY_RUN:
            return f"[dry run] volume {action}"
        if IS_WINDOWS:
            try:
                import pyautogui
            except Exception as exc:
                raise ToolError(f"Volume control unavailable: {exc}") from None
            key = {"up": "volumeup", "down": "volumedown", "mute": "volumemute"}[action]
            pyautogui.press(key, presses=1 if action == "mute" else max(1, min(steps, 25)))
        elif shutil.which("amixer"):
            arg = {"up": f"{steps * 2}%+", "down": f"{steps * 2}%-", "mute": "toggle"}[action]
            _run(["amixer", "-q", "set", "Master", arg])
        else:
            raise ToolError("Volume control isn't supported on this system.")
        return f"Volume {action}."

    def brightness(self, level: int) -> str:
        if not 0 <= level <= 100:
            raise ToolError("Brightness must be 0–100.")
        if DRY_RUN:
            return f"[dry run] brightness {level}%"
        try:
            import screen_brightness_control as sbc
        except ImportError:
            raise ToolError("Brightness control needs the 'screen-brightness-control' package.") from None
        try:
            sbc.set_brightness(level)
        except Exception as exc:
            raise ToolError(f"This display doesn't support software brightness control ({exc}).") from None
        return f"Brightness set to {level}%."

    def power(self, action: str) -> str:
        """lock / sleep / shutdown / restart / cancel. Shutdown and restart wait 60 s so they can be cancelled."""
        if DRY_RUN:
            return f"[dry run] power {action}"
        if IS_WINDOWS:
            cmds = {
                "lock": ["rundll32.exe", "user32.dll,LockWorkStation"],
                "sleep": ["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"],
                "shutdown": ["shutdown", "/s", "/t", "60", "/c", "JARVIS: shutting down in 60 seconds"],
                "restart": ["shutdown", "/r", "/t", "60", "/c", "JARVIS: restarting in 60 seconds"],
                "cancel": ["shutdown", "/a"],
            }
        else:
            cmds = {
                "lock": ["loginctl", "lock-session"], "sleep": ["systemctl", "suspend"],
                "shutdown": ["shutdown", "-h", "+1"], "restart": ["shutdown", "-r", "+1"], "cancel": ["shutdown", "-c"],
            }
        if action not in cmds:
            raise ToolError("Power action must be lock, sleep, shutdown, restart or cancel.")
        try:
            _run(cmds[action])
        except (subprocess.CalledProcessError, FileNotFoundError, subprocess.TimeoutExpired) as exc:
            raise ToolError(f"Couldn't {action}: {exc}") from None
        if action in ("shutdown", "restart"):
            return f"{action.title()} scheduled in 60 seconds. Say 'cancel shutdown' to stop it."
        return f"{action.title()} done."
