"""A light mood: two numbers that drift, and a label the eyes and prompt can use.

``energy`` follows the time of day and the battery. ``happiness`` rises with
attention and sinks slowly when Yamper is left alone. Nothing here is random, so
the same day always gives the same mood.
"""

from __future__ import annotations

import re
from typing import Any

from .clock import Clock
from .state import JsonFile, state_dir

HAPPY, EXCITED, SLEEPY, GRUMPY = "happy", "excited", "sleepy", "grumpy"

ENERGY_HOURS = 1.0  # time constant towards the energy that fits the moment
LONELY_HOURS = 24.0  # time constant towards the resting happiness
RESTING_HAPPINESS = 0.5
SAVE_SECONDS = 600.0

_PRAISE = re.compile(
    r"\b(good (?:robot|boy|girl|dog|job)|well done|thank(?:s| you)|i love you|"
    r"you(?:'re| are) (?:so )?(?:cute|sweet|funny|great|awesome|the best|smart))\b"
)
_SCOLD = re.compile(
    r"\b(bad (?:robot|boy|girl|dog)|shut up|i hate you|"
    r"you(?:'re| are) (?:so )?(?:stupid|dumb|annoying|boring|ugly))\b"
)

_HINTS = {
    HAPPY: "",
    EXCITED: "Right now you feel extra energetic and excited.",
    SLEEPY: "Right now you are sleepy: talk a little softer and shorter, but stay kind.",
    GRUMPY: "Right now you are a tiny bit grumpy in a funny way, but you stay kind and helpful.",
}


def _clamp(value: float) -> float:
    return min(max(value, 0.0), 1.0)


def _daylight_energy(hour: float) -> float:
    if 7 <= hour < 20:
        return 0.8
    if 20 <= hour < 22:
        return 0.5
    return 0.15


class Mood:
    def __init__(self, store: JsonFile | None = None, clock: Clock | None = None):
        self._store = store or JsonFile(state_dir() / "mood.json")
        self._clock = clock or Clock()
        data: dict[str, Any] = self._store.load()
        self.energy = self._number(data.get("energy"), 0.7)
        self.happiness = self._number(data.get("happiness"), 0.6)
        updated = data.get("updated")
        self._updated = updated if isinstance(updated, (int, float)) else self._clock.time()
        self._saved_at = self._clock.monotonic()

    @staticmethod
    def _number(value: Any, default: float) -> float:
        return _clamp(value) if isinstance(value, (int, float)) else default

    def tick(
        self, *, hour: float, battery: float | None = None, charging: bool | None = None
    ) -> None:
        now = self._clock.time()
        # A clock that was corrected backwards, or a robot that was off for weeks.
        hours = min(max((now - self._updated) / 3600.0, 0.0), 48.0)
        self._updated = now

        target = _daylight_energy(hour)
        if charging:
            target += 0.15
        elif battery is not None and battery <= 20:
            target = min(target, 0.25)
        self.energy += (_clamp(target) - self.energy) * min(hours / ENERGY_HOURS, 1.0)
        self.happiness += (RESTING_HAPPINESS - self.happiness) * min(hours / LONELY_HOURS, 1.0)
        if self._clock.monotonic() - self._saved_at >= SAVE_SECONDS:
            self.save()

    def on_talk(self, text: str) -> None:
        lowered = text.lower().replace("’", "'")
        if _SCOLD.search(lowered):
            self.happiness = _clamp(self.happiness - 0.25)
        elif _PRAISE.search(lowered):
            self.happiness = _clamp(self.happiness + 0.2)
        else:
            self.happiness = _clamp(self.happiness + 0.04)
        self.energy = _clamp(self.energy + 0.03)

    def on_charging(self) -> None:
        self.happiness = _clamp(self.happiness + 0.1)
        self.energy = _clamp(self.energy + 0.1)

    def on_woken(self, hour: float) -> None:
        if hour >= 23 or hour < 6:
            self.happiness = _clamp(self.happiness - 0.1)
            self.energy = min(self.energy, 0.25)
        else:
            self.energy = _clamp(self.energy + 0.1)

    @property
    def label(self) -> str:
        if self.happiness < 0.25:
            return GRUMPY
        if self.energy < 0.3:
            return SLEEPY
        if self.energy > 0.7 and self.happiness > 0.75:
            return EXCITED
        return HAPPY

    @property
    def prompt_hint(self) -> str:
        return _HINTS[self.label]

    def save(self) -> None:
        self._saved_at = self._clock.monotonic()
        self._store.save(
            {
                "energy": round(self.energy, 3),
                "happiness": round(self.happiness, 3),
                "updated": self._updated,
            }
        )

    def reset(self) -> None:
        self._store.delete()
        self.energy, self.happiness = 0.7, 0.6
        self._updated = self._clock.time()
