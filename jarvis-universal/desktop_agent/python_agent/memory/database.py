"""SQLite persistence: conversations, messages, preferences, notes, facts, tasks."""

from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS conversations (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at  REAL NOT NULL,
    title       TEXT DEFAULT '',
    summary     TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS messages (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id INTEGER NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    role            TEXT NOT NULL,
    content         TEXT NOT NULL,
    language        TEXT DEFAULT '',
    created_at      REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_conv ON messages(conversation_id);
CREATE TABLE IF NOT EXISTS memories (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    kind        TEXT NOT NULL CHECK (kind IN ('fact', 'note', 'preference', 'summary')),
    content     TEXT NOT NULL,
    created_at  REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS preferences (
    key         TEXT PRIMARY KEY,
    value       TEXT NOT NULL,
    updated_at  REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS tasks (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    tool        TEXT NOT NULL,
    arguments   TEXT NOT NULL,
    status      TEXT NOT NULL,
    result      TEXT DEFAULT '',
    created_at  REAL NOT NULL
);
"""


class Database:
    """Small thread-safe wrapper around one SQLite connection."""

    def __init__(self, path: Path | str) -> None:
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        with self._lock:
            self._conn.execute("PRAGMA foreign_keys = ON")
            self._conn.execute("PRAGMA journal_mode = WAL")
            self._conn.executescript(SCHEMA)
            self._conn.commit()

    def execute(self, sql: str, params: tuple | dict = ()) -> sqlite3.Cursor:
        with self._lock:
            cur = self._conn.execute(sql, params)
            self._conn.commit()
            return cur

    def query(self, sql: str, params: tuple | dict = ()) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(r) for r in self._conn.execute(sql, params).fetchall()]

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # ---- conversations ----------------------------------------------------
    def new_conversation(self, title: str = "") -> int:
        return self.execute(
            "INSERT INTO conversations (started_at, title) VALUES (?, ?)", (time.time(), title)
        ).lastrowid

    def add_message(self, conversation_id: int, role: str, content: str, language: str = "") -> int:
        return self.execute(
            "INSERT INTO messages (conversation_id, role, content, language, created_at) VALUES (?,?,?,?,?)",
            (conversation_id, role, content, language, time.time()),
        ).lastrowid

    def messages(self, conversation_id: int, limit: int | None = None) -> list[dict[str, Any]]:
        sql = "SELECT * FROM messages WHERE conversation_id = ? ORDER BY id"
        rows = self.query(sql, (conversation_id,))
        return rows[-limit:] if limit else rows

    def conversations(self, limit: int = 50) -> list[dict[str, Any]]:
        return self.query(
            "SELECT c.*, (SELECT COUNT(*) FROM messages m WHERE m.conversation_id = c.id) AS message_count "
            "FROM conversations c ORDER BY c.id DESC LIMIT ?",
            (limit,),
        )

    def set_summary(self, conversation_id: int, summary: str) -> None:
        self.execute("UPDATE conversations SET summary = ? WHERE id = ?", (summary, conversation_id))

    def delete_conversation(self, conversation_id: int) -> None:
        self.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,))

    # ---- memories ---------------------------------------------------------
    def add_memory(self, kind: str, content: str) -> int:
        return self.execute(
            "INSERT INTO memories (kind, content, created_at) VALUES (?, ?, ?)", (kind, content, time.time())
        ).lastrowid

    def memories(self, kind: str | None = None) -> list[dict[str, Any]]:
        if kind:
            return self.query("SELECT * FROM memories WHERE kind = ? ORDER BY id DESC", (kind,))
        return self.query("SELECT * FROM memories ORDER BY id DESC")

    def search_memories(self, words: list[str], limit: int = 5) -> list[dict[str, Any]]:
        """Keyword fallback when semantic search is unavailable."""
        words = [w for w in words if len(w) > 2][:8]
        if not words:
            return []
        clause = " OR ".join("content LIKE ?" for _ in words)
        rows = self.query(f"SELECT * FROM memories WHERE {clause}", tuple(f"%{w}%" for w in words))
        rows.sort(key=lambda r: -sum(w.lower() in r["content"].lower() for w in words))
        return rows[:limit]

    def delete_memory(self, memory_id: int) -> None:
        self.execute("DELETE FROM memories WHERE id = ?", (memory_id,))

    # ---- preferences ------------------------------------------------------
    def set_preference(self, key: str, value: str) -> None:
        self.execute(
            "INSERT INTO preferences (key, value, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
            (key, value, time.time()),
        )

    def preferences(self) -> dict[str, str]:
        return {r["key"]: r["value"] for r in self.query("SELECT key, value FROM preferences")}

    def delete_preference(self, key: str) -> None:
        self.execute("DELETE FROM preferences WHERE key = ?", (key,))

    # ---- task history -----------------------------------------------------
    def log_task(self, tool: str, arguments: str, status: str, result: str = "") -> int:
        return self.execute(
            "INSERT INTO tasks (tool, arguments, status, result, created_at) VALUES (?,?,?,?,?)",
            (tool, arguments, status, result[:2000], time.time()),
        ).lastrowid

    def tasks(self, limit: int = 100) -> list[dict[str, Any]]:
        return self.query("SELECT * FROM tasks ORDER BY id DESC LIMIT ?", (limit,))

    # ---- wipe -------------------------------------------------------------
    def clear_all(self) -> None:
        with self._lock:
            for table in ("messages", "conversations", "memories", "preferences", "tasks"):
                self._conn.execute(f"DELETE FROM {table}")
            self._conn.commit()
