"""Builds the non-UI core (memory, services, automation, tools, AI engine)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from app.config import DATA_DIR, LOG_DIR, Settings
from automation.app_launcher import AppLauncher
from automation.browser import BrowserAutomation
from automation.file_manager import FileManager
from automation.keyboard_mouse import KeyboardMouse
from automation.system_control import SystemControl
from core.ai_engine import AIEngine
from core.builtin_tools import build_registry
from core.permissions import PermissionManager
from core.providers import create_provider
from core.tool_registry import ToolRegistry
from memory.memory_manager import MemoryManager
from services.system_monitor import SystemMonitor
from services.weather import WeatherService
from services.web_search import WebSearch


@dataclass
class Core:
    settings: Settings
    memory: MemoryManager
    weather: WeatherService
    search: WebSearch
    monitor: SystemMonitor
    launcher: AppLauncher
    browser: BrowserAutomation
    registry: ToolRegistry
    permissions: PermissionManager
    engine: AIEngine

    def shutdown(self) -> None:
        self.browser.shutdown()
        self.memory.close()


def build_core(settings: Settings, data_dir: Path = DATA_DIR, log_dir: Path = LOG_DIR) -> Core:
    memory = MemoryManager(data_dir / "jarvis.db", data_dir / "chroma", semantic=settings.memory.semantic)
    weather = WeatherService()
    search = WebSearch(settings.general.search_provider)
    monitor = SystemMonitor()
    launcher = AppLauncher(settings.automation)
    browser = BrowserAutomation()
    registry = build_registry(
        settings=settings, memory=memory, weather=weather, search=search, monitor=monitor, launcher=launcher,
        files=FileManager(settings.automation), keyboard=KeyboardMouse(data_dir / "screenshots"),
        system=SystemControl(), browser=browser,
    )
    permissions = PermissionManager(settings.automation, log_dir / "actions.log", db=memory.db)
    engine = AIEngine(settings, create_provider(settings.ai), registry, permissions, memory)
    return Core(settings, memory, weather, search, monitor, launcher, browser, registry, permissions, engine)
