"""Time source for the robot, replaceable by a virtual clock in tests and scripts."""

from __future__ import annotations

import time
from datetime import datetime, tzinfo
from zoneinfo import ZoneInfo


def load_timezone(name: str) -> tzinfo | None:
    """Return the named timezone, or None for the system timezone."""
    if not name:
        return None
    try:
        return ZoneInfo(name)
    except (KeyError, ValueError, OSError):
        return None


class Clock:
    def time(self) -> float:
        return time.time()

    def monotonic(self) -> float:
        return time.monotonic()

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)

    def now(self, timezone: str = "") -> datetime:
        return datetime.fromtimestamp(self.time(), load_timezone(timezone)).astimezone(
            load_timezone(timezone)
        )


class VirtualClock(Clock):
    """A clock that only moves when it is told to, so tests are instant and repeatable."""

    def __init__(self, start: float = 1_767_260_000.0):
        self._wall = start
        self._monotonic = 1000.0
        self.slept: list[float] = []

    def time(self) -> float:
        return self._wall

    def monotonic(self) -> float:
        return self._monotonic

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.advance(seconds)

    def advance(self, seconds: float) -> None:
        self._wall += seconds
        self._monotonic += seconds

    def jump_wall(self, seconds: float) -> None:
        """Move only the wall clock, as an NTP correction does."""
        self._wall += seconds
