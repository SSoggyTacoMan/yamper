"""Timers, alarms and reminders that survive a reboot.

Everything is stored as wall-clock time. A Pi has no clock battery, so its clock can
jump when it reaches the internet. A countdown ("5 minutes") must not be affected by
such a jump, an alarm ("at 7:30") must be: ``tick`` tells the two apart.
"""

from __future__ import annotations

import math
import threading
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any

from .clock import Clock
from .state import JsonFile, as_list, state_dir

TIMER, ALARM, REMINDER = "timer", "alarm", "reminder"
MAX_TIMERS = 20
MAX_SECONDS = 24 * 3600 * 31
JUMP_SECONDS = 2.0
# After a reboot, still ring for something missed this recently; drop older ones.
MISSED_SECONDS = 3600.0


class TimerError(ValueError):
    """The request cannot be done; the message is spoken."""


@dataclass
class Timer:
    id: int
    kind: str
    due: float
    label: str = ""
    seconds: float = 0.0  # length of a countdown, 0 for a clock time

    @property
    def countdown(self) -> bool:
        return self.seconds > 0


def spoken_duration(seconds: float) -> str:
    """Say a duration in at most two units: "1 hour and 5 minutes"."""
    seconds = max(int(round(seconds)), 0)
    if seconds >= 3600:
        seconds = round(seconds / 60) * 60
    parts = []
    for size, unit in ((86400, "day"), (3600, "hour"), (60, "minute"), (1, "second")):
        count, seconds = divmod(seconds, size)
        if count:
            parts.append(f"{count} {unit}{'' if count == 1 else 's'}")
    return " and ".join(parts[:2]) or "0 seconds"


def spoken_time(moment: datetime) -> str:
    hour = moment.hour % 12 or 12
    minutes = f":{moment.minute:02d}" if moment.minute else ""
    return f"{hour}{minutes} {'AM' if moment.hour < 12 else 'PM'}"


class Timers:
    def __init__(self, store: JsonFile | None = None, clock: Clock | None = None):
        self._store = store or JsonFile(state_dir() / "timers.json")
        self._clock = clock or Clock()
        self._lock = threading.RLock()
        self._offset = self._clock.time() - self._clock.monotonic()
        self._timers = self._load()

    def _load(self) -> list[Timer]:
        timers: list[Timer] = []
        oldest = self._clock.time() - MISSED_SECONDS
        for item in as_list(self._store.load().get("timers")):
            timer = self._parse(item)
            if timer and timer.due >= oldest:
                timers.append(timer)
        return timers[:MAX_TIMERS]

    @staticmethod
    def _parse(item: Any) -> Timer | None:
        try:
            timer = Timer(
                id=int(item["id"]),
                kind=str(item["kind"]),
                due=float(item["due"]),
                label=str(item.get("label", "")),
                seconds=float(item.get("seconds", 0)),
            )
        except (KeyError, TypeError, ValueError, OverflowError):
            return None
        usable = math.isfinite(timer.due) and math.isfinite(timer.seconds)
        return timer if usable and timer.kind in (TIMER, ALARM, REMINDER) else None

    def _save(self) -> None:
        self._store.save({"timers": [asdict(timer) for timer in self._timers]})

    def _add(self, kind: str, due: float, label: str, seconds: float) -> Timer:
        with self._lock:
            if len(self._timers) >= MAX_TIMERS:
                raise TimerError("I already have too many timers. Cancel one first.")
            new_id = max((timer.id for timer in self._timers), default=0) + 1
            timer = Timer(new_id, kind, due, label[:80], seconds)
            self._timers.append(timer)
            self._save()
            return timer

    def add_countdown(self, seconds: float, kind: str = TIMER, label: str = "") -> Timer:
        if seconds < 1:
            raise TimerError("That is too short for me.")
        if seconds > MAX_SECONDS:
            raise TimerError("That is too long for me. I can do up to one month.")
        return self._add(kind, self._clock.time() + seconds, label, seconds)

    def add_at(self, moment: datetime, kind: str = ALARM, label: str = "") -> Timer:
        return self._add(kind, moment.timestamp(), label, 0.0)

    @property
    def pending(self) -> list[Timer]:
        with self._lock:
            return sorted(self._timers, key=lambda timer: timer.due)

    def next(self, kind: str | None = None) -> Timer | None:
        return next((t for t in self.pending if kind is None or t.kind == kind), None)

    def remaining(self, timer: Timer) -> float:
        return max(timer.due - self._clock.time(), 0.0)

    def cancel(self, kind: str | None = None, *, everything: bool = False) -> list[Timer]:
        """Cancel the next timer of a kind, or all of them."""
        with self._lock:
            found = [t for t in self.pending if kind is None or t.kind == kind]
            removed = found if everything else found[:1]
            self._timers = [t for t in self._timers if t not in removed]
            if removed:
                self._save()
            return removed

    def cancel_id(self, timer_id: int) -> bool:
        with self._lock:
            kept = [timer for timer in self._timers if timer.id != timer_id]
            found = len(kept) != len(self._timers)
            self._timers = kept
            if found:
                self._save()
            return found

    def restore(self, timer: Timer) -> None:
        """Put a cancelled timer back, unless its time has passed."""
        with self._lock:
            if timer.due > self._clock.time() and all(t.id != timer.id for t in self._timers):
                self._timers.append(timer)
                self._save()

    def snooze(self, timer: Timer, seconds: float = 300.0) -> Timer:
        return self.add_countdown(seconds, timer.kind, timer.label)

    def tick(self) -> list[Timer]:
        """Return the timers that are due now, and forget them."""
        with self._lock:
            offset = self._clock.time() - self._clock.monotonic()
            jump = offset - self._offset
            if abs(jump) > JUMP_SECONDS:
                self._offset = offset
                for timer in self._timers:
                    if timer.countdown:
                        timer.due += jump
                if self._timers:
                    self._save()
            now = self._clock.time()
            due = [timer for timer in self.pending if timer.due <= now]
            if due:
                self._timers = [timer for timer in self._timers if timer not in due]
                self._save()
            # An alarm can be long overdue when the clock jumped forward at boot.
            return [timer for timer in due if now - timer.due <= MISSED_SECONDS]
