"""Screenshot-based understanding: "what's on my screen?", "read this error", "summarize this page".

The screenshot is analysed by a LOCAL vision model through Ollama (default: the chat model if it supports
vision, e.g. qwen3.5, or settings.ai.vision_model such as qwen2.5vl:3b / gemma3:4b). The image never leaves
the PC, is not saved, and every capture asks for permission first (tool risk = CONFIRM).
"""

from __future__ import annotations

import base64
import io
import logging

import httpx

log = logging.getLogger("jarvis.vision")
MAX_SIDE = 1280


class VisionError(Exception):
    pass


def capture() -> bytes:
    """Grab the whole screen as a JPEG (downscaled). Works on Windows, macOS and Linux/X11."""
    try:
        from PIL import ImageGrab
        img = ImageGrab.grab(all_screens=True) if hasattr(ImageGrab, "grab") else None
    except Exception as e:  # noqa: BLE001 - no display / Wayland without portal
        raise VisionError(f"Could not capture the screen: {e}") from e
    if img is None:
        raise VisionError("Screen capture is not available on this system.")
    img = img.convert("RGB")
    scale = MAX_SIDE / max(img.size)
    if scale < 1:
        img = img.resize((int(img.width * scale), int(img.height * scale)))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=80)
    return buf.getvalue()


class ScreenVision:
    def __init__(self, ai_settings) -> None:
        self.ai = ai_settings

    @property
    def model(self) -> str:
        return getattr(self.ai, "vision_model", "") or self.ai.model

    def ask(self, question: str, image: bytes | None = None) -> str:
        image = image if image is not None else capture()
        prompt = (question.strip() or "Describe what is on the screen.") + (
            "\nAnswer briefly and concretely. Mention the app or website you see. "
            "If there is an error message, quote it and suggest a fix. Do not read out passwords or personal numbers.")
        payload = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt, "images": [base64.b64encode(image).decode()]}],
            "stream": False,
            "think": False,
            "options": {"temperature": 0.2, "num_predict": 400},
        }
        try:
            r = httpx.post(f"{self.ai.ollama_host.rstrip('/')}/api/chat", json=payload, timeout=self.ai.request_timeout)
        except httpx.HTTPError as e:
            raise VisionError(f"Ollama is not reachable: {e}") from e
        if r.status_code >= 400:
            detail = r.text[:200]
            if "image" in detail.lower() or "vision" in detail.lower() or r.status_code == 500:
                raise VisionError(f"The model '{self.model}' cannot read images. Install a vision model, e.g. "
                                  f"'ollama pull qwen2.5vl:3b', and set it as the vision model in Settings. ({detail})")
            raise VisionError(f"Vision request failed ({r.status_code}): {detail}")
        text = (r.json().get("message") or {}).get("content", "").strip()
        if "</think>" in text:
            text = text.split("</think>", 1)[1].strip()
        return f"[Screen, analysed locally] {text}" if text else "I couldn't make out anything on the screen."
