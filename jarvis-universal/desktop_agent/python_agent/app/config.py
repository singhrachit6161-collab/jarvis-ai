"""Application configuration.

Settings live in ``data/settings.json`` (editable from the Settings panel or by
hand). Secrets (optional cloud keys) are read only from environment variables
or a local ``.env`` file and are never written to settings.json.
"""

from __future__ import annotations

import json
import logging
import os
import sys
import threading
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)


def _base_dir() -> Path:
    """Folder that holds data/ and logs/ (next to the .exe when frozen)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


BASE_DIR = _base_dir()
DATA_DIR = Path(os.environ.get("JARVIS_DATA_DIR", BASE_DIR / "data"))
LOG_DIR = Path(os.environ.get("JARVIS_LOG_DIR", BASE_DIR / "logs"))
MODELS_DIR = DATA_DIR / "models"
SETTINGS_FILE = DATA_DIR / "settings.json"

IS_WINDOWS = sys.platform.startswith("win")


def ensure_dirs() -> None:
    for d in (DATA_DIR, LOG_DIR, MODELS_DIR, MODELS_DIR / "piper"):
        d.mkdir(parents=True, exist_ok=True)


@dataclass
class AISettings:
    provider: str = "ollama"
    ollama_host: str = "http://localhost:11434"
    model: str = "qwen3:4b"
    temperature: float = 0.6
    max_tokens: int = 1024
    context_messages: int = 16          # recent messages sent with each request
    request_timeout: float = 120.0      # seconds
    think: bool = False                 # Qwen3 "thinking" mode (slower)
    vision_model: str = ""              # for "what's on my screen"; empty = chat model (qwen3.5 has vision)
    max_tool_steps: int = 5


@dataclass
class VoiceSettings:
    enabled: bool = True                # speak replies
    input_device: int | None = None     # sounddevice index; None = system default
    output_device: int | None = None
    whisper_model: str = "small"        # tiny / base / small / medium
    whisper_device: str = "auto"        # auto / cpu / cuda
    piper_voice_en: str = "en_GB-alan-medium"
    piper_voice_hi: str = "hi_IN-pratham-medium"
    speed: float = 1.0                  # 0.5 – 2.0 (higher = faster)
    volume: float = 0.9                 # 0.0 – 1.0
    wake_word_enabled: bool = False
    wake_phrase: str = "hey jarvis"
    wake_threshold: float = 0.5
    continuous_listening: bool = False
    vad_threshold: float = 0.012        # RMS energy that counts as speech
    silence_seconds: float = 0.9        # end of utterance after this much silence
    max_utterance_seconds: float = 20.0


@dataclass
class LanguageSettings:
    reply_language: str = "auto"        # auto / en / hi
    recognition: str = "auto"           # auto / en / hi


@dataclass
class AutomationSettings:
    enabled: bool = True
    allow_keyboard_mouse: bool = False  # off by default: typing/clicking needs opt-in
    # Auto mode: typing, clicks, shortcuts, screen reading and YouTube playback run without a
    # confirmation pop-up. Deleting files and power actions always ask. Off by default.
    auto_mode: bool = False
    auto_mode_remote: bool = False      # also for commands sent from the user's other devices
    allow_browser_automation: bool = True
    allow_file_read: bool = True
    allowed_folders: list[str] = field(default_factory=lambda: [
        str(Path.home() / "Documents"), str(Path.home() / "Desktop"), str(Path.home() / "Downloads"),
    ])
    # Extra apps: {"name": "command or full path"} merged with the built-in allowlist.
    custom_apps: dict[str, str] = field(default_factory=dict)


@dataclass
class MemorySettings:
    enabled: bool = True
    semantic: bool = True               # use ChromaDB when installed
    recall_results: int = 4
    summarize_after_messages: int = 40


@dataclass
class GeneralSettings:
    city: str = "New Delhi"
    units: str = "metric"               # metric / imperial
    start_minimized: bool = False
    start_with_windows: bool = False
    quick_apps: list[str] = field(default_factory=lambda: [
        "chrome", "notepad", "calculator", "explorer", "vscode", "spotify",
    ])
    search_provider: str = "duckduckgo"  # duckduckgo / tavily


@dataclass
class Settings:
    ai: AISettings = field(default_factory=AISettings)
    voice: VoiceSettings = field(default_factory=VoiceSettings)
    language: LanguageSettings = field(default_factory=LanguageSettings)
    automation: AutomationSettings = field(default_factory=AutomationSettings)
    memory: MemorySettings = field(default_factory=MemorySettings)
    general: GeneralSettings = field(default_factory=GeneralSettings)

    # ---- persistence -----------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Settings":
        s = cls()
        for f in fields(cls):
            section = getattr(s, f.name)
            for k, v in (data.get(f.name) or {}).items():
                if hasattr(section, k):
                    setattr(section, k, v)
        return s


_lock = threading.Lock()


def load_settings(path: Path = SETTINGS_FILE) -> Settings:
    ensure_dirs()
    if path.exists():
        try:
            return Settings.from_dict(json.loads(path.read_text(encoding="utf-8")))
        except Exception:  # corrupt file: keep a copy and start fresh
            log.exception("Could not read %s; using defaults", path)
            path.rename(path.with_suffix(".bad.json"))
    s = Settings()
    save_settings(s, path)
    return s


def save_settings(settings: Settings, path: Path = SETTINGS_FILE) -> None:
    ensure_dirs()
    with _lock:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(settings.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)


def load_env() -> None:
    """Load optional secrets from .env (never committed)."""
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    load_dotenv(BASE_DIR / ".env")


def secret(name: str) -> str:
    return os.environ.get(name, "").strip()
