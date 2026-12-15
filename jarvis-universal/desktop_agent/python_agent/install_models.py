"""Explicit, opt-in download of the local voice models. Nothing is downloaded silently by the agent.

  python install_models.py                       # Whisper "small" + English and Hindi Piper voices
  python install_models.py --whisper base        # smaller / faster speech recognition
  python install_models.py --list

Disk space:
  Whisper tiny ~75 MB · base ~145 MB · small ~485 MB · medium ~1.5 GB   (int8 on CPU; GPU optional)
  Piper voice  ~63 MB each (en_GB-alan-medium, hi_IN-pratham-medium)
The chat model is separate: install Ollama, then `ollama pull qwen3:4b` (~2.5 GB) — see docs/INSTALL.md.
"""

from __future__ import annotations

import argparse
import sys
import urllib.request
from pathlib import Path

from app.config import MODELS_DIR, ensure_dirs, load_settings, save_settings

WHISPER_SIZES = {"tiny": 75, "base": 145, "small": 485, "medium": 1500}
PIPER_BASE = "https://huggingface.co/rhasspy/piper-voices/resolve/main"
PIPER_VOICES = {
    "en_GB-alan-medium": "en/en_GB/alan/medium",
    "en_US-lessac-medium": "en/en_US/lessac/medium",
    "hi_IN-pratham-medium": "hi/hi_IN/pratham/medium",
    "hi_IN-priyamvada-medium": "hi/hi_IN/priyamvada/medium",
}


def _download(url: str, dest: Path) -> None:
    tmp = dest.with_suffix(dest.suffix + ".part")
    with urllib.request.urlopen(url, timeout=60) as r, open(tmp, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        while chunk := r.read(1 << 20):
            f.write(chunk)
            done += len(chunk)
            if total:
                print(f"\r  {dest.name}: {done * 100 // total}% of {total // 1_000_000} MB", end="", flush=True)
    tmp.replace(dest)
    print()


def install_piper(voice: str) -> None:
    folder = MODELS_DIR / "piper"
    folder.mkdir(parents=True, exist_ok=True)
    path = PIPER_VOICES.get(voice)
    if not path:
        sys.exit(f"Unknown voice {voice}. Known: {', '.join(PIPER_VOICES)}")
    for ext in (".onnx", ".onnx.json"):
        dest = folder / f"{voice}{ext}"
        if dest.exists():
            print(f"  {dest.name} already installed")
            continue
        _download(f"{PIPER_BASE}/{path}/{voice}{ext}?download=true", dest)


def install_whisper(size: str) -> None:
    from faster_whisper import WhisperModel
    print(f"  Whisper {size} (~{WHISPER_SIZES.get(size, '?')} MB)…")
    WhisperModel(size, device="cpu", compute_type="int8", download_root=str(MODELS_DIR / "whisper"))
    print("  done")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--whisper", default="small", choices=list(WHISPER_SIZES))
    ap.add_argument("--voice-en", default="en_GB-alan-medium", choices=[v for v in PIPER_VOICES if v.startswith("en")])
    ap.add_argument("--voice-hi", default="hi_IN-pratham-medium", choices=[v for v in PIPER_VOICES if v.startswith("hi")])
    ap.add_argument("--list", action="store_true")
    ap.add_argument("-y", "--yes", action="store_true", help="do not ask for confirmation")
    a = ap.parse_args()
    if a.list:
        print(__doc__)
        return
    total = WHISPER_SIZES[a.whisper] + 63 * 2
    print(f"This downloads about {total} MB into {MODELS_DIR}.")
    if not a.yes and input("Continue? [y/N] ").strip().lower() != "y":
        return
    ensure_dirs()
    install_whisper(a.whisper)
    install_piper(a.voice_en)
    install_piper(a.voice_hi)
    s = load_settings()
    s.voice.whisper_model, s.voice.piper_voice_en, s.voice.piper_voice_hi = a.whisper, a.voice_en, a.voice_hi
    save_settings(s)
    print("Voice models installed.")


if __name__ == "__main__":
    main()
