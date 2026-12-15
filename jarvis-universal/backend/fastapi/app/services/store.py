"""Shared data operations used by both the REST routes and the AI tools."""

from __future__ import annotations

import json
from typing import Any

import asyncpg
from fastapi import HTTPException

from app import db
from app.hub import hub
from app.security import Principal, contains_secret

MAX_ARGS_BYTES = 8000


# ---------- memory ----------
async def add_memory(p: Principal, content: str, kind: str = "fact") -> dict:
    content = content.strip()
    if not content:
        raise HTTPException(400, "Memory is empty.")
    if contains_secret(content):
        raise HTTPException(400, "That looks like a password, key or other secret. JARVIS never stores secrets in memory.")
    async with db.user_tx(p.user_id) as conn:
        dup = await conn.fetchrow("select id, kind, content, created_at from jarvis.memories where lower(content) = lower($1)",
                                  content)
        if dup:
            return db.row(dup)
        r = await conn.fetchrow(
            "insert into jarvis.memories(user_id, kind, content, source_device) values ($1::uuid, $2, $3, $4::uuid) "
            "returning id, kind, content, created_at", p.user_id, kind, content[:2000], p.device_id)
    mem = db.row(r)
    await hub.publish(p.user_id, {"type": "memory.changed", "action": "added", "memory": mem})
    return mem


async def search_memories(p: Principal, query: str = "", limit: int = 50) -> list[dict]:
    async with db.user_tx(p.user_id) as conn:
        if not query.strip():
            rs = await conn.fetch("select id, kind, content, created_at from jarvis.memories order by created_at desc limit $1",
                                  limit)
        else:
            # Full-text match first, then any-word substring match, so short questions still find facts.
            words = [w for w in "".join(ch if ch.isalnum() else " " for ch in query.lower()).split() if len(w) > 2][:8]
            rs = await conn.fetch(
                """select id, kind, content, created_at,
                          ts_rank(to_tsvector('simple', content), plainto_tsquery('simple', $1)) as rank
                   from jarvis.memories
                   where to_tsvector('simple', content) @@ plainto_tsquery('simple', $1)
                      or exists (select 1 from unnest($2::text[]) w where content ilike '%' || w || '%')
                   order by rank desc, created_at desc limit $3""", query, words, limit)
    out = db.rows(rs)
    for m in out:
        m.pop("rank", None)
    return out


async def delete_memory(p: Principal, memory_id: str | None) -> int:
    async with db.user_tx(p.user_id) as conn:
        if memory_id:
            res = await conn.execute("delete from jarvis.memories where id = $1::uuid", memory_id)
        else:
            res = await conn.execute("delete from jarvis.memories")
    n = int(res.split()[-1])
    await hub.publish(p.user_id, {"type": "memory.changed", "action": "deleted", "id": memory_id})
    return n


# ---------- conversations ----------
async def ensure_conversation(conn: asyncpg.Connection, p: Principal, conversation_id: str | None, title_hint: str) -> str:
    if conversation_id:
        if await conn.fetchval("select 1 from jarvis.conversations where id = $1::uuid", conversation_id):
            return conversation_id
        raise HTTPException(404, "Conversation not found.")
    title = (title_hint.strip().splitlines() or ["New conversation"])[0][:60] or "New conversation"
    return str(await conn.fetchval(
        "insert into jarvis.conversations(user_id, title) values ($1::uuid, $2) returning id", p.user_id, title))


async def add_message(p: Principal, conversation_id: str, role: str, content: str,
                      language: str | None = None, meta: dict | None = None) -> dict:
    async with db.user_tx(p.user_id) as conn:
        r = await conn.fetchrow(
            "insert into jarvis.messages(conversation_id, user_id, role, content, language, device_id, meta) "
            "values ($1::uuid, $2::uuid, $3, $4, $5, $6::uuid, $7) returning id, conversation_id, role, content, language, "
            "device_id, meta, created_at", conversation_id, p.user_id, role, content, language, p.device_id, meta or {})
        await conn.execute("update jarvis.conversations set updated_at = now() where id = $1::uuid", conversation_id)
    msg = db.row(r)
    await hub.publish(p.user_id, {"type": "message.new", "message": msg})
    return msg


# ---------- cross-device commands ----------
async def create_command(p: Principal, target_device: str, action: str, args: dict[str, Any], title: str) -> dict:
    """Queue a command for another device. Only allowed when the target belongs to the user, is not revoked,
    is online right now, and declared it supports this action. The target device validates the arguments again
    and asks its own user for confirmation where needed — the server never runs automation itself."""
    if len(json.dumps(args)) > MAX_ARGS_BYTES:
        raise HTTPException(400, "Command arguments are too large.")
    async with db.user_tx(p.user_id) as conn:
        dev = await conn.fetchrow(
            "select id, name, capabilities, revoked_at from jarvis.devices where id = $1::uuid", target_device)
        if not dev or dev["revoked_at"] is not None:
            raise HTTPException(404, "Target device not found or revoked.")
        if action not in (dev["capabilities"] or []):
            raise HTTPException(403, f"{dev['name']} does not allow the action '{action}'.")
        if not hub.is_online(p.user_id, target_device):
            raise HTTPException(409, f"{dev['name']} is offline. Commands only run on online devices.")
        r = await conn.fetchrow(
            "insert into jarvis.tasks(user_id, kind, title, payload, source_device, target_device, status) "
            "values ($1::uuid, 'command', $2, $3, $4::uuid, $5::uuid, 'sent') returning *",
            p.user_id, title[:300], {"action": action, "args": args}, p.device_id, target_device)
        await conn.execute(
            "insert into jarvis.activity_log(user_id, device_id, action, detail) values ($1::uuid, $2::uuid, 'command.sent', $3)",
            p.user_id, p.device_id, {"task_id": str(r["id"]), "target": target_device, "action": action})
    task = db.row(r)
    await hub.send_to_device(p.user_id, target_device, {"type": "task.new", "task": task})
    await hub.publish(p.user_id, {"type": "task.updated", "task": task})
    return task


async def resolve_device(p: Principal, name_or_id: str) -> dict | None:
    q = name_or_id.strip().lower()
    async with db.user_tx(p.user_id) as conn:
        devs = db.rows(await conn.fetch(
            "select id, name, platform, kind, capabilities from jarvis.devices where revoked_at is null"))
    online = hub.online_devices(p.user_id)
    for d in devs:
        d["online"] = d["id"] in online
    exact = [d for d in devs if d["id"] == q or d["name"].lower() == q]
    if exact:
        return exact[0]
    words = {"laptop": ("windows", "linux", "macos"), "pc": ("windows", "linux", "macos"),
             "computer": ("windows", "linux", "macos"), "desktop": ("windows", "linux", "macos"),
             "phone": ("android", "ios"), "mobile": ("android", "ios"), "iphone": ("ios",), "android": ("android",)}
    for w, plats in words.items():
        if w in q:
            cands = [d for d in devs if d["platform"] in plats] or []
            cands.sort(key=lambda d: (not d["online"], d["kind"] != "agent"))
            if cands:
                return cands[0]
    partial = [d for d in devs if q in d["name"].lower()]
    return partial[0] if partial else None
