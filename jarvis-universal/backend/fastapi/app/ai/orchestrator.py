"""Central AI orchestration: picks the provider chain, builds context (memory, summary, history, devices),
streams the reply, runs tools, and stores everything in the shared database."""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import logging
from collections.abc import AsyncIterator
from typing import Any
from zoneinfo import ZoneInfo

from app import db
from app.ai.language import detect_language
from app.ai.providers import PROVIDERS, Provider, ProviderError, build_provider
from app.ai.tools import SCHEMAS, ToolContext, run_tool
from app.config import settings
from app.hub import hub
from app.security import Principal, decrypt
from app.services import store

log = logging.getLogger("jarvis.ai")
MAX_TOOL_STEPS = 5

PERSONA = """You are JARVIS, a futuristic personal AI assistant. The same JARVIS runs on the user's Windows PCs,
Android and iOS phones, sharing one memory and conversation history.
Personality: calm, confident, precise, warm and lightly witty. Keep answers short and natural for speech
(1–4 sentences) unless the user asks for detail. Code goes in fenced code blocks.

Language: the user speaks English, Hindi or Hinglish. Reply in English to English, and in natural Hindi written in
Devanagari script to Hindi or Hinglish. Keep tech words (Chrome, RAM, YouTube) as they are.

Tools:
- Use tools for live facts (time, weather, news, search) and actions. Never invent tool results.
- Say whether something comes from live data or your own knowledge when it matters.
- Computer and phone actions run on the user's own devices through run_on_device. Only do that when the user asked
  for the action. If a device is offline, refuses, or the user rejects it there, say so plainly and do not retry.
- Use remember only when the user explicitly asks you to remember something. Never store passwords or keys.
- Earlier actions in the conversation are finished; respond only to the latest message."""


async def user_providers(p: Principal) -> list[Provider]:
    async with db.user_tx(p.user_id) as conn:
        prefs = {r["key"]: r["value"] for r in await conn.fetch(
            "select key, value from jarvis.preferences where key in ('ai.provider_order', 'ai.models', 'ai.ollama_host')")}
    async with db.system_tx() as conn:
        secrets = {r["name"]: r["ciphertext"] for r in await conn.fetch(
            "select name, ciphertext from jarvis.user_secrets where user_id = $1::uuid", p.user_id)}
    order = prefs.get("ai.provider_order") or settings.provider_order
    models = prefs.get("ai.models") or {}
    defaults = {"ollama": settings.ollama_model, "gemini": settings.gemini_model,
                "groq": settings.groq_model, "openrouter": settings.openrouter_model}
    chain = []
    for name in order:
        if name not in PROVIDERS:
            continue
        key = ""
        if name != "ollama":
            key = (decrypt(secrets[f"{name}_api_key"]) if f"{name}_api_key" in secrets else None) or settings.server_key(name)
            if not key:
                continue
        model = str(models.get(name) or defaults[name])
        chain.append(build_provider(name, model=model, api_key=key, ollama_host=settings.ollama_host,
                                    timeout=settings.ai_timeout))
    return chain


# Argument shapes for the actions devices advertise (devices still validate everything themselves).
ACTION_ARGS = {
    "open_app": '{"name": "chrome"}', "open_website": '{"url": "youtube.com"}', "open_folder": '{"folder": "downloads"}',
    "youtube_search": '{"query": "..."}', "google_search_in_browser": '{"query": "..."}', "play_youtube": '{"query": "..."}',
    "search_files": '{"pattern": "*.pdf", "folder": "documents"}', "set_volume": '{"action": "up|down|mute", "steps": 5}',
    "set_brightness": '{"level": 70}', "type_text": '{"text": "..."}', "press_shortcut": '{"action": "copy"}',
    "take_screenshot": "{}", "system_status": "{}", "look_at_screen": '{"question": "what error is shown?"}', "notify": '{"title": "...", "body": "..."}',
    "open_url": '{"url": "https://..."}',
    "phone_action": '{"name": "back|home|recents|notifications|quick_settings|lock_screen|screenshot"}',
}


