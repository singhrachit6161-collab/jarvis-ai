"""Very small Hindi / Hinglish / English detector for text."""

from __future__ import annotations

import re

_DEVANAGARI = re.compile(r"[ऀ-ॿ]")
_HINGLISH = {
    "kya", "hai", "hain", "ho", "kaise", "kaisa", "kitna", "kitni", "kitne", "mera", "meri", "mere", "mujhe", "tum",
    "aap", "aapka", "batao", "bataiye", "bata", "kholo", "khol", "karo", "kar", "karna", "chalao", "chala", "band",
    "aaj", "kal", "abhi", "yaad", "rakhna", "rakho", "dikhao", "sunao", "bolo", "nahi", "nahin", "haan", "accha",
    "acha", "theek", "thik", "kaun", "kahan", "kyun", "kab", "wala", "wali", "raha", "rahi", "rahe", "de", "do",
    "dijiye", "ka", "ki", "ke", "ko", "se", "pe", "par", "mein", "main", "hum", "humko", "apna", "apni", "zara",
    "jaldi", "samay", "mausam", "baje", "chahiye", "lagao", "bhai", "yaar", "namaste", "shukriya", "dhanyavaad",
}


def detect_language(text: str) -> str:
    """Return 'hi' for Hindi (Devanagari) or Hinglish, otherwise 'en'."""
    if _DEVANAGARI.search(text):
        return "hi"
    words = re.findall(r"[a-zA-Z]+", text.lower())
    if not words:
        return "en"
    hits = sum(w in _HINGLISH for w in words)
    return "hi" if hits >= 2 or (hits == 1 and len(words) <= 3) else "en"


def is_hinglish(text: str) -> bool:
    return detect_language(text) == "hi" and not _DEVANAGARI.search(text)
