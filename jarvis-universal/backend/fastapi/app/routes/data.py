"""Conversations, memory, preferences, tasks, activity log, personal-data export, user secrets, emergency stop."""

from __future__ import annotations

import datetime as dt
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app import db
from app.deps import audit, current_principal
from app.hub import hub
from app.security import Principal, encrypt
from app.services import push, store

router = APIRouter(prefix="/v1", tags=["data"])


# ---------------- conversations ----------------
@router.get("/conversations")
async def conversations(p: Principal = Depends(current_principal), limit: int = Query(50, ge=1, le=200)) -> list[dict]:
    async with db.user_tx(p.user_id) as conn:
        return db.rows(await conn.fetch(
            "select c.id, c.title, c.summary, c.created_at, c.updated_at, "
            "(select count(*) from jarvis.messages m where m.conversation_id = c.id) as message_count "
            "from jarvis.conversations c order by c.updated_at desc limit $1", limit))


class NewConversation(BaseModel):
    title: str = Field(default="New conversation", min_length=1, max_length=120)


@router.post("/conversations")
async def new_conversation(body: NewConversation, p: Principal = Depends(current_principal)) -> dict:
    async with db.user_tx(p.user_id) as conn:
        r = await conn.fetchrow("insert into jarvis.conversations(user_id, title) values ($1::uuid, $2) returning *",
                                p.user_id, body.title)
    conv = db.row(r)
    await hub.publish(p.user_id, {"type": "conversation.updated", "conversation": conv})
    return conv


@router.get("/conversations/{cid}/messages")
async def messages(cid: str, p: Principal = Depends(current_principal), after_id: int = 0,
                   limit: int = Query(200, ge=1, le=1000)) -> list[dict]:
    async with db.user_tx(p.user_id) as conn:
        return db.rows(await conn.fetch(
            "select id, conversation_id, role, content, language, device_id, meta, created_at from jarvis.messages "
            "where conversation_id = $1::uuid and id > $2 and role in ('user','assistant') order by id limit $3",
            cid, after_id, limit))


class MessageIn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=20000)
    language: str | None = Field(default=None, max_length=8)


@router.post("/conversations/{cid}/messages")
async def post_message(cid: str, body: MessageIn, p: Principal = Depends(current_principal)) -> dict:
    """Used by devices that answered locally (e.g. desktop with local Ollama) to sync the exchange."""
    async with db.user_tx(p.user_id) as conn:
        if not await conn.fetchval("select 1 from jarvis.conversations where id = $1::uuid", cid):
            raise HTTPException(404, "Conversation not found.")
    return await store.add_message(p, cid, body.role, body.content, body.language)


@router.delete("/conversations/{cid}")
async def delete_conversation(cid: str, p: Principal = Depends(current_principal)) -> dict:
    async with db.user_tx(p.user_id) as conn:
        n = await conn.execute("delete from jarvis.conversations where id = $1::uuid", cid)
    await hub.publish(p.user_id, {"type": "conversation.updated", "deleted": cid})
    return {"deleted": int(n.split()[-1])}


@router.delete("/conversations")
async def clear_history(p: Principal = Depends(current_principal)) -> dict:
    async with db.user_tx(p.user_id) as conn:
        n = await conn.execute("delete from jarvis.conversations")
    await audit(p.user_id, p.device_id, "history.clear")
    await hub.publish(p.user_id, {"type": "conversation.updated", "cleared": True})
    return {"deleted": int(n.split()[-1])}


# ---------------- memory ----------------
class MemoryIn(BaseModel):
    content: str = Field(min_length=1, max_length=2000)
    kind: Literal["fact", "note", "preference", "summary"] = "fact"


@router.get("/memories")
async def list_memories(p: Principal = Depends(current_principal), q: str = "",
                        limit: int = Query(100, ge=1, le=500)) -> list[dict]:
    return await store.search_memories(p, q, limit)


@router.post("/memories")
async def save_memory(body: MemoryIn, p: Principal = Depends(current_principal)) -> dict:
    return await store.add_memory(p, body.content, body.kind)


@router.delete("/memories/{mid}")
async def delete_memory(mid: str, p: Principal = Depends(current_principal)) -> dict:
    return {"deleted": await store.delete_memory(p, mid)}


@router.delete("/memories")
async def clear_memories(p: Principal = Depends(current_principal)) -> dict:
    n = await store.delete_memory(p, None)
    await audit(p.user_id, p.device_id, "memory.clear", {"count": n})
    return {"deleted": n}


# ---------------- preferences ----------------
@router.get("/preferences")
async def preferences(p: Principal = Depends(current_principal)) -> dict[str, Any]:
    async with db.user_tx(p.user_id) as conn:
        return {r["key"]: r["value"] for r in await conn.fetch("select key, value from jarvis.preferences")}


class PrefIn(BaseModel):
    value: Any


