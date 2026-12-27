"""Numbers about how Yamper is doing. Never words, names or networks."""

from __future__ import annotations

import threading
from typing import Any

from .clock import Clock
from .state import JsonFile, as_list, as_number, state_dir

SAVE_SECONDS = 300.0
BATTERY_SECONDS = 900.0
BATTERY_POINTS = 96  # one day
TIMING_POINTS = 20
TIMING_FIELDS = ("record_ms", "stt_ms", "llm_ms", "tts_ms", "first_sound_ms", "total_ms")


class Stats:
    def __init__(self, store: JsonFile | None = None, clock: Clock | None = None):
        self._store = store or JsonFile(state_dir() / "stats.json")
        self._clock = clock or Clock()
        self._lock = threading.RLock()
        self._started = self._clock.monotonic()
        self._saved = self._started
        data = self._store.load()
        totals = data.get("totals")
        self._totals: dict[str, int] = {
            name: value
            for name, value in (totals if isinstance(totals, dict) else {}).items()
            if isinstance(value, int)
        }
        last_error = data.get("last_error")
        self._last_error: dict[str, Any] | None = (
            last_error if isinstance(last_error, dict) else None
        )
        self._battery: list[list[float]] = [
            point
            for point in as_list(data.get("battery"))
            if len(as_list(point)) == 3 and all(as_number(value, -1) >= 0 for value in point)
        ][-BATTERY_POINTS:]
        self._timings: list[dict[str, Any]] = []
        self._since_start = 0
        self.count("starts")

    def count(self, name: str, amount: int = 1) -> None:
        with self._lock:
            self._totals[name] = self._totals.get(name, 0) + amount

    def total(self, name: str) -> int:
        return self._totals.get(name, 0)

    def note_conversation(self) -> None:
        self._since_start += 1
        self.count("conversations")

    def note_error(self, service: str, kind: str) -> None:
        with self._lock:
            self.count("errors")
            self._last_error = {"service": service, "kind": kind, "time": self._clock.time()}

    def note_battery(self, percent: float, charging: bool) -> None:
        now = self._clock.time()
        with self._lock:
            if self._battery and 0 <= now - self._battery[-1][0] < BATTERY_SECONDS:
                return
            self._battery.append([round(now), round(percent, 1), int(charging)])
            del self._battery[:-BATTERY_POINTS]

    def note_timing(self, outcome: str, timings: dict[str, float]) -> None:
        with self._lock:
            entry = {name: round(timings[name]) for name in TIMING_FIELDS if name in timings}
            self._timings.append({"outcome": outcome, **entry})
            del self._timings[:-TIMING_POINTS]

    @property
    def uptime(self) -> float:
        return self._clock.monotonic() - self._started

    def battery_per_hour(self) -> float | None:
        """Percent per hour since the charger was last (un)plugged; negative when draining."""
        with self._lock:
            points = list(self._battery)
        if not points:
            return None
        run = [points[-1]]
        for point in reversed(points[:-1]):
            if point[2] != points[-1][2]:
                break
            run.append(point)
        hours = (run[0][0] - run[-1][0]) / 3600
        return (run[0][1] - run[-1][1]) / hours if hours >= 0.4 else None

    def summary(self) -> dict[str, Any]:
        with self._lock:
            return {
                "uptime_seconds": round(self.uptime),
                "conversations_since_start": self._since_start,
                "totals": dict(self._totals),
                "last_error": self._last_error,
                "battery": [list(point) for point in self._battery],
                "battery_per_hour": self.battery_per_hour(),
                "recent_timings": [dict(timing) for timing in self._timings],
            }

    def tick(self) -> None:
        if self._clock.monotonic() - self._saved >= SAVE_SECONDS:
            self.save()

    def save(self) -> None:
        self._saved = self._clock.monotonic()
        with self._lock:
            data = {
                "totals": dict(self._totals),
                "last_error": self._last_error,
                "battery": self._battery,
            }
        self._store.save(data)

    def clear_errors(self) -> None:
        with self._lock:
            self._last_error = None
            self._totals["errors"] = 0
        self.save()

    def reset(self) -> None:
        with self._lock:
            self._totals.clear()
            self._last_error = None
            self._battery.clear()
            self._timings.clear()
        self._store.delete()
