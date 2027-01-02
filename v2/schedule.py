"""Translate a bounded device schedule into a temporary copy for the V1 skills."""

import math
import re
from dataclasses import dataclass
from typing import Any

from yamper.timers import ALARM, REMINDER, TIMER, Timer, Timers

from .countdown import LIMIT

CAPACITY = 8
LABEL = 30
KINDS = {"t": TIMER, "a": ALARM, "r": REMINDER}


@dataclass(frozen=True)
class Slot:
    kind: str
    seconds: int
    label: str = ""

    def encode(self) -> str:
        if self.kind == REMINDER and not self.label:
            raise ValueError("Reminders need a label.")
        suffix = ":" + self.label.encode("ascii").hex() if self.label else ""
        return f"{self.kind[0]}{self.seconds}{suffix}"


def requested(data: dict[str, Any], now: float) -> Slot:
    label = data.get("label", "")
    if not isinstance(label, str):
        raise ValueError
    label = " ".join(label.split())
    if len(label) > LABEL or not label.isascii() or not label.isprintable():
        raise ValueError
    if "seconds" in data and "at" not in data:
        seconds, kind = data["seconds"], TIMER
    elif "seconds" not in data and type(data.get("at")) in (int, float):
        seconds = math.ceil(data["at"] - now)
        kind = REMINDER if label else ALARM
    else:
        raise ValueError
    if type(seconds) is not int or not 1 <= seconds <= LIMIT:
        raise ValueError
    return Slot(kind, seconds, label)


def decode(value: str, remaining: int) -> tuple[Slot, ...]:
    slots: list[Slot] = []
    for item in [] if value == "-" else value.split(","):
        match = re.fullmatch(r"([tar])([1-9][0-9]{0,4})(?::([a-f0-9]{2,60}))?", item)
        if not match or len(slots) >= CAPACITY:
            raise ValueError
        label = bytes.fromhex(match[3] or "").decode("ascii")
        if not label.isprintable() or (match[1] == "r" and not label):
            raise ValueError
        seconds = int(match[2])
        if seconds > LIMIT or (slots and slots[-1].seconds > seconds):
            raise ValueError
        slots.append(Slot(KINDS[match[1]], seconds, label))
    if (slots[0].seconds if slots else 0) != remaining:
        raise ValueError
    return tuple(slots)


def mirror(timers: Timers, slots: tuple[Slot, ...], stopped: float) -> None:
    for number, slot in enumerate(slots, 1):
        timers.restore(
            Timer(
                number,
                slot.kind,
                stopped + slot.seconds,
                slot.label,
                slot.seconds if slot.kind == TIMER else 0,
            )
        )


def change(timers: Timers, slots: tuple[Slot, ...], now: float) -> tuple[str, str] | None:
    """Compare by ID so equal deadlines and duplicate labels stay distinguishable."""
    pending = timers.pending
    keep = {timer.id for timer in pending}
    removed = sum(1 << i for i in range(len(slots)) if i + 1 not in keep)
    if removed:
        return "drop", str(removed)
    for timer in pending:
        if timer.id <= len(slots):
            continue
        if len(pending) > CAPACITY:
            raise ValueError("I already have eight alerts. Cancel one first.")
        seconds = math.ceil(timer.due - now)
        if not 1 <= seconds <= LIMIT:
            raise ValueError("I can set alerts up to 24 hours ahead.")
        if len(timer.label) > LABEL or not timer.label.isascii() or not timer.label.isprintable():
            raise ValueError("Try a shorter label, up to 30 plain English characters.")
        return "add", Slot(timer.kind, seconds, timer.label).encode()
    return None
