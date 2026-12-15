"""AI provider interface. Add cloud providers later by implementing AIProvider."""

from __future__ import annotations

import threading
from abc import ABC, abstractmethod
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any


class ProviderError(Exception):
    pass


@dataclass
class ToolCall:
    name: str
    arguments: dict[str, Any] | str
    id: str = ""


@dataclass
class ChatEvent:
    type: str                      # "token" | "tool_calls" | "done"
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    stats: dict[str, Any] = field(default_factory=dict)


@dataclass
class GenerationOptions:
    temperature: float = 0.6
    max_tokens: int = 1024
    timeout: float = 120.0
    think: bool = False


class AIProvider(ABC):
    name = "base"

    @abstractmethod
    def chat_stream(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None,
        options: GenerationOptions,
        cancel: threading.Event | None = None,
    ) -> Iterator[ChatEvent]:
        """Yield token events as they arrive, then tool_calls (if any), then done."""

    @abstractmethod
    def health(self) -> tuple[bool, str]:
        """(ok, message) – is the provider reachable and the model available?"""

    def list_models(self) -> list[str]:
        return []

    def complete(self, prompt: str, options: GenerationOptions | None = None) -> str:
        """Non-streaming helper (summaries etc.)."""
        out = []
        for ev in self.chat_stream([{"role": "user", "content": prompt}], None, options or GenerationOptions()):
            if ev.type == "token":
                out.append(ev.text)
        return "".join(out)


def create_provider(ai_settings) -> AIProvider:
    if ai_settings.provider == "ollama":
        from core.ollama_provider import OllamaProvider

        return OllamaProvider(ai_settings.ollama_host, ai_settings.model)
    raise ProviderError(f"Unknown AI provider: {ai_settings.provider}")
