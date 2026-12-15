"""Tools the cloud brain can call. Computer actions are never run on the server: they become commands
for one of the user's own devices, which validates them and asks for confirmation where needed."""

from __future__ import annotations

import asyncio
import datetime as dt
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from app.config import settings
from app.hub import hub
from app.security import Principal
from app.services import store
from app.services.weather import WeatherError, WeatherService
from app.services.web_search import SearchError, WebSearch

_weather = WeatherService()
_search = WebSearch()


@dataclass
class ToolContext:
    principal: Principal
    timezone: str = "Asia/Kolkata"


Handler = Callable[[ToolContext, dict[str, Any]], Awaitable[str]]


def _fn(name: str, desc: str, props: dict[str, Any], required: list[str] | None = None) -> dict:
    return {"type": "function", "function": {"name": name, "description": desc, "parameters": {
        "type": "object", "properties": props, "required": required or []}}}


def _s(desc: str) -> dict:
    return {"type": "string", "description": desc}


SCHEMAS = [
    _fn("get_datetime", "Current date and time for the user.", {}),
    _fn("get_weather", "Live weather for a city.", {"city": _s("City name; empty for the user's default city")}),
    _fn("web_search", "Search the web for current information.", {"query": _s("Search query")}, ["query"]),
    _fn("news_search", "Latest news on a topic.", {"query": _s("Topic")}, ["query"]),
    _fn("remember", "Save a fact the user explicitly asked you to remember. Never secrets.",
        {"content": _s("The fact, in a short sentence")}, ["content"]),
    _fn("recall", "Search the user's saved memories.", {"query": _s("What to look for")}, ["query"]),
    _fn("list_devices", "List the user's devices, whether each is online and which actions it supports.", {}),
    _fn("run_on_device", "Run an action on one of the user's own online devices (e.g. open an app on the laptop, "
        "send a notification to the phone). The device validates it and may ask the user to confirm.",
        {"device": _s("Device name, id, or 'laptop'/'phone'"), "action": _s("One of the device's supported actions"),
         "args": {"type": "object", "description": "Arguments for the action, e.g. {\"name\": \"chrome\"}"}},
        ["device", "action"]),
    _fn("add_task", "Add a to-do or reminder for the user (synced to all devices).",
        {"title": _s("Task text"), "due": _s("Optional ISO date-time")}, ["title"]),
]


def _str(args: dict, key: str, limit: int = 500, required: bool = True) -> str:
    v = args.get(key, "")
    if not isinstance(v, (str, int, float)):
        raise ValueError(f"'{key}' must be text.")
    v = str(v).strip()
    if required and not v:
        raise ValueError(f"Missing '{key}'.")
    if len(v) > limit or "\x00" in v:
        raise ValueError(f"'{key}' is too long or invalid.")
    return v


async def t_datetime(ctx: ToolContext, a: dict) -> str:
    try:
        now = dt.datetime.now(ZoneInfo(ctx.timezone))
    except Exception:  # noqa: BLE001
        now = dt.datetime.now(dt.timezone.utc)
    return now.strftime(f"[Live] %A %d %B %Y, %I:%M %p ({ctx.timezone})")


async def t_weather(ctx: ToolContext, a: dict) -> str:
    city = _str(a, "city", 100, required=False) or settings.default_city
    try:
        return await asyncio.to_thread(_weather.describe, city)
    except WeatherError as e:
        return f"Weather unavailable: {e}"


async def t_search(ctx: ToolContext, a: dict, news: bool = False) -> str:
    q = _str(a, "query", 300)
    try:
        return await asyncio.to_thread(_search.describe, q, 5, news)
    except SearchError as e:
        return f"Search unavailable: {e}"


async def t_remember(ctx: ToolContext, a: dict) -> str:
    try:
        m = await store.add_memory(ctx.principal, _str(a, "content", 2000))
    except HTTPException as e:
        return f"Not saved: {e.detail}"
    return f"Saved to memory: {m['content']}"


