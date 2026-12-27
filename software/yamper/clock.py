"""Time source for the robot, replaceable by a virtual clock in tests and scripts."""

from __future__ import annotations

import os
import time
from datetime import datetime, tzinfo
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo


def load_timezone(name: str) -> tzinfo | None:
    """Return the named timezone, or None for the system timezone."""
    if not name:
        return None
    try:
        return ZoneInfo(name)
    except (KeyError, ValueError, OSError):
        return None


@lru_cache(maxsize=4)
def _system_timezone(name: str) -> tzinfo | None:
    """The timezone of the computer, with its summer time.

    Python itself only gives the offset of this moment. An alarm for the morning after the
    clocks change would then ring an hour early or late.
    """
    if name:
        return load_timezone(name)
    try:
        with Path("/etc/localtime").open("rb") as file:
            return ZoneInfo.from_file(file)
    except (OSError, ValueError):
        return None


class Clock:
    def time(self) -> float:
        return time.time()

    def monotonic(self) -> float:
        return time.monotonic()

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)

    def now(self, timezone: str = "") -> datetime:
        zone = load_timezone(timezone) or _system_timezone(os.environ.get("TZ", ""))
        return datetime.fromtimestamp(self.time(), zone).astimezone(zone)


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
