"""Shows the face on both displays from a thread of its own."""

from __future__ import annotations

import io
import threading
import time
from typing import Any

from PIL import Image, ImageDraw

from . import config
from .face import CX, CY, Face, blank
from .hardware import Display, open_display

ACTIVE_FPS = 20
RESTING_FPS = 10
ON, DIM, OFF = "on", "dim", "off"


class Eyes:
    def __init__(
        self, left: Display | None = None, right: Display | None = None, face: Face | None = None
    ):
        self.left = left if left is not None else open_display(config.OLED_LEFT_ADDR)
        self.right = right if right is not None else open_display(config.OLED_RIGHT_ADDR)
        self.face = face or Face()
        self.power = ON
        self.brightness = 80
        self.fps = 0.0
        self._lock = threading.Lock()
        self._changed = threading.Event()
        self._running = False
        self._thread: threading.Thread | None = None
        self._broken = False
        self._shown: tuple[Any, Any] = (blank(), blank())

    @property
    def state(self) -> str:
        return self.face.state

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._loop, name="eyes", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        self._changed.set()
        if self._thread:
            self._thread.join(timeout=2.0)
        for display in (self.left, self.right):
            display.display(blank())

    def set_state(self, state: str, **data: Any) -> None:
        with self._lock:
            self.face.set_state(state, time.monotonic(), **data)
        self._changed.set()

    def set_emotion(self, emotion: str) -> None:
        with self._lock:
            self.face.set_emotion(emotion)

    def set_resting(self, emotion: str) -> None:
        self.face.resting = emotion

    def set_level(self, loudness: float) -> None:
        """How loud Yamper is speaking right now; the eyes move along."""
        self.face.loudness = loudness

    def set_brightness(self, percent: int) -> None:
        self.brightness = percent
        self._apply_power()

    def set_power(self, power: str) -> None:
        """``dim`` and ``off`` save the battery and stop the OLEDs from wearing out."""
        if power != self.power:
            self.power = power
            self._apply_power()
            self._changed.set()

    def _apply_power(self) -> None:
        percent = max(self.brightness // 4, 1) if self.power == DIM else self.brightness
        for display in (self.left, self.right):
            display.set_brightness(percent)
            display.set_power(self.power != OFF)

    def draw(self) -> None:
        """Calculate and show one frame on both displays."""
        try:
            with self._lock:
                left, right = self.face.frame(time.monotonic())
        except Exception as exc:
            # A drawing mistake must never take the eyes away: show plain open eyes.
            if not self._broken:
                print(f"eye animation failed ({type(exc).__name__}: {exc}), using still eyes")
                self._broken = True
            left = blank()
            draw = ImageDraw.Draw(left)
            draw.ellipse([CX - 26, CY - 26, CX + 26, CY + 26], fill=1)
            draw.ellipse([CX - 12, CY - 12, CX + 12, CY + 12], fill=0)
            right = left
        self._shown = (left, right)
        self.left.display(left)
        self.right.display(right)

    def snapshot(self) -> bytes:
        """What the eyes show right now, side by side as a PNG, for the settings page."""
        left, right = (blank(), blank()) if self.power == OFF else self._shown
        gap = 24
        image = Image.new("1", (left.width * 2 + gap, left.height), 0)
        image.paste(left, (0, 0))
        image.paste(right, (left.width + gap, 0))
        buffer = io.BytesIO()
        image.save(buffer, "PNG")
        return buffer.getvalue()

    def _loop(self) -> None:
        while self._running:
            if self.power == OFF:
                self._changed.wait()
                self._changed.clear()
                continue
            started = time.monotonic()
            self.draw()
            busy = time.monotonic() - started
            resting = self.state in ("idle", "asleep") or self.power == DIM
            pause = 1 / (RESTING_FPS if resting else ACTIVE_FPS) - busy
            # On a slow I2C bus, lower the frame rate instead of filling the bus: the
            # battery board is on the same wires.
            pause = max(pause, busy * 0.5)
            self.fps = 1 / (busy + pause)
            self._changed.wait(pause)
            self._changed.clear()
