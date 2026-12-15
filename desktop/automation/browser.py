"""Browser automation with Playwright.

All Playwright calls run on one dedicated thread (Playwright's sync API is not
thread-safe). On Windows the installed Microsoft Edge is used, so no extra
browser download is needed; elsewhere Playwright's Chromium is used.
"""

from __future__ import annotations

import concurrent.futures as cf
import logging
import re
import sys
from urllib.parse import quote_plus, urlparse

from core.tool_registry import ToolError

log = logging.getLogger(__name__)
IS_WINDOWS = sys.platform.startswith("win")


class BrowserAutomation:
    def __init__(self) -> None:
        self._pool = cf.ThreadPoolExecutor(max_workers=1, thread_name_prefix="playwright")
        self._pw = None
        self._headless = None
        self._visible = None   # (browser, context) kept open so the user can keep using it

    # ---- internals (run on the playwright thread) ------------------------
    def _launch(self, headless: bool):
        from playwright.sync_api import sync_playwright

        if self._pw is None:
            self._pw = sync_playwright().start()
        kwargs = {"headless": headless}
        for channel in (["msedge", "chrome"] if IS_WINDOWS else []) + [None]:
            try:
                return self._pw.chromium.launch(channel=channel, **kwargs) if channel else self._pw.chromium.launch(**kwargs)
            except Exception as exc:
                log.info("Browser channel %s unavailable: %s", channel, exc)
        raise ToolError("No browser available for automation. Run: python -m playwright install chromium")

    def _read(self, url: str, max_chars: int) -> str:
        if self._headless is None:
            self._headless = self._launch(headless=True)
        page = self._headless.new_page()
        try:
            page.goto(url, timeout=25000, wait_until="domcontentloaded")
            page.wait_for_timeout(800)
            title = page.title()
            text = page.inner_text("body")
        finally:
            page.close()
        text = re.sub(r"\n{3,}", "\n\n", text).strip()
        return f"[Live page content] {title} <{url}>\n{text[:max_chars]}"

    def _play_youtube(self, query: str) -> str:
        if self._visible is None:
            browser = self._launch(headless=False)
            self._visible = (browser, browser.new_context(no_viewport=True))
        page = self._visible[1].new_page()
        page.goto("https://www.youtube.com/results?search_query=" + quote_plus(query), timeout=30000)
        link = page.locator("a#video-title").first
        link.wait_for(timeout=15000)
        title = link.get_attribute("title") or query
        link.click()
        return f"Playing '{title}' on YouTube."

    def _close(self) -> None:
        for obj in (self._headless, self._visible[0] if self._visible else None):
            try:
                obj and obj.close()
            except Exception:
                pass
        if self._pw:
            try:
                self._pw.stop()
            except Exception:
                pass
        self._pw = self._headless = self._visible = None

    # ---- public API (any thread) -----------------------------------------
    def read_page(self, url: str, max_chars: int = 6000) -> str:
        if not re.match(r"^https?://", url):
            url = "https://" + url
        if urlparse(url).scheme not in ("http", "https"):
            raise ToolError("Only http(s) pages can be read.")
        return self._submit(self._read, url, max_chars)

    def play_youtube(self, query: str) -> str:
        return self._submit(self._play_youtube, query)

    def _submit(self, fn, *args, timeout: float = 60):
        try:
            return self._pool.submit(fn, *args).result(timeout=timeout)
        except ToolError:
            raise
        except ImportError:
            raise ToolError("Playwright is not installed (pip install playwright).") from None
        except cf.TimeoutError:
            raise ToolError("The browser took too long to respond.") from None
        except Exception as exc:
            raise ToolError(f"Browser automation failed: {str(exc).splitlines()[0][:200]}") from None

    def shutdown(self) -> None:
        try:
            self._pool.submit(self._close).result(timeout=10)
        except Exception:
            pass
        self._pool.shutdown(wait=False)