@router.put("/preferences/{key}")
async def set_preference(key: str, body: PrefIn, p: Principal = Depends(current_principal)) -> dict:
    if not (1 <= len(key) <= 64) or not key.replace(".", "").replace("_", "").isalnum():
        raise HTTPException(400, "Invalid preference key.")
    if isinstance(body.value, str) and store.contains_secret(body.value):
        raise HTTPException(400, "Secrets cannot be stored as preferences. Use the secure key settings.")
    async with db.user_tx(p.user_id) as conn:
        await conn.execute(
            "insert into jarvis.preferences(user_id, key, value) values ($1::uuid, $2, $3) "
            "on conflict (user_id, key) do update set value = excluded.value", p.user_id, key, body.value)
    await hub.publish(p.user_id, {"type": "preferences.changed", "key": key, "value": body.value})
    return {key: body.value}


# ---------------- tasks ----------------
TASK_COLS = "id, kind, title, payload, source_device, target_device, status, result, due_at, created_at, updated_at"


class TaskIn(BaseModel):
    kind: Literal["todo", "command", "notify"]
    title: str = Field(min_length=1, max_length=300)
    target_device: str | None = None
    action: str | None = Field(default=None, max_length=64)       # for kind=command
    args: dict[str, Any] = Field(default_factory=dict)
    body: str | None = Field(default=None, max_length=2000)        # for kind=notify
    due_at: dt.datetime | None = None


@router.get("/tasks")
async def list_tasks(p: Principal = Depends(current_principal), status: str | None = None,
                     mine: bool = False, limit: int = Query(100, ge=1, le=500)) -> list[dict]:
    """mine=true: tasks targeted at the calling device (what a device polls after reconnecting)."""
    clauses, params = [], []
    if status:
        params.append(status)
        clauses.append(f"status = ${len(params)}")
    if mine:
        if not p.device_id:
            raise HTTPException(400, "mine=true needs a registered device.")
        params.append(p.device_id)
        clauses.append(f"target_device = ${len(params)}::uuid")
    where = ("where " + " and ".join(clauses)) if clauses else ""
    params.append(limit)
    async with db.user_tx(p.user_id) as conn:
        return db.rows(await conn.fetch(
            f"select {TASK_COLS} from jarvis.tasks {where} order by created_at desc limit ${len(params)}", *params))


@router.post("/tasks")
async def create_task(body: TaskIn, p: Principal = Depends(current_principal)) -> dict:
    if body.kind == "command":
        if not (body.target_device and body.action):
            raise HTTPException(400, "A command needs target_device and action.")
        return await store.create_command(p, body.target_device, body.action, body.args, body.title)

    payload = {"body": body.body} if body.body else {}
    status = "pending"
    if body.kind == "notify":
        if not body.target_device:
            raise HTTPException(400, "A notification needs target_device.")
        status = "sent"
    async with db.user_tx(p.user_id) as conn:
        if body.target_device and not await conn.fetchval(
                "select 1 from jarvis.devices where id = $1::uuid and revoked_at is null", body.target_device):
            raise HTTPException(404, "Target device not found.")
        r = await conn.fetchrow(
            f"insert into jarvis.tasks(user_id, kind, title, payload, source_device, target_device, status, due_at) "
            f"values ($1::uuid, $2, $3, $4, $5::uuid, $6::uuid, $7, $8) returning {TASK_COLS}",
            p.user_id, body.kind, body.title, payload, p.device_id, body.target_device, status, body.due_at)
    task = db.row(r)
    if body.target_device:
        delivered = await hub.send_to_device(p.user_id, body.target_device, {"type": "task.new", "task": task})
        if not delivered and body.kind in ("notify", "todo"):
            # Offline iPhone: wake it with a push (if APNs is configured). The app marks the task done
            # when it next connects and catches up.
            await push.notify_device(p.user_id, body.target_device, body.title, body.body or "",
                                     {"task_id": task["id"]})
    await hub.publish(p.user_id, {"type": "task.updated", "task": task})
    return task


class TaskPatch(BaseModel):
    status: Literal["pending", "running", "awaiting_confirmation", "done", "failed", "rejected", "cancelled"]
    result: str | None = Field(default=None, max_length=8000)


