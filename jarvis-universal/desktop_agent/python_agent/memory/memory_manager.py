"""High-level memory API used by the AI engine and the Memory panel."""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from memory.database import Database
from memory.vector_store import VectorStore

log = logging.getLogger(__name__)

# Things that must never be stored: passwords, keys, tokens, card numbers, OTPs.
_SECRET_PATTERNS = [
    re.compile(r"\b(password|passwd|pwd|passcode|pin|otp|cvv|api[_ -]?key|secret|token)\b", re.I),
    re.compile(r"\b(paasword|pasword)\b", re.I),
    re.compile(r"\bsk[-_][A-Za-z0-9_-]{16,}"),          # OpenAI/ElevenLabs/Anthropic-style keys
    re.compile(r"\bAIza[0-9A-Za-z_-]{30,}"),            # Google API keys
    re.compile(r"\bAQ\.[0-9A-Za-z_-]{30,}"),            # Google keys (new format)
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}"),        # GitHub tokens
    re.compile(r"\b(?:\d[ -]?){13,19}\b"),              # card-like numbers
]


def contains_secret(text: str) -> bool:
    return any(p.search(text) for p in _SECRET_PATTERNS)


class MemoryManager:
    def __init__(self, db_path: Path | str, vector_path: Path | None, semantic: bool = True) -> None:
        self.db = Database(db_path)
        self.vectors = VectorStore(vector_path, enabled=semantic and vector_path is not None) if vector_path else VectorStore(Path("."), enabled=False)
        self.conversation_id = self.db.new_conversation()
        # Optional cloud hooks set by agent.cloud_link when the agent is paired with an account.
        self.on_remember: Callable[[str, str], None] | None = None
        self.shared_context: Callable[[str], list[str]] | None = None

    # ---- conversation log -------------------------------------------------
    def log_message(self, role: str, content: str, language: str = "") -> None:
        if contains_secret(content):
            content = "[message hidden: it looked like it contained a secret]"
        self.db.add_message(self.conversation_id, role, content, language)

    def recent_messages(self, limit: int) -> list[dict[str, str]]:
        return [
            {"role": m["role"], "content": m["content"]}
            for m in self.db.messages(self.conversation_id, limit=limit)
            if m["role"] in ("user", "assistant")
        ]

    def new_conversation(self) -> None:
        self.conversation_id = self.db.new_conversation()

    # ---- explicit memories -------------------------------------------------
    def remember(self, content: str, kind: str = "fact") -> tuple[bool, str]:
        content = content.strip()
        if not content:
            return False, "Nothing to remember."
        if contains_secret(content):
            return False, "I don't store passwords, keys or other secrets."
        if kind not in ("fact", "note", "preference", "summary"):
            kind = "fact"
        memory_id = self.db.add_memory(kind, content)
        self.vectors.add(memory_id, content, kind)
        if self.on_remember:            # shared (cloud) memory, when the agent is linked to an account
            try:
                self.on_remember(content, kind)
            except Exception:  # noqa: BLE001 - local memory is already saved
                log.warning("Cloud memory sync failed", exc_info=True)
        return True, f"Saved to memory (#{memory_id})."

    def recall(self, query: str, n: int = 4) -> list[dict[str, Any]]:
        ids = self.vectors.search(query, n=n)
        if ids:
            rows = {r["id"]: r for r in self.db.memories()}
            found = [rows[i] for i in ids if i in rows]
            if found:
                return found
        return self.db.search_memories(re.findall(r"\w+", query), limit=n)

    def all_memories(self) -> list[dict[str, Any]]:
        return self.db.memories()

    def delete_memory(self, memory_id: int) -> None:
        self.db.delete_memory(memory_id)
        self.vectors.delete(memory_id)

    def clear_all(self) -> None:
        self.db.clear_all()
        self.vectors.clear()
        self.conversation_id = self.db.new_conversation()

    # ---- preferences ------------------------------------------------------
    def set_preference(self, key: str, value: str) -> tuple[bool, str]:
        if contains_secret(f"{key} {value}"):
            return False, "I don't store secrets."
        self.db.set_preference(key.strip().lower(), value.strip())
        return True, f"Preference saved: {key} = {value}"

    def preferences(self) -> dict[str, str]:
        return self.db.preferences()

    # ---- summaries --------------------------------------------------------
    def summarize_old_conversations(self, summarize: Callable[[str], str], min_messages: int = 6) -> int:
        """Summarize finished conversations that have no summary yet; returns count."""
        done = 0
        for conv in self.db.conversations(limit=200):
            if conv["id"] == self.conversation_id or conv["summary"] or conv["message_count"] < min_messages:
                continue
            transcript = "\n".join(f"{m['role']}: {m['content']}" for m in self.db.messages(conv["id"]))[-8000:]
            try:
                summary = summarize(transcript).strip()
            except Exception as exc:
                log.warning("Summary failed: %s", exc)
                break
            if summary:
                self.db.set_summary(conv["id"], summary)
                mid = self.db.add_memory("summary", summary)
                self.vectors.add(mid, summary, "summary")
                done += 1
        return done

    def context_block(self, query: str, n: int = 4) -> str:
        """Text injected into the system prompt: preferences + relevant memories."""
        lines = []
        prefs = self.preferences()
        if prefs:
            lines.append("User preferences: " + "; ".join(f"{k}: {v}" for k, v in list(prefs.items())[:20]))
        mems = self.recall(query, n=n)
        seen = {m["content"].strip().lower() for m in mems}
        shared: list[str] = []
        if self.shared_context:         # memories saved from the user's other devices
            try:
                shared = [c for c in self.shared_context(query) if c.strip().lower() not in seen][:n]
            except Exception:  # noqa: BLE001 - offline: local memory only
                shared = []
        if mems or shared:
            lines.append("Relevant saved memories:")
            lines += [f"- ({m['kind']}) {m['content']}" for m in mems]
            lines += [f"- {c}" for c in shared]
        return "\n".join(lines)

    def close(self) -> None:
        self.db.close()
