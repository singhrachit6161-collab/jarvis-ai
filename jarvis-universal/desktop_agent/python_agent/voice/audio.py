"""Microphone capture with energy-based voice activity detection, and interruptible playback.

All functions block the calling (worker) thread only; callers run them off the UI / event loop.
"""

from __future__ import annotations

import logging
import queue
import threading
import time

import numpy as np

log = logging.getLogger("jarvis.audio")
RATE = 16000
BLOCK = 480  # 30 ms


class AudioUnavailable(Exception):
    pass


def _sd():
    try:
        import sounddevice as sd
        return sd
    except OSError as e:  # PortAudio missing
        raise AudioUnavailable(f"Audio system unavailable: {e}") from e


def list_devices() -> dict[str, list[dict]]:
    sd = _sd()
    ins, outs = [], []
    for i, d in enumerate(sd.query_devices()):
        if d["max_input_channels"] > 0:
            ins.append({"index": i, "name": d["name"]})
        if d["max_output_channels"] > 0:
            outs.append({"index": i, "name": d["name"]})
    return {"input": ins, "output": outs}


def _device(value) -> int | str | None:
    if value in (None, "", "default"):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return str(value)


def record_utterance(*, device=None, vad_threshold: float = 0.012, silence_seconds: float = 0.9,
                     max_seconds: float = 15.0, start_timeout: float = 6.0, cancel: threading.Event | None = None,
                     on_level=None) -> np.ndarray | None:
    """Record until the speaker pauses. Returns float32 mono 16 kHz audio, or None if nobody spoke."""
    sd = _sd()
    q: queue.Queue[np.ndarray] = queue.Queue()

    def cb(indata, frames, t, status):  # noqa: ARG001
        q.put(indata[:, 0].copy())

    chunks: list[np.ndarray] = []
    pre_roll: list[np.ndarray] = []
    started = False
    silence = 0.0
    t0 = time.time()
    # adaptive noise floor: the threshold is at least vad_threshold and above ambient noise
    noise = vad_threshold / 2
    try:
        stream = sd.InputStream(samplerate=RATE, channels=1, dtype="float32", blocksize=BLOCK, device=_device(device), callback=cb)
    except Exception as e:  # noqa: BLE001
        raise AudioUnavailable(f"Cannot open microphone: {e}") from e
    with stream:
        while True:
            if cancel is not None and cancel.is_set():
                return None
            if time.time() - t0 > start_timeout + max_seconds + 2:   # stalled device: give up
                break
            try:
                block = q.get(timeout=0.5)
            except queue.Empty:
                if not started and time.time() - t0 > start_timeout:
                    return None
                continue
            rms = float(np.sqrt(np.mean(block ** 2)) + 1e-9)
            if on_level:
                on_level(min(1.0, rms * 12))
            threshold = max(vad_threshold, noise * 2.5)
            if not started:
                noise = 0.95 * noise + 0.05 * rms
                pre_roll.append(block)
                pre_roll = pre_roll[-10:]          # keep 300 ms before speech starts
                if rms > threshold:
                    started = True
                    chunks.extend(pre_roll)
                elif time.time() - t0 > start_timeout:
                    return None
                continue
            chunks.append(block)
            silence = silence + BLOCK / RATE if rms < threshold else 0.0
            if silence >= silence_seconds or len(chunks) * BLOCK / RATE >= max_seconds:
                break
    audio = np.concatenate(chunks) if chunks else np.zeros(0, dtype=np.float32)
    return audio if audio.size > RATE * 0.3 else None


class Player:
    """Plays float32 audio; `stop()` interrupts immediately (speech interruption)."""

    def __init__(self) -> None:
        self._stop = threading.Event()
        self.playing = False

    def play(self, audio: np.ndarray, rate: int, *, device=None, volume: float = 1.0, on_level=None) -> bool:
        sd = _sd()
        self._stop.clear()
        data = np.clip(audio.astype(np.float32) * float(volume), -1.0, 1.0)
        block = int(rate * 0.05)
        self.playing = True
        try:
            with sd.OutputStream(samplerate=rate, channels=1, dtype="float32", device=_device(device)) as out:
                for i in range(0, len(data), block):
                    if self._stop.is_set():
                        return False
                    chunk = data[i:i + block]
                    if on_level:
                        on_level(min(1.0, float(np.sqrt(np.mean(chunk ** 2))) * 6))
                    out.write(chunk.reshape(-1, 1))
            return True
        finally:
            self.playing = False
            if on_level:
                on_level(0.0)

    def stop(self) -> None:
        self._stop.set()