async def t_recall(ctx: ToolContext, a: dict) -> str:
    ms = await store.search_memories(ctx.principal, _str(a, "query", 300), 8)
    return "\n".join(f"- {m['content']}" for m in ms) if ms else "No matching memories."


async def t_devices(ctx: ToolContext, a: dict) -> str:
    from app import db
    async with db.user_tx(ctx.principal.user_id) as conn:
        devs = db.rows(await conn.fetch(
            "select id, name, platform, kind, capabilities from jarvis.devices where revoked_at is null"))
    online = hub.online_devices(ctx.principal.user_id)
    if not devs:
        return "No devices registered."
    return "\n".join(
        f"- {d['name']} ({d['platform']}, {'online' if d['id'] in online else 'offline'}"
        f"{', this device' if d['id'] == ctx.principal.device_id else ''}) actions: {', '.join(d['capabilities']) or 'none'}"
        for d in devs)


async def t_run_on_device(ctx: ToolContext, a: dict) -> str:
    dev = await store.resolve_device(ctx.principal, _str(a, "device", 80))
    if not dev:
        return "No such device. Use list_devices to see the user's devices."
    action = _str(a, "action", 64)
    args = a.get("args") or {}
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except json.JSONDecodeError:
            return "args must be a JSON object."
    if not isinstance(args, dict):
        return "args must be an object."
    try:
        task = await store.create_command(ctx.principal, dev["id"], action, args, f"{action} on {dev['name']}")
    except HTTPException as e:
        return f"Not sent: {e.detail}"
    fut = hub.expect(task["id"])
    try:
        done = await asyncio.wait_for(fut, timeout=settings.remote_command_wait)
    except asyncio.TimeoutError:
        return (f"Sent to {dev['name']}; it has not finished yet (it may be waiting for the user to confirm there). "
                f"Task id {task['id']}.")
    finally:
        hub.forget(task["id"])
    return f"{dev['name']} reported {done['status']}: {done.get('result') or ''}".strip()


async def t_add_task(ctx: ToolContext, a: dict) -> str:
    from app import db
    title = _str(a, "title", 300)
    due = None
    if a.get("due"):
        try:
            due = dt.datetime.fromisoformat(_str(a, "due", 40))
            if due.tzinfo is None:
                due = due.replace(tzinfo=ZoneInfo(ctx.timezone))
        except ValueError:
            due = None
    async with db.user_tx(ctx.principal.user_id) as conn:
        r = await conn.fetchrow(
            "insert into jarvis.tasks(user_id, kind, title, source_device, due_at) values ($1::uuid, 'todo', $2, $3::uuid, $4) "
            "returning id, kind, title, status, due_at, created_at", ctx.principal.user_id, title, ctx.principal.device_id, due)
    task = db.row(r)
    await hub.publish(ctx.principal.user_id, {"type": "task.updated", "task": task})
    return f"Task added: {title}" + (f" (due {due:%d %b %I:%M %p})" if due else "")


HANDLERS: dict[str, Handler] = {
    "get_datetime": t_datetime, "get_weather": t_weather, "web_search": t_search,
    "news_search": lambda c, a: t_search(c, a, news=True), "remember": t_remember, "recall": t_recall,
    "list_devices": t_devices, "run_on_device": t_run_on_device, "add_task": t_add_task,
}


async def run_tool(ctx: ToolContext, name: str, raw_args: str | dict) -> tuple[str, bool]:
    handler = HANDLERS.get(name)
    if not handler:
        return f"Unknown tool '{name}'.", False
    try:
        args = raw_args if isinstance(raw_args, dict) else json.loads(raw_args or "{}")
        if not isinstance(args, dict):
            raise ValueError("Arguments must be an object.")
        return (await handler(ctx, args))[:6000], True
    except (ValueError, json.JSONDecodeError) as e:
        return f"Invalid arguments: {e}", False
