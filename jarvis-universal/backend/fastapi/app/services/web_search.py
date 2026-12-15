"""Internet search: DuckDuckGo (free) with optional Tavily (needs TAVILY_API_KEY)."""

from __future__ import annotations

import logging
from typing import Any

import httpx

import os


def secret(name: str) -> str | None:
    return os.environ.get(name) or None

log = logging.getLogger(__name__)


class SearchError(Exception):
    pass


class WebSearch:
    def __init__(self, provider: str = "duckduckgo", timeout: float = 15.0) -> None:
        self.provider = provider
        self.timeout = timeout

    def search(self, query: str, max_results: int = 5, news: bool = False) -> list[dict[str, Any]]:
        query = query.strip()
        if not query:
            raise SearchError("Empty search query.")
        if self.provider == "tavily" and secret("TAVILY_API_KEY"):
            try:
                return self._tavily(query, max_results, news)
            except Exception as exc:
                log.warning("Tavily failed (%s); falling back to DuckDuckGo", exc)
        return self._ddg(query, max_results, news)

    def _ddg(self, query: str, n: int, news: bool) -> list[dict[str, Any]]:
        try:
            from ddgs import DDGS
        except ImportError:  # older package name
            try:
                from duckduckgo_search import DDGS  # type: ignore
            except ImportError:
                raise SearchError("Search package not installed (pip install ddgs).") from None
        try:
            with DDGS(timeout=int(self.timeout)) as ddgs:
                rows = list(ddgs.news(query, max_results=n) if news else ddgs.text(query, max_results=n))
        except Exception as exc:
            raise SearchError(f"Search failed: {exc.__class__.__name__}. Check your internet connection.") from None
        return [
            {
                "title": r.get("title", ""),
                "url": r.get("href") or r.get("url", ""),
                "snippet": r.get("body", ""),
                "date": r.get("date", ""),
                "source": r.get("source", ""),
            }
            for r in rows
        ]

    def _tavily(self, query: str, n: int, news: bool) -> list[dict[str, Any]]:
        r = httpx.post(
            "https://api.tavily.com/search",
            json={"query": query, "max_results": n, "topic": "news" if news else "general"},
            headers={"Authorization": f"Bearer {secret('TAVILY_API_KEY')}"},
            timeout=self.timeout,
        )
        r.raise_for_status()
        return [
            {"title": x.get("title", ""), "url": x.get("url", ""), "snippet": x.get("content", ""), "date": "", "source": "tavily"}
            for x in r.json().get("results", [])
        ]

    def describe(self, query: str, max_results: int = 5, news: bool = False) -> str:
        rows = self.search(query, max_results, news)
        if not rows:
            return f"[Live web search] No results for '{query}'."
        lines = [f"[Live web search results for '{query}' — cite these, they are current]"]
        for i, r in enumerate(rows, 1):
            date = f" ({r['date'][:10]})" if r.get("date") else ""
            lines.append(f"{i}. {r['title']}{date} — {r['snippet'][:300]} <{r['url']}>")
        return "\n".join(lines)
