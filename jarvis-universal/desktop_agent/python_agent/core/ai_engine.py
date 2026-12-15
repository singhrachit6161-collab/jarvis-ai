"""The JARVIS brain: routes a command, talks to the model, runs tools, remembers.

``process()`` is blocking and is always called from a background worker
thread, never the UI thread. Progress is reported through callbacks.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import re
import threading
from collections.abc import Callable
from dataclasses import dataclass

from app.state_manager import AIState
from core import intent_router
from core.conversation import build_messages
from core.language import detect_language
from core.permissions import PermissionManager
from core.providers import AIProvider, GenerationOptions, ProviderError
from core.tool_registry import ToolError, ToolRegistry
from memory.memory_manager import MemoryManager

log = logging.getLogger(__name__)

_THINK = re.compile(r"<think>.*?</think>", re.S)


@dataclass
class Callbacks:
    on_state: Callable[[AIState, str], None] = lambda s, d="": None
    on_token: Callable[[str], None] = lambda t: None
    on_tool: Callable[[str, str, bool], None] = lambda name, result, ok: None   # tool activity feed


@dataclass
class Reply:
    text: str
    language: str
    error: bool = False


class AIEngine:
    def __init__(self, settings, provider: AIProvider, registry: ToolRegistry, permissions: PermissionManager,
                 memory: MemoryManager) -> None:
        self.settings = settings
        self.provider = provider
        self.registry = registry
        self.permissions = permissions
        self.memory = memory
        self._cancel = threading.Event()
        self._busy = threading.Lock()

    def set_provider(self, provider: AIProvider) -> None:
        self.provider = provider

    def cancel(self) -> None:
        self._cancel.set()

    # ---- main entry -----------------------------------------------------------
    def process(self, text: str, cb: Callbacks, language: str | None = None) -> Reply:
        text = text.strip()
        if not text:
            return Reply("", "en")
        with self._busy:
            self._cancel.clear()
            lang = language or detect_language(text)
            if self.settings.language.reply_language in ("en", "hi"):
                lang = self.settings.language.reply_language
            if self.settings.memory.enabled:
                self.memory.log_message("user", text, lang)
            try:
                reply = self._handle(text, lang, cb)
            except ProviderError as exc:
                cb.on_state(AIState.ERROR, str(exc))
                reply = Reply(str(exc), lang, error=True)
            except Exception as exc:  # never crash the worker
                log.exception("Engine failure")
                cb.on_state(AIState.ERROR, str(exc))
                reply = Reply(f"Something went wrong: {exc}", lang, error=True)
            if self.settings.memory.enabled and reply.text and not reply.error:
                self.memory.log_message("assistant", reply.text, reply.language)
            return reply

    def _handle(self, text: str, lang: str, cb: Callbacks) -> Reply:
        intent = intent_router.route(text, self.settings.automation.custom_apps)
        if intent is not None:
            cb.on_state(AIState.EXECUTING, intent.tool)
            try:
                result = self.permissions.run(self.registry, intent.tool, intent.args)
                ok = True
            except ToolError as exc:
                result, ok = str(exc), False
            cb.on_tool(intent.tool, result, ok)
            if not intent.summarize or not ok:
                return Reply(self._direct_reply(intent.tool, intent.args, result, ok, lang), lang, error=not ok)
            # Let the model phrase live data naturally (weather, system stats, search).
            return self._chat(text, lang, cb, tool_context=(intent.tool, result))
        return self._chat(text, lang, cb)

    # ---- model conversation ---------------------------------------------------
    def _chat(self, text: str, lang: str, cb: Callbacks, tool_context: tuple[str, str] | None = None) -> Reply:
        ai = self.settings.ai
        history = self.memory.recent_messages(ai.context_messages + 1)[:-1] if self.settings.memory.enabled else []
        mem_block = self.memory.context_block(text, self.settings.memory.recall_results) if self.settings.memory.enabled else ""
        messages = build_messages(history, text, mem_block, lang, self.settings.language.reply_language)
        tools = self.registry.schemas()
        if tool_context:
            name, result = tool_context
            messages.append({"role": "assistant", "content": "", "tool_calls": [{"function": {"name": name, "arguments": {}}}]})
            messages.append({"role": "tool", "content": result, "tool_name": name})
            tools = None  # answer from the data we already have
        opts = GenerationOptions(ai.temperature, ai.max_tokens, ai.request_timeout, ai.think)

        final = ""
        for step in range(ai.max_tool_steps + 1):
            cb.on_state(AIState.THINKING, "")
            parts: list[str] = []
            calls = []
            in_think = False
            for ev in self.provider.chat_stream(messages, tools, opts, self._cancel):
                if ev.type == "token":
                    parts.append(ev.text)
                    # don't stream hidden <think> blocks to the UI
                    joined = "".join(parts)
                    in_think = joined.count("<think>") > joined.count("</think>")
                    if not in_think and "<think>" not in ev.text and "</think>" not in ev.text:
                        cb.on_token(ev.text)
                elif ev.type == "tool_calls":
                    calls = ev.tool_calls
            content = _THINK.sub("", "".join(parts)).strip()
            if self._cancel.is_set():
                return Reply(content or "(stopped)", lang)
            if not calls:
                final = content
                break
            if step == ai.max_tool_steps:
                final = content or "I've reached my step limit for this request."
                break
            messages.append({
                "role": "assistant", "content": content,
                "tool_calls": [{"function": {"name": c.name, "arguments": c.arguments}} for c in calls],
            })
            for c in calls:
                cb.on_state(AIState.EXECUTING, c.name)
                try:
                    result = self.permissions.run(self.registry, c.name, c.arguments)
                    ok = True
                except ToolError as exc:
                    result, ok = f"ERROR: {exc}", False
                cb.on_tool(c.name, result, ok)
                messages.append({"role": "tool", "content": result[:6000], "tool_name": c.name})
            if content:
                cb.on_token("\n")
        return Reply(final or "…", lang)

    # ---- instant replies for routed intents -------------------------------------
    def _direct_reply(self, tool: str, args: dict, result: str, ok: bool, lang: str) -> str:
        hi = lang == "hi"
        if not ok:
            return ("माफ़ कीजिए, यह नहीं हो पाया: " if hi else "Sorry, I couldn't do that: ") + result
        if tool == "get_datetime":
            now = dt.datetime.now()
            if hi:
                return f"अभी {now.strftime('%I:%M %p')} बजे हैं, आज {now.strftime('%d-%m-%Y')} है।"
            return f"It's {now.strftime('%I:%M %p')} on {now.strftime('%A, %d %B %Y')}."
        if tool in ("open_app", "open_website", "open_folder"):
            what = args.get("name") or args.get("url") or args.get("folder")
            return f"{what} खोल रहा हूँ।" if hi else f"Opening {what}."
        if tool == "remember":
            if result.startswith("Saved"):
                return "ठीक है, मैंने याद रख लिया।" if hi else "Got it — I'll remember that."
            return result
        if tool == "calculate":
            answer = result.split("=")[-1].strip()
            return f"उत्तर {answer} है।" if hi else f"That's {answer}."
        if tool == "play_youtube":
            return "YouTube पर चला रहा हूँ।" if hi else result
        return result

    # ---- maintenance ------------------------------------------------------------
    def summarize_old(self) -> int:
        def summarize(transcript: str) -> str:
            prompt = ("Summarize this past conversation between a user and JARVIS in 2-4 short bullet points. "
                      "Keep personal facts, decisions and to-dos. Skip small talk.\n\n" + transcript)
            return _THINK.sub("", self.provider.complete(prompt, GenerationOptions(0.2, 300, 120))).strip()

        return self.memory.summarize_old_conversations(summarize)


def format_args(args) -> str:
    return args if isinstance(args, str) else json.dumps(args, ensure_ascii=False)
