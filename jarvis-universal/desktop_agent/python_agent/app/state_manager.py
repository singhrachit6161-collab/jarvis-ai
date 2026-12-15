"""Central AI state (IDLE / LISTENING / THINKING / SPEAKING / EXECUTING / ERROR).

Thread-safe: background workers call ``set_state`` from any thread; the Qt
signal is delivered to the UI thread through a queued connection.
"""

from __future__ import annotations

import enum
import threading

from PySide6.QtCore import QObject, Signal


class AIState(str, enum.Enum):
    IDLE = "IDLE"
    LISTENING = "LISTENING"
    THINKING = "THINKING"
    SPEAKING = "SPEAKING"
    EXECUTING = "EXECUTING"
    ERROR = "ERROR"


class StateManager(QObject):
    state_changed = Signal(str, str)  # (state, detail)

    def __init__(self) -> None:
        super().__init__()
        self._state = AIState.IDLE
        self._lock = threading.Lock()

    @property
    def state(self) -> AIState:
        return self._state

    def set_state(self, state: AIState, detail: str = "") -> None:
        with self._lock:
            self._state = state
        self.state_changed.emit(state.value, detail)
