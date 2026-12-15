"""Open allow-listed applications, websites and folders.

Only names in the allowlist (plus apps the user adds in Settings) can be
launched. The AI supplies a *name*; we map it to a fixed target. Nothing the
AI writes is ever passed to a shell.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import webbrowser
from pathlib import Path
from urllib.parse import quote_plus, urlparse

from core.tool_registry import ToolError

IS_WINDOWS = sys.platform.startswith("win")
DRY_RUN = os.environ.get("JARVIS_DRY_RUN") == "1"   # tests: report instead of launching

# name -> Windows target (resolved by ShellExecute / App Paths) or URI
WINDOWS_APPS: dict[str, str] = {
    "chrome": "chrome.exe",
    "edge": "msedge.exe",
    "firefox": "firefox.exe",
    "notepad": "notepad.exe",
    "calculator": "calc.exe",
    "paint": "mspaint.exe",
    "explorer": "explorer.exe",
    "cmd": "cmd.exe",
    "powershell": "powershell.exe",
    "task manager": "taskmgr.exe",
    "settings": "ms-settings:",
    "control panel": "control.exe",
    "word": "winword.exe",
    "excel": "excel.exe",
    "powerpoint": "powerpnt.exe",
    "outlook": "outlook.exe",
    "vscode": "code",
    "spotify": "spotify:",
    "whatsapp": "whatsapp:",
    "camera": "microsoft.windows.camera:",
    "photos": "ms-photos:",
    "clock": "ms-clock:",
    "store": "ms-windows-store:",
    "snipping tool": "ms-screenclip:",
    "teams": "msteams:",
    "vlc": "vlc.exe",
    "telegram": "tg:",
}

# name -> Linux/macOS command (used when running elsewhere, e.g. during development)
POSIX_APPS: dict[str, str] = {
    "chrome": "google-chrome", "firefox": "firefox", "notepad": "gedit", "calculator": "gnome-calculator",
    "explorer": "xdg-open ~", "vscode": "code", "spotify": "spotify", "vlc": "vlc", "terminal": "x-terminal-emulator",
}

ALIASES: dict[str, str] = {
    "google chrome": "chrome", "browser": "chrome", "क्रोम": "chrome", "microsoft edge": "edge",
    "notepad++": "notepad", "नोटपैड": "notepad", "calc": "calculator", "कैलकुलेटर": "calculator",
    "file explorer": "explorer", "files": "explorer", "my computer": "explorer", "this pc": "explorer",
    "command prompt": "cmd", "terminal": "cmd" if IS_WINDOWS else "terminal", "visual studio code": "vscode",
    "vs code": "vscode", "code": "vscode", "ms word": "word", "microsoft word": "word", "ms excel": "excel",
    "taskmgr": "task manager", "whats app": "whatsapp", "व्हाट्सएप": "whatsapp", "setting": "settings",
}

WEBSITES: dict[str, str] = {
    "youtube": "https://www.youtube.com", "google": "https://www.google.com", "gmail": "https://mail.google.com",
    "github": "https://github.com", "chatgpt": "https://chatgpt.com", "claude": "https://claude.ai",
    "wikipedia": "https://www.wikipedia.org", "amazon": "https://www.amazon.in", "flipkart": "https://www.flipkart.com",
    "instagram": "https://www.instagram.com", "facebook": "https://www.facebook.com", "twitter": "https://x.com",
    "x": "https://x.com", "linkedin": "https://www.linkedin.com", "netflix": "https://www.netflix.com",
    "maps": "https://maps.google.com", "google maps": "https://maps.google.com", "news": "https://news.google.com",
    "whatsapp web": "https://web.whatsapp.com", "yt": "https://www.youtube.com", "यूट्यूब": "https://www.youtube.com",
}

KNOWN_FOLDERS = {
    "documents": "Documents", "downloads": "Downloads", "desktop": "Desktop", "pictures": "Pictures",
    "photos": "Pictures", "music": "Music", "videos": "Videos", "home": "",
}


def _norm(name: str) -> str:
    name = re.sub(r"\s+", " ", name.strip().lower())
    name = re.sub(r"\b(app|application|the|open|kholo|khol do|chalao)\b", "", name).strip()
    return ALIASES.get(name, name)


class AppLauncher:
    def __init__(self, automation_settings) -> None:
        self.settings = automation_settings

    # ---- applications ------------------------------------------------------
    def allowed_apps(self) -> dict[str, str]:
        base = dict(WINDOWS_APPS if IS_WINDOWS else POSIX_APPS)
        base.update({k.lower(): v for k, v in (self.settings.custom_apps or {}).items()})
        return base

    def open_app(self, name: str) -> str:
        key = _norm(name)
        apps = self.allowed_apps()
        if key not in apps:
            site = WEBSITES.get(key)
            if site:
                return self.open_website(site)
            raise ToolError(
                f"'{name}' is not in the approved app list. Allowed: {', '.join(sorted(apps))}. "
                "You can add apps in Settings → Automation."
            )
        target = apps[key]
        if DRY_RUN:
            return f"[dry run] would open {key} ({target})"
        try:
            if IS_WINDOWS:
                os.startfile(target)  # type: ignore[attr-defined]  # ShellExecute: App Paths + URIs, no shell
            else:
                cmd = os.path.expanduser(target).split()
                if not shutil.which(cmd[0]):
                    raise ToolError(f"{key} is not installed on this computer.")
                subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        except FileNotFoundError:
            raise ToolError(f"{key} doesn't seem to be installed on this computer.") from None
        except OSError as exc:
            raise ToolError(f"Couldn't open {key}: {exc.strerror or exc}") from None
        return f"Opened {key}."

    # ---- websites ----------------------------------------------------------
    def open_website(self, url: str) -> str:
        raw = url.strip()
        url = WEBSITES.get(_norm(raw)) or WEBSITES.get(raw.lower()) or raw
        if not re.match(r"^https?://", url, re.I):
            if re.match(r"^[\w-]+(\.[\w-]+)+(/\S*)?$", url):
                url = "https://" + url
            else:
                raise ToolError(f"'{raw}' is not a website address. Try a name like 'youtube' or a URL.")
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ToolError("Only http(s) websites can be opened.")
        if DRY_RUN:
            return f"[dry run] would open {url}"
        webbrowser.open(url, new=2)
        return f"Opened {url}."

    def youtube_search(self, query: str) -> str:
        return self.open_website("https://www.youtube.com/results?search_query=" + quote_plus(query))

    def google_search(self, query: str) -> str:
        return self.open_website("https://www.google.com/search?q=" + quote_plus(query))

    # ---- folders -------------------------------------------------------------
    def resolve_folder(self, name_or_path: str) -> Path:
        key = name_or_path.strip().lower()
        if key in KNOWN_FOLDERS:
            p = Path.home() / KNOWN_FOLDERS[key]
        else:
            p = Path(os.path.expandvars(os.path.expanduser(name_or_path.strip()))).resolve()
            roots = [Path(r).expanduser().resolve() for r in self.settings.allowed_folders] + [Path.home().resolve()]
            if not any(p == r or r in p.parents for r in roots):
                raise ToolError("That folder is outside the folders JARVIS is allowed to open.")
        if not p.is_dir():
            raise ToolError(f"Folder not found: {p}")
        return p

    def open_folder(self, folder: str) -> str:
        p = self.resolve_folder(folder)
        if DRY_RUN:
            return f"[dry run] would open folder {p}"
        if IS_WINDOWS:
            os.startfile(str(p))  # type: ignore[attr-defined]
        else:
            opener = shutil.which("xdg-open") or shutil.which("open")
            if not opener:
                raise ToolError("No file manager available.")
            subprocess.Popen([opener, str(p)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return f"Opened folder {p}."
