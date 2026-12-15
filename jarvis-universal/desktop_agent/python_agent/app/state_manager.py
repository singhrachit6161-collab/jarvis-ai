"""Central AI state (IDLE / LISTENING / THINKING / SPEAKING / EXECUTING / ERROR).

The agent is headless (the Flutter app is the UI), so state changes are plain callbacks.
Thread-safe: background workers call ``set_state`` from any thread.
"""

from __future__ import annotations

import enum
import threading
from collections.abc import Callable


class AIState(str, enum.Enum):
    IDLE = "IDLE"
    LISTENING = "LISTENING"
    THINKING = "THINKING"
    SPEAKING = "SPEAKING"
    EXECUTING = "EXECUTING"
    ERROR = "ERROR"


class StateManager:
    def __init__(self) -> None:
        self._state = AIState.IDLE
        self._lock = threading.Lock()
        self._listeners: list[Callable[[str, str], None]] = []

    @property
    def state(self) -> AIState:
        return self._state

    def subscribe(self, fn: Callable[[str, str], None]) -> None:
        self._listeners.append(fn)

    def set_state(self, state: AIState, detail: str = "") -> None:
        with self._lock:
            self._state = state
        for fn in list(self._listeners):
            fn(state.value, detail)
