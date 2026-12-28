"""Everything Yamper says or beeps: synthesis, cache, volume and playback."""

from __future__ import annotations

import hashlib
import subprocess
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from . import config, sounds
from .dsp import Clip, decode, encode_wav, normalise, volume_gain
from .errors import ServiceError
from .providers import speech_model
from .state import state_dir, write_atomic

if TYPE_CHECKING:
    from .hardware import Speaker
    from .providers import AI
    from .settings import Settings

MEMORY_CLIPS = 16
MEMORY_SECONDS = 8.0
DISK_BYTES = 16 * 1024 * 1024


class Voice:
    def __init__(self, ai: AI, speaker: Speaker, settings: Settings, cache_dir: Path | None = None):
        self.ai = ai
        self.speaker = speaker
        self.settings = settings
        self.cache_dir = cache_dir or state_dir() / "cache" / "speech"
        self.on_level: Callable[[float], None] | None = None
        self.saying = ""  # the words that sound right now, for the website
        self.silent = False  # someone types and wants to read the answer
        self._memory: OrderedDict[str, Clip] = OrderedDict()
        self._lock = threading.Lock()  # one sound at a time
        self._memory_lock = threading.Lock()

    # --- Synthesis ---

    def _key(self, text: str, feeling: str = "") -> str:
        parts = (
            config.TTS_PROVIDER,
            config.TTS_MODEL or speech_model(config.TTS_PROVIDER, self.settings.tts_voice),
            self.settings.tts_voice,
            f"{self.settings.speech_rate:.2f}",
            feeling,
            text,
        )
        return hashlib.sha256("\0".join(parts).encode("utf-8")).hexdigest()[:32]

    def synthesize(self, text: str, *, common: bool = False, feeling: str = "") -> Clip:
        """Turn text into sound. Raises ServiceError.

        ``common`` is for Yamper's own fixed sentences. Only those are kept on disk, so
        the cache never contains anything from a conversation.
        """
        key = self._key(text, feeling)
        with self._memory_lock:
            if key in self._memory:
                self._memory.move_to_end(key)
                return self._memory[key]
        path = self.cache_dir / f"{key}.wav"
        if common and path.is_file():
            try:
                clip = decode(path.read_bytes())
                path.touch()
                self._keep(key, clip)
                return clip
            except (OSError, ValueError, EOFError):
                path.unlink(missing_ok=True)

        settings = self.settings
        clip = normalise(self.ai.speak(text, settings.tts_voice, settings.speech_rate, feeling))
        if not clip.stand_in:
            self._keep(key, clip)
            if common:
                self._store(path, clip)
        return clip

    def is_cached(self, text: str) -> bool:
        key = self._key(text)
        return key in self._memory or (self.cache_dir / f"{key}.wav").is_file()

    def _keep(self, key: str, clip: Clip) -> None:
        if clip.seconds > MEMORY_SECONDS:
            return
        with self._memory_lock:
            self._memory[key] = clip
            while len(self._memory) > MEMORY_CLIPS:
                self._memory.popitem(last=False)

    def _store(self, path: Path, clip: Clip) -> None:
        try:
            write_atomic(path, encode_wav(clip.samples, clip.rate))
            files = sorted(self.cache_dir.glob("*.wav"), key=lambda f: f.stat().st_mtime)
            size = sum(file.stat().st_size for file in files)
            for file in files[:-1]:
                if size <= DISK_BYTES:
                    break
                size -= file.stat().st_size
                file.unlink(missing_ok=True)
        except OSError as exc:
            print(f"speech cache: {exc.strerror}")

    def drop_memory(self) -> None:
        with self._memory_lock:
            self._memory.clear()

    def clear_cache(self) -> None:
        self.drop_memory()
        for file in self.cache_dir.glob("*.wav"):
            file.unlink(missing_ok=True)

    # --- Playback ---

    def _gain(self) -> float:
        return 0.0 if self.settings.muted or self.silent else volume_gain(self.settings.volume)

    def play(self, clip: Clip, cancel: threading.Event | None = None, text: str = "") -> bool:
        """Play a clip. Returns False when the speaker failed; cancelling is not a failure."""
        if self._gain() == 0.0:
            return True
        cancel = cancel or threading.Event()
        with self._lock:
            if cancel.is_set():
                return True
            self.saying = text
            try:
                return self.speaker.play(clip, self._gain, cancel, self.on_level)
            finally:
                self.saying = ""

    def say(
        self,
        text: str,
        *,
        common: bool = False,
        quick: bool = False,
        cancel: threading.Event | None = None,
    ) -> bool:
        """Say one of Yamper's own lines. Failing to speak never raises.

        ``quick`` is for the dial: use the cache, or else the voice on the robot itself. It
        does not wait for the internet, so it also works without it.
        """
        if self._gain() == 0.0 or (cancel and cancel.is_set()):
            return True
        try:
            clip = None
            offline = getattr(self.ai, "speak_offline", None)
            if quick and offline and not self.is_cached(text):
                try:
                    clip = normalise(offline(text, self.settings.speech_rate))
                except (ServiceError, OSError, subprocess.SubprocessError):
                    pass  # no such voice here; the normal way may still work
            if clip is None:
                clip = self.synthesize(text, common=common)
        except ServiceError:
            return False
        return self.play(clip, cancel, text)

    def chirp(self, name: str) -> None:
        """A small sound for something someone does right now. Skipped while Yamper talks."""
        if not self._lock.locked():
            threading.Thread(target=self.effect, args=(name,), daemon=True).start()

    def effect(self, name: str, cancel: threading.Event | None = None) -> bool:
        # Without sound effects a timer must still ring; only mute silences it.
        if not (self.settings.sounds or name == "timer") or self._gain() == 0.0:
            return True
        return self.play(sounds.render(name), cancel)

    def release(self) -> None:
        """Give the sound card back between conversations."""
        with self._lock:
            self.speaker.release()

    def prepare(self, lines: list[str], pause: float = 1.0) -> None:
        """Fetch fixed lines while there is internet, so they also work without it."""
        for line in lines:
            if self.is_cached(line):
                continue
            try:
                self.synthesize(line, common=True)
            except ServiceError:
                return
            time.sleep(pause)
