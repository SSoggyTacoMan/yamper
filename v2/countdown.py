"""Translate a spoken timer request using the device's last reported countdown."""

import math
import re
from dataclasses import dataclass

from yamper.skills import normalise, parse_duration, parse_number
from yamper.timers import spoken_duration

LIMIT = 24 * 3600

# V1 extracts durations from free text. Require the entire phrase here so that
# "don't set a five minute timer" cannot be mistaken for a device action.
PART = re.compile(
    r"([a-z0-9. -]+?)[ -]?(?:sec(?:ond)?|min(?:ute)?|hr|hour|day)s?\b"
    r"(?: and (?:a half|a quarter))?"
)


def duration_seconds(phrase: str) -> float | None:
    rest = phrase
    while rest:
        part = PART.match(rest)
        if not part or parse_number(part[1]) is None:
            return None
        rest = rest[part.end() :].lstrip().removeprefix("and ")
    return parse_duration(phrase)


@dataclass(frozen=True)
class TimerReply:
    speech: str
    seconds: int | None = None  # None leaves the device alone. Zero cancels.


def timer_request(text: str, remaining: int | None) -> TimerReply | None:
    sentence = normalise(text)
    noun = r"(?:timer|countdown)"
    cancel = re.fullmatch(rf"(?:cancel|stop|clear|end)(?: my| the| all)? {noun}s?", sentence)
    query = re.fullmatch(
        rf"(?:how (?:long|much time)(?: is)? (?:left|remaining)(?: on (?:my |the )?{noun})?"
        rf"|(?:check|show|list)(?: my| the)? {noun}s?)",
        sentence,
    )
    start = re.fullmatch(
        rf"(?:(?:set|start|make) )?(?:(?:a|an|another) )?"
        rf"(?:{noun}(?: (?:for |of )?(.+))?|(.+?)[ -]{noun})",
        sentence,
    )
    seconds = duration_seconds(start[1] or start[2] or "") if start else None
    if start and start[2] and seconds is None:
        start = None
    if not (cancel or query or start):
        return None
    if remaining is None:
        return TimerReply("This device doesn't support timers yet.")
    if cancel:
        return (
            TimerReply("Timer cancelled.", 0) if remaining else TimerReply("No timer is running.")
        )
    if query:
        if remaining:
            return TimerReply(f"You have {spoken_duration(remaining)} left.")
        return TimerReply("No timer is running.")
    if remaining:
        return TimerReply("One timer is already running. Cancel it before setting another.")
    if seconds is None or not 1 <= seconds <= LIMIT:
        return TimerReply("Try a timer between one second and 24 hours.")
    whole = math.ceil(seconds)
    return TimerReply(f"Timer set for {spoken_duration(whole)}.", whole)
