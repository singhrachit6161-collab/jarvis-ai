"""Ollama local API provider: streaming chat with tool calling."""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Iterator
from typing import Any

import httpx

from core.providers import AIProvider, ChatEvent, GenerationOptions, ProviderError, ToolCall

log = logging.getLogger(__name__)


class OllamaProvider(AIProvider):
    name = "ollama"

    def __init__(self, host: str = "http://localhost:11434", model: str = "qwen3:4b") -> None:
        self.host = host.rstrip("/")
        self.model = model

    # ---- status ------------------------------------------------------------
    def health(self) -> tuple[bool, str]:
        try:
            r = httpx.get(f"{self.host}/api/tags", timeout=4)
            r.raise_for_status()
        except httpx.HTTPError:
            return False, f"Ollama is not running at {self.host}. Start the Ollama app, then retry."
        names = [m["name"] for m in r.json().get("models", [])]
        if self.model in names or f"{self.model}:latest" in names:
            return True, f"Ollama ready · {self.model}"
        hint = f" Installed: {', '.join(names)}." if names else ""
        return False, f"Model '{self.model}' is not installed. Run: ollama pull {self.model}.{hint}"

    def list_models(self) -> list[str]:
        try:
            r = httpx.get(f"{self.host}/api/tags", timeout=4)
            r.raise_for_status()
            return sorted(m["name"] for m in r.json().get("models", []))
        except httpx.HTTPError:
            return []

    # ---- chat ----------------------------------------------------------------
    def chat_stream(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None,
        options: GenerationOptions,
        cancel: threading.Event | None = None,
    ) -> Iterator[ChatEvent]:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "stream": True,
            "think": options.think,
            "keep_alive": "15m",
            "options": {"temperature": options.temperature, "num_predict": options.max_tokens},
        }
        if tools:
            payload["tools"] = tools
        timeout = httpx.Timeout(connect=5.0, read=options.timeout, write=30.0, pool=5.0)
        try:
            yield from self._stream(payload, timeout, cancel)
        except _ThinkUnsupported:
            payload.pop("think", None)  # older/smaller models reject the think flag
            yield from self._stream(payload, timeout, cancel)

    def _stream(self, payload: dict[str, Any], timeout: httpx.Timeout, cancel) -> Iterator[ChatEvent]:
        calls: list[ToolCall] = []
        try:
            with httpx.stream("POST", f"{self.host}/api/chat", json=payload, timeout=timeout) as r:
                if r.status_code != 200:
                    body = r.read().decode(errors="replace")
                    try:
                        msg = json.loads(body).get("error", body)
                    except json.JSONDecodeError:
                        msg = body
                    if "think" in msg and "think" in payload:
                        raise _ThinkUnsupported()
                    if "not found" in msg:
                        raise ProviderError(f"Model '{self.model}' is not installed. Run: ollama pull {self.model}")
                    raise ProviderError(f"Ollama error ({r.status_code}): {msg[:300]}")
                for line in r.iter_lines():
                    if cancel is not None and cancel.is_set():
                        yield ChatEvent("done", stats={"cancelled": True})
                        return
                    if not line:
                        continue
                    chunk = json.loads(line)
                    if "error" in chunk:
                        raise ProviderError(f"Ollama error: {chunk['error']}")
                    msg = chunk.get("message") or {}
                    if msg.get("content"):
                        yield ChatEvent("token", text=msg["content"])
                    for tc in msg.get("tool_calls") or []:
                        fn = tc.get("function", {})
                        calls.append(ToolCall(fn.get("name", ""), fn.get("arguments") or {}, tc.get("id", "")))
                    if chunk.get("done"):
                        if calls:
                            yield ChatEvent("tool_calls", tool_calls=calls)
                        yield ChatEvent("done", stats={
                            "eval_count": chunk.get("eval_count"),
                            "total_duration_ms": (chunk.get("total_duration") or 0) // 1_000_000,
                        })
                        return
        except httpx.ConnectError:
            raise ProviderError(f"Can't reach Ollama at {self.host}. Is the Ollama app running?") from None
        except httpx.ReadTimeout:
            raise ProviderError(f"The model took longer than {timeout.read:.0f}s to respond.") from None
        except httpx.HTTPError as exc:
            raise ProviderError(f"Connection to Ollama failed: {exc.__class__.__name__}") from None


class _ThinkUnsupported(Exception):
    pass
