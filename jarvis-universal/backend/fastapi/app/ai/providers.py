"""AI provider abstraction.

Every supported provider speaks the OpenAI-compatible chat-completions protocol (streaming + tool calls):
  ollama     http://<host>:11434/v1                                   (local, free)
  gemini     https://generativelanguage.googleapis.com/v1beta/openai  (Google AI Studio key)
  groq       https://api.groq.com/openai/v1                           (Groq key)
  openrouter https://openrouter.ai/api/v1                             (OpenRouter key)
Adding a provider is one entry in PROVIDERS. The orchestrator tries providers in the user's order and falls
back to the next one when a provider is unreachable, rate-limited or failing *before* any text was streamed.
"""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

import httpx

log = logging.getLogger("jarvis.ai")

PROVIDERS: dict[str, dict[str, str]] = {
    "ollama": {"base": "", "label": "Ollama (local)"},
    "gemini": {"base": "https://generativelanguage.googleapis.com/v1beta/openai", "label": "Google Gemini"},
    "groq": {"base": "https://api.groq.com/openai/v1", "label": "Groq"},
    "openrouter": {"base": "https://openrouter.ai/api/v1", "label": "OpenRouter"},
}


class ProviderError(Exception):
    def __init__(self, message: str, retryable: bool = True):
        super().__init__(message)
        self.retryable = retryable


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: str
    extra: dict[str, Any] | None = None   # provider data that must be echoed back (Gemini thought signatures)


@dataclass
class StreamEvent:
    type: str                      # "token" | "tool_calls" | "done"
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)


@dataclass
class Provider:
    name: str
    base_url: str
    model: str
    api_key: str = ""
    timeout: float = 120

    @property
    def label(self) -> str:
        return f"{PROVIDERS.get(self.name, {}).get('label', self.name)} · {self.model}"

    def _headers(self) -> dict[str, str]:
        h = {"Content-Type": "application/json"}
        if self.api_key:
            h["Authorization"] = f"Bearer {self.api_key}"
        if self.name == "openrouter":
            h["X-Title"] = "JARVIS"
        return h

    async def stream(self, messages: list[dict[str, Any]], tools: list[dict] | None,
                     max_tokens: int, temperature: float = 0.6) -> AsyncIterator[StreamEvent]:
        body: dict[str, Any] = {"model": self.model, "messages": messages, "stream": True,
                                "max_tokens": max_tokens, "temperature": temperature}
        if tools:
            body["tools"] = tools
        calls: dict[int, dict[str, str]] = {}
        in_think = False
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(self.timeout, connect=8)) as client:
                async with client.stream("POST", f"{self.base_url}/chat/completions", json=body,
                                         headers=self._headers()) as r:
                    if r.status_code >= 400:
                        detail = (await r.aread()).decode(errors="replace")[:300]
                        retry = r.status_code in (408, 409, 429) or r.status_code >= 500 or r.status_code in (401, 403, 404)
                        raise ProviderError(f"{self.label}: HTTP {r.status_code} {detail}", retryable=retry)
                    async for line in r.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        data = line[5:].strip()
                        if data == "[DONE]":
                            break
                        try:
                            chunk = json.loads(data)
                        except json.JSONDecodeError:
                            continue
                        if chunk.get("error"):
                            raise ProviderError(f"{self.label}: {chunk['error']}")
                        for choice in chunk.get("choices") or []:
                            delta = choice.get("delta") or {}
                            text = delta.get("content") or ""
                            if text:
                                # Some models stream their reasoning inline as <think>…</think>; never show it.
                                out = []
                                while text:
                                    if in_think:
                                        end = text.find("</think>")
                                        if end < 0:
                                            text = ""
                                        else:
                                            in_think, text = False, text[end + 8:]
                                    else:
                                        start = text.find("<think>")
                                        if start < 0:
                                            out.append(text)
                                            text = ""
                                        else:
                                            out.append(text[:start])
                                            in_think, text = True, text[start + 7:]
                                if "".join(out):
                                    yield StreamEvent("token", "".join(out))
                            for tc in delta.get("tool_calls") or []:
                                slot = calls.setdefault(tc.get("index", len(calls)),
                                                        {"id": "", "name": "", "arguments": "", "extra": None})
                                if tc.get("extra_content"):
                                    slot["extra"] = tc["extra_content"]
                                slot["id"] = tc.get("id") or slot["id"]
                                fn = tc.get("function") or {}
                                slot["name"] += fn.get("name") or ""
                                args = fn.get("arguments")
                                if isinstance(args, dict):
                                    args = json.dumps(args)
                                slot["arguments"] += args or ""
        except httpx.ConnectError as e:
            raise ProviderError(f"{self.label}: cannot connect ({self.base_url}).") from e
        except httpx.TimeoutException as e:
            raise ProviderError(f"{self.label}: timed out.") from e
        except httpx.HTTPError as e:
            raise ProviderError(f"{self.label}: {e}") from e
        if calls:
            yield StreamEvent("tool_calls", tool_calls=[
                ToolCall(id=c["id"] or f"call_{i}", name=c["name"], arguments=c["arguments"] or "{}",
                         extra=c["extra"])
                for i, c in sorted(calls.items())])
        yield StreamEvent("done")

    async def complete(self, messages: list[dict[str, Any]], max_tokens: int = 400) -> str:
        parts = []
        async for ev in self.stream(messages, None, max_tokens, temperature=0.3):
            if ev.type == "token":
                parts.append(ev.text)
        return "".join(parts).strip()

    async def health(self) -> dict[str, Any]:
        try:
            async with httpx.AsyncClient(timeout=6) as client:
                r = await client.get(f"{self.base_url}/models", headers=self._headers())
            ok = r.status_code == 200
            models = [m.get("id") for m in (r.json().get("data") or [])] if ok else []
            return {"provider": self.name, "model": self.model, "ok": ok and (not models or self._has_model(models)),
                    "detail": "" if ok else f"HTTP {r.status_code}",
                    "model_installed": self._has_model(models) if models else None}
        except httpx.HTTPError as e:
            return {"provider": self.name, "model": self.model, "ok": False, "detail": str(e) or type(e).__name__}

    def _has_model(self, models: list[str]) -> bool:
        m = self.model.removeprefix("models/")
        return any(x and (x == m or x.removeprefix("models/") == m or x == f"{m}:latest") for x in models)


def build_provider(name: str, *, model: str, api_key: str = "", ollama_host: str = "", timeout: float = 120) -> Provider:
    if name not in PROVIDERS:
        raise ValueError(f"Unknown AI provider '{name}'.")
    base = f"{ollama_host.rstrip('/')}/v1" if name == "ollama" else PROVIDERS[name]["base"]
    return Provider(name=name, base_url=base, model=model, api_key=api_key, timeout=timeout)