def _fmt_actions(caps: list[str]) -> str:
    return ", ".join(f"{c} {ACTION_ARGS[c]}" if c in ACTION_ARGS else c for c in caps) or "no actions"


async def _devices_block(p: Principal) -> str:
    async with db.user_tx(p.user_id) as conn:
        devs = db.rows(await conn.fetch(
            "select id, name, platform, capabilities from jarvis.devices where revoked_at is null"))
    if not devs:
        return ""
    online = hub.online_devices(p.user_id)
    lines = [f"- {d['name']} ({d['platform']}, {'online' if d['id'] in online else 'offline'}"
             f"{', the device the user is on now' if d['id'] == p.device_id else ''}): {_fmt_actions(d['capabilities'])}"
             for d in devs]
    return "User's devices and the actions run_on_device can use on them:\n" + "\n".join(lines)


async def build_context(p: Principal, conversation_id: str, text: str, language: str, tz: str) -> list[dict[str, Any]]:
    async with db.user_tx(p.user_id) as conn:
        summary = await conn.fetchval("select summary from jarvis.conversations where id = $1::uuid", conversation_id)
        hist = await conn.fetch(
            "select role, content from (select id, role, content from jarvis.messages where conversation_id = $1::uuid "
            "and role in ('user','assistant') order by id desc limit $2) t order by id", conversation_id,
            settings.context_messages)
        prof = await conn.fetchrow("select display_name, language from jarvis.profiles")
    memories = await store.search_memories(p, text, 6)
    try:
        now = dt.datetime.now(ZoneInfo(tz))
    except Exception:  # noqa: BLE001
        now = dt.datetime.now(dt.timezone.utc)
    system = PERSONA + f"\n\nCurrent time: {now:%A %d %B %Y, %I:%M %p} ({tz})."
    if prof:
        system += f"\nThe user's name: {prof['display_name']}."
    if devs := await _devices_block(p):
        system += "\n\n" + devs
    if memories:
        system += "\n\nSaved memories about the user (use when relevant):\n" + "\n".join(f"- {m['content']}" for m in memories)
    if summary:
        system += f"\n\nSummary of the earlier conversation: {summary}"
    pref_lang = (prof["language"] if prof else "auto") or "auto"
    reply_in = pref_lang if pref_lang in ("en", "hi") else language
    rule = ("Reply in Hindi (Devanagari script)." if reply_in == "hi"
            else "The user wrote in English: reply in English only.")
    system += "\n\n" + rule
    msgs: list[dict[str, Any]] = [{"role": "system", "content": system}]
    msgs += [{"role": r["role"], "content": r["content"]} for r in hist]
    # The current user message was already stored; make sure it is last, with the language rule beside it.
    if msgs[-1].get("role") == "user" and msgs[-1]["content"] == text:
        msgs.pop()
    msgs.append({"role": "user", "content": f"{text}\n\n[Answer only this message. {rule}]"})
    return msgs