@router.patch("/tasks/{tid}")
async def update_task(tid: str, body: TaskPatch, p: Principal = Depends(current_principal)) -> dict:
    async with db.user_tx(p.user_id) as conn:
        cur = await conn.fetchrow("select kind, target_device, source_device, status from jarvis.tasks where id = $1::uuid", tid)
        if not cur:
            raise HTTPException(404, "Task not found.")
        if cur["kind"] == "command" and body.status != "cancelled" and str(cur["target_device"]) != (p.device_id or ""):
            raise HTTPException(403, "Only the target device can report progress on a command.")
        if cur["status"] in ("done", "failed", "rejected", "cancelled"):
            raise HTTPException(409, "Task is already finished.")
        r = await conn.fetchrow(f"update jarvis.tasks set status = $2, result = coalesce($3, result) where id = $1::uuid "
                                f"returning {TASK_COLS}", tid, body.status, body.result)
        if cur["kind"] == "command" and body.status in ("done", "failed", "rejected"):
            await conn.execute(
                "insert into jarvis.activity_log(user_id, device_id, action, detail, ok) "
                "values ($1::uuid, $2::uuid, 'command.finished', $3, $4)",
                p.user_id, p.device_id, {"task_id": tid, "status": body.status, "result": (body.result or "")[:500]},
                body.status == "done")
    task = db.row(r)
    await hub.publish(p.user_id, {"type": "task.updated", "task": task})
    if task["status"] in ("done", "failed", "rejected", "cancelled"):
        hub.resolve(tid, task)
    return task


# ---------------- activity & export ----------------
@router.get("/activity")
async def activity(p: Principal = Depends(current_principal), limit: int = Query(100, ge=1, le=1000)) -> list[dict]:
    async with db.user_tx(p.user_id) as conn:
        return db.rows(await conn.fetch(
            "select id, device_id, action, detail, ok, created_at from jarvis.activity_log order by id desc limit $1", limit))


@router.get("/export")
async def export(p: Principal = Depends(current_principal)) -> dict:
    """Everything stored about the user, as JSON (secrets excluded: only their names)."""
    out: dict[str, Any] = {"exported_at": dt.datetime.now(dt.timezone.utc).isoformat(), "user_id": p.user_id}
    async with db.user_tx(p.user_id) as conn:
        out["profile"] = db.row(await conn.fetchrow("select * from jarvis.profiles"))
        for t in ("devices", "conversations", "memories", "preferences", "tasks", "activity_log"):
            rs = db.rows(await conn.fetch(f"select * from jarvis.{t}"))
            for r in rs:
                r.pop("token_hash", None)
                r.pop("user_id", None)
            out[t] = rs
        out["messages"] = db.rows(await conn.fetch(
            "select conversation_id, role, content, language, device_id, created_at from jarvis.messages order by id"))
    async with db.system_tx() as conn:
        out["stored_key_names"] = [r["name"] for r in await conn.fetch(
            "select name from jarvis.user_secrets where user_id = $1::uuid", p.user_id)]
    await audit(p.user_id, p.device_id, "data.export")
    return out


# ---------------- user's own cloud AI keys (encrypted, write-only) ----------------
SecretName = Literal["gemini_api_key", "groq_api_key", "openrouter_api_key"]


class SecretIn(BaseModel):
    value: str = Field(min_length=8, max_length=500)


@router.get("/secrets")
async def secret_names(p: Principal = Depends(current_principal)) -> list[str]:
    async with db.system_tx() as conn:
        return [r["name"] for r in await conn.fetch("select name from jarvis.user_secrets where user_id = $1::uuid", p.user_id)]


@router.put("/secrets/{name}")
async def put_secret(name: SecretName, body: SecretIn, p: Principal = Depends(current_principal)) -> dict:
    if p.via_device_token:
        raise HTTPException(403, "Keys can only be changed by the signed-in user.")
    try:
        ct = encrypt(body.value.strip())
    except Exception as e:  # noqa: BLE001
        raise HTTPException(503, str(e)) from e
    async with db.system_tx() as conn:
        await conn.execute("insert into jarvis.user_secrets(user_id, name, ciphertext) values ($1::uuid, $2, $3) "
                           "on conflict (user_id, name) do update set ciphertext = excluded.ciphertext, updated_at = now()",
                           p.user_id, name, ct)
    await audit(p.user_id, p.device_id, "secret.set", {"name": name})
    return {"stored": name}


@router.delete("/secrets/{name}")
async def delete_secret(name: SecretName, p: Principal = Depends(current_principal)) -> dict:
    async with db.system_tx() as conn:
        await conn.execute("delete from jarvis.user_secrets where user_id = $1::uuid and name = $2", p.user_id, name)
    await audit(p.user_id, p.device_id, "secret.delete", {"name": name})
    return {"deleted": name}


# ---------------- emergency stop ----------------
@router.post("/emergency-stop")
async def emergency_stop(p: Principal = Depends(current_principal)) -> dict:
    """Tell every device of the user to stop automation now, and cancel all queued commands."""
    async with db.user_tx(p.user_id) as conn:
        n = await conn.execute("update jarvis.tasks set status = 'cancelled', result = 'Emergency stop.' "
                               "where kind = 'command' and status in ('pending','sent','running','awaiting_confirmation')")
    sent = await hub.publish(p.user_id, {"type": "stop", "from_device": p.device_id})
    await audit(p.user_id, p.device_id, "emergency.stop", {"cancelled": int(n.split()[-1]), "devices_notified": sent})
    return {"cancelled_tasks": int(n.split()[-1]), "connections_notified": sent}
