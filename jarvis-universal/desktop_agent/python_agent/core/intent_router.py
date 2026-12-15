"""Fast, deterministic routing for common commands (English, Hindi, Hinglish).

Simple requests ("Chrome kholo", "time kya hai", "RAM kitna use ho raha hai")
are handled instantly without waiting for the language model. Anything not
matched here goes to the AI engine, which can still call the same tools.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from core.calculator import find_expression
from automation.app_launcher import ALIASES, POSIX_APPS, WEBSITES, WINDOWS_APPS, _norm


@dataclass
class Intent:
    tool: str
    args: dict[str, Any] = field(default_factory=dict)
    summarize: bool = False   # True: give the tool result to the AI to phrase an answer


WAKE = re.compile(r"^\s*(hey\s+|hi\s+|ok\s+|okay\s+)?(jarvis|जार्विस)[\s,.!:]*", re.I)

OPEN_PATTERNS = [
    re.compile(r"^(?:please\s+)?(?:open|launch|start|run)\s+(?:the\s+)?(?P<x>.+?)(?:\s+(?:app|application|website|site))?\s*(?:please)?[.!]?$", re.I),
    re.compile(r"^(?P<x>.+?)\s+(?:kholo|khol\s*do|kholiye|khol|open\s*karo|open\s*kar\s*do|chalu\s*karo|chalao|start\s*karo)\s*[.!]?$", re.I),
    re.compile(r"^(?P<x>.+?)\s*(?:खोलो|खोल\s*दो|खोलिए|चालू\s*करो|चलाओ|ओपन\s*करो)\s*[।.!]?$"),
]
PLAY_YT = [
    re.compile(r"^play\s+(?P<q>.+?)\s+on\s+youtube[.!]?$", re.I),
    re.compile(r"^youtube\s+(?:pe|par|पर|पे)\s+(?P<q>.+?)\s+(?:chalao|bajao|lagao|play\s*karo|चलाओ|बजाओ|लगाओ)[.!]?$", re.I),
]
TIME = re.compile(r"\b(what(?:'s| is) the (?:time|date)|time kya|kitne baje|kya time|samay kya|aaj (?:ki )?(?:tarikh|date)|"
                  r"what day is (?:it|today)|what time is it|current time|today'?s date)\b|समय|कितने बजे|टाइम|तारीख", re.I)
WEATHER = re.compile(r"\b(weather|mausam|temperature|forecast|barish|rain today)\b|मौसम|तापमान|बारिश", re.I)
WEATHER_CITY = [
    re.compile(r"\b(?:in|at|for)\s+(?P<c>[a-zA-Z][a-zA-Z .'-]{1,40}?)(?:\s+(?:today|tomorrow|now|right now))?\s*[?.!]?$", re.I),
    re.compile(r"^(?P<c>[a-zA-Z][a-zA-Z .'-]{1,40}?)\s+(?:ka|mein|me)\s+(?:aaj\s+ka\s+)?(?:weather|mausam)", re.I),
]
SYSTEM = re.compile(r"\b(ram|cpu|memory usage|battery|system status|disk space|storage|processor)\b|बैटरी|रैम", re.I)
REMEMBER = [
    re.compile(r"^(?:please\s+)?remember\s+(?:that\s+)?(?P<x>.{3,})$", re.I),
    re.compile(r"^(?P<x>.{3,}?)\s*[,.;-]?\s*(?:please\s+)?remember\s+(?:that|this|it)(?:\s+please)?[.!]?$", re.I),
    re.compile(r"^(?:yaad\s+rakh(?:na|o|iye)|yaad\s+rakh\s+lo)\s*(?:ki\s+)?(?P<x>.{3,})$", re.I),
    re.compile(r"^(?P<x>.{3,}?)\s*,?\s*(?:yaad\s+rakh(?:na|o|iye)|yaad\s+rakh\s+lo)[.!]?$", re.I),
    re.compile(r"^(?:याद\s+रख(?:ना|ो|िए))\s*(?:कि\s+)?(?P<x>.{3,})$"),
    re.compile(r"^(?P<x>.{3,}?)\s*(?:याद\s+रख(?:ना|ो|िए|\s+लो))[।.!]?$"),
]
SEARCH = [
    re.compile(r"^(?:search|google|look up|find)\s+(?:the\s+internet\s+|the\s+web\s+|online\s+)?(?:for\s+|about\s+)?(?P<q>.{2,}?)(?:\s+on\s+(?:the\s+)?(?:internet|web|google))?[.?!]?$", re.I),
    re.compile(r"^(?:internet|google|web)\s+(?:pe|par|par\s+se)\s+(?P<q>.{2,}?)\s+(?:search|dhundo|khojo)\s*(?:karo|kar\s*do)?[.!]?$", re.I),
    re.compile(r"^(?P<q>.{2,}?)\s+(?:search\s+karo|search\s+kar\s+do|dhundo|khojo|google\s+karo)(?:\s+internet\s+(?:pe|par))?[.!]?$", re.I),
    re.compile(r"^(?P<q>.{2,}?)\s+(?:इंटरनेट\s+(?:पर|पे)\s+)?(?:सर्च\s+करो|खोजो|ढूंढो)[।.!]?$"),
]
SCREEN = re.compile(r"\b(what(?:'s| is) on (?:my|the) screen|look at (?:my|the) screen|read (?:my|the) screen|"
                    r"screen (?:pe|par|me|mein) kya (?:hai|dikh raha)|is screen ko (?:dekho|padho))\b|स्क्रीन (?:पर|में) क्या", re.I)
NEWS = re.compile(r"\b(news|headlines|khabar|samachar)\b|ख़बर|खबर|समाचार", re.I)


def strip_wake(text: str) -> str:
    return WAKE.sub("", text, count=1).strip()


def _known_target(x: str) -> str | None:
    key = _norm(x)
    if key in WINDOWS_APPS or key in POSIX_APPS or key in WEBSITES or key in ALIASES.values():
        return key
    return None


def route(text: str, custom_apps: dict[str, str] | None = None) -> Intent | None:
    t = strip_wake(text).strip().rstrip("?").strip()
    if not t or len(t) > 200:
        return None

    for p in PLAY_YT:
        m = p.match(t)
        if m:
            return Intent("play_youtube", {"query": m["q"].strip()})

    for p in OPEN_PATTERNS:
        m = p.match(t)
        if m:
            target = m["x"].strip(" .,!")
            key = _known_target(target)
            if key is None and custom_apps and target.lower() in {k.lower() for k in custom_apps}:
                key = target.lower()
            if key is not None:
                if key in WEBSITES and key not in WINDOWS_APPS and key not in POSIX_APPS:
                    return Intent("open_website", {"url": key})
                return Intent("open_app", {"name": key})
            if re.match(r"^[\w-]+(\.[\w-]+)+(/\S*)?$", target):
                return Intent("open_website", {"url": target})
            folder = target.lower().replace("folder", "").strip()
            if folder in ("documents", "downloads", "desktop", "pictures", "music", "videos", "photos"):
                return Intent("open_folder", {"folder": folder})

    for p in REMEMBER:
        m = p.match(t)
        if m:
            return Intent("remember", {"content": m["x"].strip(" .,!।")})

    if SCREEN.search(t):
        return Intent("look_at_screen", {"question": t})

    expr = find_expression(t)
    if expr is not None:
        return Intent("calculate", {"expression": expr})

    if TIME.search(t) and len(t) < 60:
        return Intent("get_datetime")

    if WEATHER.search(t):
        city = ""
        for p in WEATHER_CITY:
            m = p.search(t)
            if m:
                c = m["c"].strip()
                if c.lower() not in ("today", "aaj", "the", "my city", "here", "general"):
                    city = c
                break
        return Intent("get_weather", {"city": city} if city else {}, summarize=True)

    if SYSTEM.search(t) and len(t) < 90:
        return Intent("system_status", summarize=True)

    for p in SEARCH:
        m = p.match(t)
        if m:
            q = m["q"].strip(" .,!")
            if NEWS.search(q):
                return Intent("news_search", {"query": q}, summarize=True)
            return Intent("web_search", {"query": q}, summarize=True)

    return None