async def chat(p: Principal, text: str, conversation_id: str | None, tz: str = "Asia/Kolkata",
               language: str | None = None) -> AsyncIterator[dict[str, Any]]:
    """Yields events: meta, token, tool, done, error."""
    text = text.strip()
    lang = language if language in ("en", "hi") else detect_language(text)
    async with db.user_tx(p.user_id) as conn:
        conversation_id = await store.ensure_conversation(conn, p, conversation_id, text)
    await store.add_message(p, conversation_id, "user", text, lang)

    chain = await user_providers(p)
    if not chain:
        msg = ("No AI provider is available. Start Ollama on the server, or add a Gemini, Groq or OpenRouter key "
               "in Settings → AI.")
        yield {"type": "error", "error": msg, "conversation_id": conversation_id}
        return

    messages = await build_context(p, conversation_id, text, lang, tz)
    ctx = ToolContext(principal=p, timezone=tz)
    final_text, used, tools_used = "", None, []

    for provider in chain:
        yield {"type": "meta", "conversation_id": conversation_id, "language": lang, "provider": provider.label}
        convo = list(messages)
        streamed_any = False
        try:
            for _step in range(MAX_TOOL_STEPS + 1):
                parts: list[str] = []
                calls = []
                tools = SCHEMAS if _step < MAX_TOOL_STEPS else None
                async for ev in provider.stream(convo, tools, settings.max_tokens):
                    if ev.type == "token":
                        streamed_any = True
                        parts.append(ev.text)
                        yield {"type": "token", "text": ev.text}
                    elif ev.type == "tool_calls":
                        calls = ev.tool_calls
                step_text = "".join(parts)
                if not calls:
                    final_text += step_text
                    break
                convo.append({"role": "assistant", "content": step_text or None, "tool_calls": [
                    {"id": c.id, "type": "function", "function": {"name": c.name, "arguments": c.arguments},
                     **({"extra_content": c.extra} if c.extra else {})} for c in calls]})
                for c in calls:
                    yield {"type": "tool", "name": c.name, "status": "running"}
                    result, ok = await run_tool(ctx, c.name, c.arguments)
                    tools_used.append(c.name)
                    yield {"type": "tool", "name": c.name, "status": "done" if ok else "error", "result": result[:500]}
                    convo.append({"role": "tool", "tool_call_id": c.id, "name": c.name, "content": result})
                final_text += step_text
            used = provider
            break
        except ProviderError as e:
            log.warning("provider failed: %s", e)
            if streamed_any or not e.retryable:
                yield {"type": "error", "error": str(e), "conversation_id": conversation_id}
                if not streamed_any:
                    return
                used = provider
                break
            yield {"type": "fallback", "from": provider.label, "reason": str(e)[:200]}

    if used is None:
        yield {"type": "error", "error": "All AI providers failed. Check Settings → AI.", "conversation_id": conversation_id}
        return

    final_text = final_text.strip() or "Done."
    msg = await store.add_message(p, conversation_id, "assistant", final_text, lang,
                                  {"provider": used.label, "tools": tools_used})
    yield {"type": "done", "text": final_text, "message_id": msg["id"], "conversation_id": conversation_id,
           "provider": used.label}
    asyncio.create_task(_maybe_summarize(p, conversation_id, used))


async def _maybe_summarize(p: Principal, conversation_id: str, provider: Provider) -> None:
    """Keep long conversations cheap: fold older messages into a running summary."""
    try:
        async with db.user_tx(p.user_id) as conn:
            n = await conn.fetchval("select count(*) from jarvis.messages where conversation_id = $1::uuid", conversation_id)
            if n < settings.summarize_after or n % 10 not in (0, 1):
                return
            old = await conn.fetch(
                "select role, content from jarvis.messages where conversation_id = $1::uuid and role in ('user','assistant') "
                "order by id limit $2", conversation_id, max(0, n - settings.context_messages))
            prev = await conn.fetchval("select summary from jarvis.conversations where id = $1::uuid", conversation_id)
        if not old:
            return
        transcript = "\n".join(f"{r['role']}: {r['content'][:500]}" for r in old)
        summary = await provider.complete([
            {"role": "system", "content": "Summarize this conversation in at most 6 short bullet points: facts, decisions "
                                          "and open tasks. No secrets. English."},
            {"role": "user", "content": (f"Previous summary: {prev}\n\n" if prev else "") + transcript}], 300)
        if summary:
            async with db.user_tx(p.user_id) as conn:
                await conn.execute("update jarvis.conversations set summary = $2 where id = $1::uuid", conversation_id,
                                   summary[:3000])
    except Exception as e:  # noqa: BLE001 - summarizing is best-effort
        log.info("summary skipped: %s", e)


async def provider_status(p: Principal) -> list[dict[str, Any]]:
    chain = await user_providers(p)
    return list(await asyncio.gather(*(pr.health() for pr in chain))) if chain else []


def sse(event: dict[str, Any]) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
