"""Voice engine: faster-whisper speech recognition, Piper speech synthesis (separate English and Hindi
voices chosen by detected language), openWakeWord "Hey JARVIS", push-to-talk and interruption.

Models are never downloaded silently: Whisper and Piper files are fetched by the explicit
`install_models` step (scripts/install_models.bat), which states the disk space needed.
"""

from __future__ import annotations

import logging
import re
import threading
from collections.abc import Callable
from pathlib import Path

import numpy as np

from core.language import detect_language
from voice.audio import RATE, AudioUnavailable, Player, record_utterance

log = logging.getLogger("jarvis.voice")


class VoiceError(Exception):
    pass


def _clean_for_speech(text: str) -> str:
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"[*_#`>|]", "", text)
    return re.sub(r"\s+", " ", text).strip()


class VoiceEngine:
    def __init__(self, settings, models_dir: Path) -> None:
        self.s = settings              # VoiceSettings (live)
        self.models_dir = Path(models_dir)
        self._whisper = None
        self._whisper_lock = threading.Lock()
        self._voices: dict[str, object] = {}
        self._player = Player()
        self._listen_cancel = threading.Event()
        self._wake_thread: threading.Thread | None = None
        self._wake_stop = threading.Event()
        self.level = 0.0               # current mic / speech level 0..1, for the UI waveform

    # ---------------- status ----------------
    def piper_path(self, voice: str) -> Path:
        return self.models_dir / "piper" / f"{voice}.onnx"

    def status(self) -> dict:
        try:
            from voice.audio import list_devices
            devices = list_devices()
            audio_ok = True
        except AudioUnavailable as e:
            devices, audio_ok = {"error": str(e)}, False
        return {
            "audio": audio_ok,
            "devices": devices,
            "whisper_model": self.s.whisper_model,
            "piper_en": self.piper_path(self.s.piper_voice_en).exists(),
            "piper_hi": self.piper_path(self.s.piper_voice_hi).exists(),
            "wake_word": self._wake_thread is not None and self._wake_thread.is_alive(),
        }

    # ---------------- speech recognition ----------------
    def _model(self):
        with self._whisper_lock:
            if self._whisper is None:
                try:
                    from faster_whisper import WhisperModel
                except ImportError as e:
                    raise VoiceError("faster-whisper is not installed.") from e
                device = self.s.whisper_device if self.s.whisper_device in ("cpu", "cuda") else "auto"
                compute = "int8" if device != "cuda" else "float16"
                root = self.models_dir / "whisper"
                try:
                    # local_files_only: models come from the explicit install step, never a silent download
                    self._whisper = WhisperModel(self.s.whisper_model, device=device, compute_type=compute,
                                                 download_root=str(root), local_files_only=True)
                except Exception as e:  # noqa: BLE001
                    raise VoiceError(f"Speech model '{self.s.whisper_model}' is not installed. "
                                     f"Run install_models.bat (details: {e})") from e
            return self._whisper

    def transcribe(self, audio: np.ndarray, language: str = "auto") -> tuple[str, str]:
        model = self._model()
        lang = language if language in ("en", "hi") else None
        segments, info = model.transcribe(audio, language=lang, beam_size=1, vad_filter=True,
                                          initial_prompt="Hey JARVIS. Hindi, English aur Hinglish.")
        text = " ".join(s.text.strip() for s in segments).strip()
        detected = info.language if info.language in ("en", "hi") else detect_language(text)
        # Hinglish written in Latin script is reported as English by Whisper; refine from the words.
        if detected == "en" and detect_language(text) == "hi":
            detected = "hi"
        return text, detected

    def listen_once(self, language: str = "auto") -> tuple[str, str]:
        """Push-to-talk: record one utterance and transcribe it."""
        self._player.stop()            # user speaking interrupts JARVIS
        self._listen_cancel.clear()
        try:
            audio = record_utterance(device=self.s.input_device, vad_threshold=self.s.vad_threshold,
                                     silence_seconds=self.s.silence_seconds, max_seconds=self.s.max_utterance_seconds,
                                     cancel=self._listen_cancel, on_level=self._set_level)
        except AudioUnavailable as e:
            raise VoiceError(str(e)) from e
        finally:
            self._set_level(0)
        if audio is None:
            return "", language
        return self.transcribe(audio, language)

    def cancel_listen(self) -> None:
        self._listen_cancel.set()

    # ---------------- speech synthesis ----------------
    def _voice(self, lang: str):
        name = self.s.piper_voice_hi if lang == "hi" else self.s.piper_voice_en
        if name not in self._voices:
            path = self.piper_path(name)
            if not path.exists():
                raise VoiceError(f"Voice '{name}' is not installed. Run install_models.bat.")
            from piper_tts import PiperVoice
            self._voices[name] = PiperVoice.load(path)
        return self._voices[name]

    def synthesize(self, text: str, lang: str | None = None) -> tuple[np.ndarray, int]:
        text = _clean_for_speech(text)
        if not text:
            return np.zeros(0, dtype=np.float32), 22050
        lang = lang if lang in ("en", "hi") else detect_language(text)
        # Devanagari must go to the Hindi voice; the English voice cannot read it.
        if re.search(r"[ऀ-ॿ]", text):
            lang = "hi"
        voice = self._voice(lang)
        from piper_tts import SynthesisConfig
        speed = max(0.5, min(2.0, float(self.s.speed or 1.0)))
        cfg = SynthesisConfig(length_scale=1.0 / speed)
        chunks = [c.audio_float_array for c in voice.synthesize(text, syn_config=cfg)]
        rate = voice.config.sample_rate
        return (np.concatenate(chunks) if chunks else np.zeros(0, dtype=np.float32)), rate

    def speak(self, text: str, lang: str | None = None) -> bool:
        """Blocks until finished or interrupted. Returns False if interrupted."""
        audio, rate = self.synthesize(text, lang)
        if audio.size == 0:
            return True
        try:
            return self._player.play(audio, rate, device=self.s.output_device, volume=self.s.volume, on_level=self._set_level)
        except AudioUnavailable as e:
            raise VoiceError(str(e)) from e

    def stop_speaking(self) -> None:
        self._player.stop()

    @property
    def speaking(self) -> bool:
        return self._player.playing

    # ---------------- wake word ----------------
    def start_wake_word(self, on_wake: Callable[[], None]) -> None:
        if self._wake_thread and self._wake_thread.is_alive():
            return
        self._wake_stop.clear()
        self._wake_thread = threading.Thread(target=self._wake_loop, args=(on_wake,), name="wake-word", daemon=True)
        self._wake_thread.start()

    def stop_wake_word(self) -> None:
        self._wake_stop.set()

    def _wake_loop(self, on_wake: Callable[[], None]) -> None:
        try:
            import openwakeword
            from openwakeword.model import Model
            import sounddevice as sd
        except Exception as e:  # noqa: BLE001
            log.warning("Wake word unavailable: %s", e)
            return
        import os
        model_file = os.path.join(os.path.dirname(openwakeword.__file__), "resources", "models", "hey_jarvis_v0.1.onnx")
        try:
            model = Model(wakeword_model_paths=[model_file])
        except TypeError:  # newer openWakeWord API
            model = Model(wakeword_models=[model_file], inference_framework="onnx")
        threshold = float(self.s.wake_threshold or 0.5)
        frame = 1280  # 80 ms at 16 kHz
        try:
            with sd.InputStream(samplerate=RATE, channels=1, dtype="int16", blocksize=frame,
                                device=None if self.s.input_device in (None, "", "default") else self.s.input_device) as stream:
                while not self._wake_stop.is_set():
                    data, _ = stream.read(frame)
                    if self._player.playing:       # don't wake on our own voice
                        continue
                    scores = model.predict(data[:, 0])
                    if max(scores.values(), default=0) >= threshold:
                        model.reset()
                        log.info("Wake word detected")
                        on_wake()
        except Exception as e:  # noqa: BLE001
            log.warning("Wake-word loop stopped: %s", e)

    def _set_level(self, v: float) -> None:
        self.level = v
