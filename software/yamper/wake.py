"""Listening for the wake word, on the robot itself.

Sound goes from the microphone into a small model in pieces of a tenth of a second and is
then gone. Nothing is stored, sent or turned into text before the wake word was heard.
``robot.py`` decides when the ears may be open: only while charging.

The model is microWakeWord, made for chips far slower than the Pi Zero 2 W. It knows a few
fixed phrases. A model for another phrase goes in the ``wake`` folder of the state
directory, as its ``.json`` and ``.tflite`` file, and is chosen with "custom".
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Any, Protocol

from .hardware import Microphone, MicrophoneError
from .state import state_dir

OFF, CUSTOM = "off", "custom"
PHRASES = {
    "hey jarvis": "hey_jarvis",
    "okay nabu": "okay_nabu",
    "hey mycroft": "hey_mycroft",
    "alexa": "alexa",
}
CHOICES = (OFF, *PHRASES, CUSTOM)
RETRY_SECONDS = 60.0
CLOSE_SECONDS = 3.0


class Detector(Protocol):
    def heard(self, chunk: Any) -> bool: ...


class MicroWakeWordDetector:
    def __init__(self, phrase: str):
        from pymicro_wakeword import MicroWakeWord, MicroWakeWordFeatures, Model

        if phrase == CUSTOM:
            models = sorted((state_dir() / "wake").glob("*.json"))
            if not models:
                raise FileNotFoundError("no custom wake word model in the wake folder")
            self._model = MicroWakeWord.from_config(models[0])
        else:
            self._model = MicroWakeWord.from_builtin(Model(PHRASES[phrase]))
        self._features = MicroWakeWordFeatures()

    def heard(self, chunk: Any) -> bool:
        found = False
        for features in self._features.process_streaming(chunk.tobytes()):
            found = bool(self._model.process_streaming(features)) or found
        return found


class Ears:
    """The microphone in wake word mode, in its own thread."""

    def __init__(
        self,
        microphone: Microphone,
        load: Callable[[str], Detector] = MicroWakeWordDetector,
        monotonic: Callable[[], float] = time.monotonic,
    ):
        self._microphone = microphone
        self._load = load
        self._monotonic = monotonic
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._called = threading.Event()
        self._retry_at = 0.0
        self.problem = ""  # why it does not listen, for the settings page

    @property
    def listening(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    @property
    def ready(self) -> bool:
        """Whether ``open`` would open the microphone now."""
        waiting = self._monotonic() < self._retry_at
        return not (self.listening or self._called.is_set() or waiting)

    def open(self, phrase: str) -> None:
        """Start listening, unless it already does or something just went wrong."""
        if not self.ready:
            return
        self._stop = threading.Event()
        self._thread = threading.Thread(
            target=self._listen, args=(phrase, self._stop), name="ears", daemon=True
        )
        self._thread.start()

    def close(self) -> None:
        """Stop, and wait until the microphone is free for a conversation."""
        self._stop.set()
        if self._thread is not None:
            self._thread.join(CLOSE_SECONDS)
            self._thread = None
        self._called.clear()

    def retry(self) -> None:
        """Another phrase was chosen, so an earlier problem may be gone."""
        self.close()
        self._retry_at = 0.0
        self.problem = ""

    def called(self) -> bool:
        """Whether the wake word was heard. Says so only once."""
        was_called = self._called.is_set()
        self._called.clear()
        return was_called

    def _listen(self, phrase: str, stop: threading.Event) -> None:
        try:
            # A fresh one every time: it must not remember sound from before a conversation.
            detector = self._load(phrase)

            def keep_going(chunk: Any | None) -> bool:
                if stop.is_set():
                    return False
                if chunk is not None and detector.heard(chunk):
                    self._called.set()
                    return False
                return True

            self._microphone.listen(keep_going)
            self.problem = ""
        except Exception as exc:
            if isinstance(exc, ImportError):
                self.problem = "The wake word software is not installed. Run install.sh again."
            elif isinstance(exc, FileNotFoundError):
                self.problem = "There is no custom model in the wake folder."
            elif isinstance(exc, MicrophoneError):
                self.problem = "The microphone does not work."
            else:
                self.problem = "The wake word model could not be loaded."
            print(f"wake word is off for a minute: {type(exc).__name__}")
            self._retry_at = self._monotonic() + RETRY_SECONDS
