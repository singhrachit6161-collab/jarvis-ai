"""Registers every built-in tool with its risk level and permission category."""

from __future__ import annotations

import datetime as dt

from core.tool_registry import Risk, Tool, ToolRegistry


def _obj(props: dict, required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": props, "required": required or []}


S = lambda desc, **kw: {"type": "string", "description": desc, **kw}  # noqa: E731
I = lambda desc, **kw: {"type": "integer", "description": desc, **kw}  # noqa: E731


def build_registry(*, settings, memory, weather, search, monitor, launcher, files, keyboard, system, browser) -> ToolRegistry:
    reg = ToolRegistry()
    add = reg.register

    # ---- information (safe) -----------------------------------------------
    def now() -> str:
        t = dt.datetime.now()
        return f"[Live clock] {t.strftime('%A, %d %B %Y, %I:%M %p')}"

    add(Tool("get_datetime", "Get the current local date and time.", _obj({}), now))
    add(Tool("get_weather", "Get live current weather and 3-day forecast for a city (Open-Meteo).",
             _obj({"city": S("City name, e.g. 'Mumbai'. Omit for the user's home city.", maxLength=100)}),
             lambda city="": weather.describe(city or settings.general.city, settings.general.units)))
    add(Tool("web_search", "Search the internet for current information. Use for anything recent or that you are unsure of.",
             _obj({"query": S("Search query", maxLength=300), "max_results": I("1-8", minimum=1, maximum=8)}, ["query"]),
             lambda query, max_results=5: search.describe(query, max_results)))
    add(Tool("news_search", "Search recent news headlines.",
             _obj({"query": S("News topic", maxLength=300)}, ["query"]),
             lambda query: search.describe(query, 6, news=True)))
    add(Tool("system_status", "Get live CPU, RAM, disk, battery usage and top memory-using apps.", _obj({}),
             monitor.describe))
    add(Tool("network_info", "Get hostname and local IP addresses.", _obj({}),
             lambda: f"[Live] {monitor.network_info()}"))

    def calc(expression: str) -> str:
        from core.calculator import CalcError, describe
        try:
            return describe(expression)
        except CalcError as e:
            from core.tool_registry import ToolError
            raise ToolError(str(e)) from e

    add(Tool("calculate", "Exact arithmetic. ALWAYS use this for any calculation instead of doing math yourself.",
             _obj({"expression": S("Arithmetic using numbers, + - * / % ** ( ) and sqrt(), e.g. '17*23'", maxLength=200)},
                  ["expression"]), calc))

    # ---- memory -------------------------------------------------------------
    add(Tool("remember", "Save a fact, note or preference the user explicitly asks you to remember. Never save secrets.",
             _obj({"content": S("What to remember, as a complete sentence", maxLength=1000),
                   "kind": S("Type of memory", enum=["fact", "note", "preference"])}, ["content"]),
             lambda content, kind="fact": memory.remember(content, kind)[1]))
    add(Tool("recall", "Search saved memories and past conversation summaries.",
             _obj({"query": S("What to look for", maxLength=300)}, ["query"]),
             lambda query: "\n".join(f"- ({m['kind']}) {m['content']}" for m in memory.recall(query, 6))
             or "No matching memories."))

    # ---- launching (low risk, visible, reversible) -----------------------------
    add(Tool("open_app", "Open an approved application, e.g. chrome, notepad, calculator, vscode, spotify, settings.",
             _obj({"name": S("Application name", maxLength=60)}, ["name"]), launcher.open_app,
             risk=Risk.LOW, category="automation", describe_action=lambda a: f"Open {a['name']}"))
    add(Tool("open_website", "Open a website in the default browser (name like 'youtube' or a URL).",
             _obj({"url": S("Website name or http(s) URL", maxLength=500)}, ["url"]), launcher.open_website,
             risk=Risk.LOW, category="automation", describe_action=lambda a: f"Open {a['url']}"))
    add(Tool("youtube_search", "Open YouTube search results for a query in the browser.",
             _obj({"query": S("What to search on YouTube", maxLength=200)}, ["query"]), launcher.youtube_search,
             risk=Risk.LOW, category="automation"))
    add(Tool("google_search_in_browser", "Open Google search results in the browser for the user to see.",
             _obj({"query": S("Search query", maxLength=300)}, ["query"]), launcher.google_search,
             risk=Risk.LOW, category="automation"))
    add(Tool("open_folder", "Open a folder: documents, downloads, desktop, pictures, music, videos, or an allowed path.",
             _obj({"folder": S("Folder name or path", maxLength=400)}, ["folder"]), launcher.open_folder,
             risk=Risk.LOW, category="automation"))

    # ---- files -------------------------------------------------------------------
    add(Tool("search_files", "Find files by name inside the user's allowed folders.",
             _obj({"pattern": S("File name or wildcard, e.g. 'report' or '*.pdf'", maxLength=200),
                   "folder": S("Optional folder to search in", maxLength=400)}, ["pattern"]),
             files.describe_search, category="files"))
    add(Tool("read_text_file", "Read a text file (txt, md, csv, code…) inside the allowed folders.",
             _obj({"path": S("Full file path", maxLength=500)}, ["path"]), files.read_text, category="files"))
    add(Tool("delete_file", "Move a file to the Recycle Bin. Only when the user clearly asks to delete it.",
             _obj({"path": S("Full file path", maxLength=500)}, ["path"]), files.delete,
             risk=Risk.DANGEROUS, category="files", describe_action=lambda a: f"Move to Recycle Bin: {a['path']}"))

    # ---- keyboard / mouse (always confirmed) -----------------------------------
    add(Tool("type_text", "Type text into the currently focused window.",
             _obj({"text": S("Text to type", maxLength=2000)}, ["text"]), keyboard.type_text,
             risk=Risk.CONFIRM, category="keyboard",
             describe_action=lambda a: f"Type into the active window: “{a['text'][:120]}”"))
    add(Tool("press_shortcut", "Press an approved keyboard shortcut such as copy, paste, save, new tab, switch window, play pause.",
             _obj({"action": S("Shortcut name", maxLength=40)}, ["action"]), keyboard.press_hotkey,
             risk=Risk.CONFIRM, category="keyboard", describe_action=lambda a: f"Press shortcut: {a['action']}"))
    add(Tool("mouse_click", "Click the mouse at screen coordinates.",
             _obj({"x": I("X pixel", minimum=0, maximum=20000), "y": I("Y pixel", minimum=0, maximum=20000),
                   "button": S("Mouse button", enum=["left", "right"]), "double": {"type": "boolean"}}, ["x", "y"]),
             keyboard.click, risk=Risk.CONFIRM, category="keyboard",
             describe_action=lambda a: f"Click {a.get('button', 'left')} at ({a['x']}, {a['y']})"))
    add(Tool("scroll", "Scroll the active window (positive = up, negative = down).",
             _obj({"amount": I("Scroll clicks", minimum=-50, maximum=50)}, ["amount"]), keyboard.scroll,
             risk=Risk.CONFIRM, category="keyboard"))
    add(Tool("take_screenshot", "Save a screenshot of the screen to JARVIS's screenshots folder.", _obj({}),
             keyboard.screenshot, risk=Risk.LOW, category="automation"))

    def look(question: str = "") -> str:
        from core.tool_registry import ToolError
        from services.screen_vision import ScreenVision, VisionError
        try:
            return ScreenVision(settings.ai).ask(question)
        except VisionError as e:
            raise ToolError(str(e)) from e

    add(Tool("look_at_screen", "Look at the user's screen and answer a question about it (read an error, summarize "
             "a page, say which app is open). Analysed by a local model; asks the user first.",
             _obj({"question": S("What to find out about the screen", maxLength=500)}),
             look, risk=Risk.CONFIRM, category="automation",
             describe_action=lambda a: "Let JARVIS look at your screen" + (f": {a['question']}" if a.get("question") else "")))

    # ---- system ------------------------------------------------------------------
    add(Tool("set_volume", "Change system volume.",
             _obj({"action": S("up, down or mute", enum=["up", "down", "mute"]), "steps": I("1-25", minimum=1, maximum=25)},
                  ["action"]), system.volume, risk=Risk.LOW, category="system"))
    add(Tool("set_brightness", "Set screen brightness percentage (laptops / supported monitors).",
             _obj({"level": I("0-100", minimum=0, maximum=100)}, ["level"]), system.brightness,
             risk=Risk.LOW, category="system"))
    add(Tool("power_action", "Lock, sleep, shut down, restart, or cancel a pending shutdown.",
             _obj({"action": S("Power action", enum=["lock", "sleep", "shutdown", "restart", "cancel"])}, ["action"]),
             system.power, risk=Risk.DANGEROUS, category="system",
             describe_action=lambda a: f"Power: {a['action']} the computer"))

    # ---- browser automation ----------------------------------------------------------
    add(Tool("read_webpage", "Open a web page in a hidden browser and return its text (for summarizing a page).",
             _obj({"url": S("http(s) URL", maxLength=500)}, ["url"]), browser.read_page,
             risk=Risk.LOW, category="browser"))
    add(Tool("play_youtube", "Search YouTube and play the first matching video in a browser window.",
             _obj({"query": S("Song or video to play", maxLength=200)}, ["query"]), browser.play_youtube,
             risk=Risk.CONFIRM, category="browser", describe_action=lambda a: f"Play on YouTube: {a['query']}"))
    return reg
