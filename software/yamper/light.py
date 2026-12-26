"""Patterns for the light in the button.

A steady light has exactly one meaning: Yamper is recording. Everything else is a
short blink, so nobody can mistake it for recording.

``WAITING`` means that the microphone is open to hear the wake word. It cannot be turned
off with the other light effects: whenever the microphone is open, the light shows it.
"""

from __future__ import annotations

import threading

from .hardware import Led

OFF, RECORDING, WAITING = "off", "recording", "waiting"

# Seconds on, seconds off.
BLINKS = {
    "thinking": (0.06, 1.0),
    "charging": (0.04, 4.0),
    "alarm": (0.2, 0.2),
    "warning": (0.1, 0.5),
    WAITING: (0.08, 2.0),
}


class Light:
    def __init__(self, led: Led, enabled: bool = True):
        self._led = led
        self._changed = threading.Condition()
        self._pattern = OFF
        self._closed = False
        self.enabled = enabled
        self._thread = threading.Thread(target=self._run, name="light", daemon=True)
        self._thread.start()

    @property
    def pattern(self) -> str:
        return self._pattern

    def set(self, pattern: str) -> None:
        if pattern not in BLINKS and pattern not in (OFF, RECORDING):
            raise ValueError(pattern)
        with self._changed:
            if pattern in BLINKS and pattern != WAITING and not self.enabled:
                pattern = OFF
            if pattern == self._pattern:
                return
            self._pattern = pattern
            # Immediately, and not whenever the thread wakes up: the light must be on
            # before the microphone opens.
            self._led.set(pattern == RECORDING)
            self._changed.notify_all()

    def _run(self) -> None:
        with self._changed:
            while not self._closed:
                blink = BLINKS.get(self._pattern)
                if blink is None:
                    self._changed.wait()
                    continue
                for on, seconds in zip((True, False), blink, strict=True):
                    self._led.set(on)
                    if self._changed.wait(seconds):
                        break

    def close(self) -> None:
        with self._changed:
            self._closed = True
            self._pattern = OFF
            self._changed.notify_all()
        self._thread.join(timeout=1.0)
        self._led.cleanup()
