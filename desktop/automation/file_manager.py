"""Search, read and (with confirmation) delete files inside allowed folders only."""

from __future__ import annotations

import fnmatch
import os
import time
from pathlib import Path

from core.tool_registry import ToolError

TEXT_EXTENSIONS = {
    ".txt", ".md", ".csv", ".json", ".log", ".py", ".js", ".ts", ".html", ".css", ".xml", ".yaml", ".yml",
    ".ini", ".cfg", ".toml", ".bat", ".ps1", ".java", ".c", ".cpp", ".h", ".cs", ".go", ".rs", ".sql", ".srt",
}
MAX_READ_BYTES = 200_000
SKIP_DIRS = {"node_modules", ".git", "__pycache__", "AppData", ".venv", "venv", "$Recycle.Bin"}


class FileManager:
    def __init__(self, automation_settings) -> None:
        self.settings = automation_settings

    def roots(self) -> list[Path]:
        return [Path(os.path.expandvars(r)).expanduser().resolve() for r in self.settings.allowed_folders if r]

    def check_path(self, path: str) -> Path:
        p = Path(os.path.expandvars(path.strip().strip('"'))).expanduser().resolve()
        if not any(p == r or r in p.parents for r in self.roots()):
            raise ToolError(
                "That path is outside the folders JARVIS may access. Allowed folders can be changed in Settings → Automation."
            )
        return p

    def search(self, pattern: str, folder: str = "", max_results: int = 20) -> list[dict]:
        pattern = pattern.strip()
        if not pattern:
            raise ToolError("Give a file name or pattern to search for.")
        if not any(c in pattern for c in "*?["):
            pattern = f"*{pattern}*"
        roots = [self.check_path(folder)] if folder else self.roots()
        found: list[dict] = []
        deadline = time.time() + 8
        for root in roots:
            if not root.is_dir():
                continue
            for dirpath, dirnames, filenames in os.walk(root):
                dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
                for fn in filenames:
                    if fnmatch.fnmatch(fn.lower(), pattern.lower()):
                        fp = Path(dirpath) / fn
                        try:
                            st = fp.stat()
                        except OSError:
                            continue
                        found.append({"path": str(fp), "size_kb": round(st.st_size / 1024, 1),
                                      "modified": time.strftime("%Y-%m-%d %H:%M", time.localtime(st.st_mtime))})
                        if len(found) >= max_results:
                            return found
                if time.time() > deadline:
                    return found
        return found

    def describe_search(self, pattern: str, folder: str = "") -> str:
        rows = self.search(pattern, folder)
        if not rows:
            return f"No files matching '{pattern}' in the allowed folders."
        return "Found:\n" + "\n".join(f"- {r['path']} ({r['size_kb']} KB, {r['modified']})" for r in rows)

    def read_text(self, path: str) -> str:
        p = self.check_path(path)
        if not p.is_file():
            raise ToolError(f"File not found: {p}")
        if p.suffix.lower() not in TEXT_EXTENSIONS:
            raise ToolError(f"I can only read text files ({p.suffix or 'no extension'} is not supported).")
        data = p.read_bytes()[:MAX_READ_BYTES]
        text = data.decode("utf-8", errors="replace")
        note = "" if p.stat().st_size <= MAX_READ_BYTES else f"\n[truncated: showing first {MAX_READ_BYTES // 1000} KB]"
        return f"Contents of {p}:\n{text}{note}"

    def delete(self, path: str) -> str:
        """Moves a file to the Recycle Bin (recoverable). Caller must have confirmed."""
        p = self.check_path(path)
        if not p.exists():
            raise ToolError(f"Not found: {p}")
        if p.is_dir():
            raise ToolError("Deleting whole folders is not allowed.")
        try:
            from send2trash import send2trash
        except ImportError:
            raise ToolError("Deleting needs the 'send2trash' package so files go to the Recycle Bin.") from None
        if os.environ.get("JARVIS_DRY_RUN") == "1":
            return f"[dry run] would move {p} to the Recycle Bin"
        send2trash(str(p))
        return f"Moved {p.name} to the Recycle Bin."
