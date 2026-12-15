"""Keyboard, mouse and screenshots (PyAutoGUI). Every action here needs confirmation.

PyAutoGUI's fail-safe is on: slam the mouse into a screen corner to abort.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

from core.tool_registry import ToolError

DRY_RUN = os.environ.get("JARVIS_DRY_RUN") == "1"

# Only these key combinations can be pressed.
ALLOWED_HOTKEYS: dict[str, list[str]] = {
    "copy": ["ctrl", "c"], "paste": ["ctrl", "v"], "cut": ["ctrl", "x"], "undo": ["ctrl", "z"],
    "redo": ["ctrl", "y"], "select all": ["ctrl", "a"], "save": ["ctrl", "s"], "find": ["ctrl", "f"],
    "new tab": ["ctrl", "t"], "close tab": ["ctrl", "w"], "reopen tab": ["ctrl", "shift", "t"],
    "next tab": ["ctrl", "tab"], "refresh": ["f5"], "switch window": ["alt", "tab"],
    "show desktop": ["win", "d"], "minimize": ["win", "down"], "maximize": ["win", "up"],
    "enter": ["enter"], "escape": ["esc"], "tab": ["tab"], "backspace": ["backspace"],
    "play pause": ["playpause"], "next track": ["nexttrack"], "previous track": ["prevtrack"],
    "volume up": ["volumeup"], "volume down": ["volumedown"], "mute": ["volumemute"],
    "zoom in": ["ctrl", "+"], "zoom out": ["ctrl", "-"], "fullscreen": ["f11"],
    "page down": ["pagedown"], "page up": ["pageup"], "screenshot tool": ["win", "shift", "s"],
}


def _gui():
    try:
        import pyautogui
    except Exception as exc:  # ImportError or no display
        raise ToolError(f"Keyboard/mouse control is unavailable here: {exc}") from None
    pyautogui.FAILSAFE = True
    pyautogui.PAUSE = 0.05
    return pyautogui


class KeyboardMouse:
    def __init__(self, screenshot_dir: Path) -> None:
        self.screenshot_dir = screenshot_dir

    def type_text(self, text: str) -> str:
        if len(text) > 2000:
            raise ToolError("Text is too long to type (max 2000 characters).")
        if DRY_RUN:
            return f"[dry run] would type {len(text)} characters"
        gui = _gui()
        time.sleep(0.4)  # let the user's target window keep focus
        if text.isascii():
            gui.write(text, interval=0.01)
        else:  # Hindi/emoji: paste through the clipboard
            try:
                import pyperclip
            except ImportError:
                raise ToolError("Typing non-English text needs the 'pyperclip' package.") from None
            old = pyperclip.paste()
            pyperclip.copy(text)
            gui.hotkey("ctrl", "v")
            time.sleep(0.2)
            pyperclip.copy(old)
        return f"Typed {len(text)} characters."

    def press_hotkey(self, action: str) -> str:
        keys = ALLOWED_HOTKEYS.get(action.strip().lower())
        if not keys:
            raise ToolError(f"Unknown shortcut. Allowed: {', '.join(sorted(ALLOWED_HOTKEYS))}")
        if DRY_RUN:
            return f"[dry run] would press {'+'.join(keys)}"
        gui = _gui()
        gui.hotkey(*keys) if len(keys) > 1 else gui.press(keys[0])
        return f"Pressed {'+'.join(keys)}."

    def click(self, x: int, y: int, button: str = "left", double: bool = False) -> str:
        if DRY_RUN:
            return f"[dry run] would {'double-' if double else ''}click {button} at ({x}, {y})"
        gui = _gui()
        w, h = gui.size()
        if not (0 <= x < w and 0 <= y < h):
            raise ToolError(f"Point ({x}, {y}) is outside the screen ({w}x{h}).")
        gui.click(x, y, clicks=2 if double else 1, button=button)
        return f"Clicked {button} at ({x}, {y})."

    def scroll(self, amount: int) -> str:
        if DRY_RUN:
            return f"[dry run] would scroll {amount}"
        _gui().scroll(amount)
        return f"Scrolled {'up' if amount > 0 else 'down'}."

    def screenshot(self) -> str:
        self.screenshot_dir.mkdir(parents=True, exist_ok=True)
        path = self.screenshot_dir / time.strftime("screenshot_%Y%m%d_%H%M%S.png")
        if DRY_RUN:
            return f"[dry run] would save screenshot to {path}"
        try:  # Qt can capture the screen without pyautogui
            from PySide6.QtGui import QGuiApplication

            screen = QGuiApplication.primaryScreen()
            if screen is not None and screen.grabWindow(0).save(str(path)):
                return f"Screenshot saved to {path}"
        except Exception:
            pass
        _gui().screenshot(str(path))
        return f"Screenshot saved to {path}"
