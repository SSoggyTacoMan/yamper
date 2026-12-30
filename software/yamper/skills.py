"""Things Yamper can do by itself, without asking the language model.

``Skills.handle`` gets the transcribed sentence and returns a ``Reply``, or None when
the sentence is for the language model. Patterns match the whole sentence on purpose:
"what time is it" is a skill, "what time is it in Tokyo" is a question for the model.
"""

from __future__ import annotations

import random
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Protocol

from . import config, persona
from .clock import Clock
from .memory import Memory, from_speaker, learnable_fact, spoken_list, tidy
from .mood import Mood
from .settings import Settings
from .timers import (
    ALARM,
    REMINDER,
    TIMER,
    Timer,
    TimerError,
    Timers,
    spoken_duration,
    spoken_time,
)

CONFIRM_SECONDS = 30.0
VOLUME_STEP = 15
BRIGHTNESS_STEP = 25


@dataclass
class Reply:
    """What to say and do for a local command."""

    speech: str = ""
    emotion: str = "happy"
    action: str = ""  # carried out by the robot after speaking, e.g. "shutdown"
    ends: bool = False  # close the conversation instead of listening again
    listen: bool = False  # an answer is needed, so listen even when follow-up is off
    common: bool = False  # a fixed sentence, worth keeping in the speech cache
    show: str = ""  # eyes state to show while speaking, e.g. "battery"
    linger: float = 0.0  # keep showing it for this long afterwards
    data: dict[str, Any] = field(default_factory=dict)


class DeviceInfo(Protocol):
    """What the skills may ask about the robot itself."""

    def battery(self) -> tuple[float, bool] | None: ...
    def wifi_name(self) -> str | None: ...
    def online(self) -> bool: ...
    def usage_line(self) -> str: ...


# --- Understanding numbers, durations and clock times --------------------------------

_UNITS = {
    word: value
    for value, word in enumerate(
        """zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen
        fifteen sixteen seventeen eighteen nineteen""".split()
    )
}
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "ninety": 90}
_NUMBER = (
    r"(?:\d+(?:\.\d+)?|(?:"
    + "|".join(_TENS)
    + r")(?:[ -](?:"
    + "|".join(list(_UNITS)[1:10])
    + r"))?"
    r"|" + "|".join(sorted(_UNITS, key=len, reverse=True)) + r"|an?|half an?|a couple of|a few)"
)
_SECONDS = {"second": 1, "minute": 60, "hour": 3600, "day": 86400}
_PART = re.compile(
    rf"({_NUMBER})[ -]?(sec(?:ond)?|min(?:ute)?|h(?:ou)?r|day)s?(?: and (a half|a quarter)(?!\w))?"
)
_DURATION = rf"{_NUMBER} ?-?(?:sec(?:ond)?|min(?:ute)?|h(?:ou)?r|day)s?\b[a-z0-9 -]*?"
_WORD = (
    r"(?:(?:" + "|".join(_TENS) + r")(?:[ -](?:" + "|".join(list(_UNITS)[1:10]) + r"))?"
    r"|" + "|".join(sorted(_UNITS, key=len, reverse=True)) + r")"
)
_CLOCK = re.compile(
    r"(?:(tomorrow|today|tonight) )?(?:at )?"
    r"(?:(noon|midday|midnight)|"
    rf"(half past|quarter past|quarter to) (\d{{1,2}}|{_WORD})|"
    rf"(\d{{1,2}}|{_WORD})(?:[: ]((?:oh |o )?(?:\d{{2}}|{_WORD})))?)"
    r"(?: ?(?:o'?clock))?(?: ?(am|pm))?(?: in the (morning|afternoon|evening))?"
    r"(?: (tomorrow|today|tonight))?"
)


def parse_number(text: str) -> float | None:
    text = text.strip().replace("-", " ")
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        return float(text)
    fixed = {"a": 1.0, "an": 1.0, "half a": 0.5, "half an": 0.5, "a couple of": 2.0, "a few": 3.0}
    if text in fixed:
        return fixed[text]
    total = 0
    for word in text.split():
        if word in _TENS:
            total += _TENS[word]
        elif word in _UNITS:
            total += _UNITS[word]
        elif word == "oh" or word == "o":
            continue
        else:
            return None
    return float(total) if text else None


def parse_duration(text: str) -> float | None:
    """ "an hour and a half", "2 minutes and 30 seconds" -> seconds."""
    # Normalize like parse_number so "half-an-hour" is 0.5 h, not "an hour".
    text = text.replace("-", " ")
    total = 0.0
    found = False
    for match in _PART.finditer(text):
        amount = parse_number(match.group(1))
        unit = {"s": "second", "m": "minute", "h": "hour", "d": "day"}[match.group(2)[0]]
        if amount is None:
            return None
        extra = {"a half": 0.5, "a quarter": 0.25}.get(match.group(3) or "", 0.0)
        total += (amount + extra) * _SECONDS[unit]
        found = True
    return total if found else None


def parse_clock(text: str, now: datetime, *, morning: bool = False) -> datetime | None:
    """ "7:30 am", "half past eight", "noon tomorrow" -> the next such moment.

    ``morning`` decides what "seven" means when nothing else does.
    """
    match = _CLOCK.fullmatch(text.strip())
    if not match:
        return None
    day_before, named, relation, relative_hour, hour_text, minute_text, half, part, day_after = (
        match.groups()
    )
    day = day_before or day_after or ""
    minute = 0
    if named:
        hour = 0 if named == "midnight" else 12
        exact = True
    else:
        number = parse_number(relative_hour or hour_text)
        minutes = parse_number(minute_text) if minute_text else 0
        if number is None or minutes is None or number > 23 or minutes > 59:
            return None
        hour, minute = int(number), int(minutes)
        exact = hour > 12 or hour == 0
        if relation:
            minute = {"half past": 30, "quarter past": 15, "quarter to": 45}[relation]
            hour = (hour - 1) % 24 if relation == "quarter to" else hour
        if half == "pm" or part in ("afternoon", "evening") or day == "tonight":
            hour = hour if hour >= 12 else hour + 12
            exact = True
        elif half == "am" or part == "morning" or (morning and 4 <= hour < 12):
            hour = 0 if hour == 12 else hour
            exact = True

    moment = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if day == "tomorrow":
        return moment + timedelta(days=1)
    while moment <= now:
        # "at 5" said at 3 in the afternoon means 5 PM, not tomorrow morning.
        moment += timedelta(hours=24 if exact else 12)
    return moment


# --- Normalising speech ---------------------------------------------------------------

_POLITE_START = re.compile(
    r"^(?:(?:hey|hi|hello|ok|okay|so|um|uh|and|please|yamper|yampa|jumper|"
    r"(?:can|could|would|will) you(?: please)?|i want you to|i'd like you to) )+"
)
_POLITE_END = re.compile(r"(?: (?:please|yamper|for me|thanks|thank you|now|right now))+$")


def normalise(text: str) -> str:
    text = text.lower().replace("’", "'")
    text = re.sub(r"\b([ap])\.? ?m\b\.?", r"\1m", text)
    text = re.sub(r"(?<=\d)\.(?=\d\d\b ?[ap]m)", ":", text)
    text = re.sub(r"[^a-z0-9':.% -]|\.(?!\d)", " ", text)
    text = " ".join(text.split())
    stripped = _POLITE_END.sub("", _POLITE_START.sub("", text + " ").strip())
    return stripped or text


# --- The skills -----------------------------------------------------------------------

_YES = re.compile(
    r"(?:yes|yeah|yep|yup|sure|ok|okay|do it|go ahead|of course)(?: (?:please|sure|do it|yes))*"
)
_NO = re.compile(r"(?:no|nope|nah|don't|cancel|stop|never ?mind)(?: .*)?")

_GREETING = re.compile(
    r"(?:hello|hi|hey|hiya|howdy|good (?:morning|afternoon|evening|day))(?: (?:there|again|buddy|you))?"
)
_GREETING_START = re.compile(r"^(?:hello|hi|hey) (?=.)")
# Short sentences that are not an answer to "What's your name?".
_NOT_A_NAME = frozenset(
    """a an the and or not no nope yes yeah yep ok okay sure please thanks thank what what's who why
    when where how which can could do does did is are am will would tell say show play sing set get
    turn go come let let's make give help stop wait good bad fine great cool wow nice hello hi hey
    i me my you your it that this there here something nothing nobody secret guess know don't fun
    hungry tired bored happy sad ready sorry maybe later never mind""".split()
)

Handler = Callable[["Skills", re.Match[str]], "Reply | None"]
_HANDLERS: list[tuple[re.Pattern[str], Handler]] = []


def skill(*patterns: str) -> Callable[[Handler], Handler]:
    def register(handler: Handler) -> Handler:
        _HANDLERS.extend((re.compile(pattern), handler) for pattern in patterns)
        return handler

    return register


class Skills:
    def __init__(
        self,
        *,
        settings: Settings,
        memory: Memory,
        timers: Timers,
        mood: Mood,
        device: DeviceInfo,
        clock: Clock | None = None,
        rng: random.Random | None = None,
    ):
        self.settings = settings
        self.memory = memory
        self.timers = timers
        self.mood = mood
        self.device = device
        self.clock = clock or Clock()
        self.rng = rng or random.Random()
        self.last_reply = ""
        self._question: tuple[float, Callable[[str], Reply | None]] | None = None
        self._heard = ""
        self._last_joke = ""
        self._last_story = ""

    def now(self) -> datetime:
        return self.clock.now(self.settings.timezone)

    @property
    def first_time(self) -> bool:
        return self.memory.interactions == 0 and not self.settings.owner_name

    def handle(self, text: str) -> Reply | None:
        sentence = normalise(text)
        self._heard = text
        answer = self._answer(sentence)
        if answer:
            return answer
        for pattern, handler in _HANDLERS:
            match = pattern.fullmatch(sentence)
            if match:
                try:
                    reply = self.invoke(handler, match)
                except TimerError as exc:
                    reply = Reply(str(exc), "confused")
                if reply is not None:
                    return reply
        if self.settings.learn_from_chat:
            fact = learnable_fact(text)
            if fact:
                self.memory.remember(fact)
        return None

    def invoke(self, handler: Handler, match: re.Match[str]) -> Reply | None:
        """Device variants can decline unsupported commands before any side effects."""
        return handler(self, match)

    def as_heard(self, part: str) -> str:
        """Give back a part of the normalised sentence with its original capitals."""
        words = r"[^\w']+".join(re.escape(word) for word in part.split())
        match = re.search(words, self._heard.replace("’", "'"), re.IGNORECASE)
        return tidy(match.group(0)) if match else tidy(part)

    def ask(
        self,
        question: str,
        answer: Callable[[str], Reply | None],
        seconds: float = CONFIRM_SECONDS,
    ) -> Reply:
        """Ask something; the next sentence is given to ``answer`` first."""
        self._question = (self.clock.monotonic() + seconds, answer)
        return Reply(question, "curious", listen=True, common=True)

    def expect_name(self) -> None:
        """Yamper just asked for a name, so a single word is enough of an answer."""

        def answer(sentence: str) -> Reply | None:
            if _GREETING.fullmatch(sentence):
                return self.ask("Hi! What's your name?", answer, seconds=600)
            name = _GREETING_START.sub("", sentence)
            name = re.sub(
                r"^(?:i'm|i am|it's|it is|this is|my name is|my name's|call me) ", "", name
            )
            is_command = any(pattern.fullmatch(sentence) for pattern, _ in _HANDLERS)
            if is_command or not re.fullmatch(r"[a-z][a-z'-]+(?: [a-z'-]+)?", name):
                return None
            return None if _NOT_A_NAME.intersection(name.split()) else self.learn_name(name)

        self.ask("", answer, seconds=600)

    def learn_name(self, name: str) -> Reply:
        name = tidy(name).title()
        self.settings.set("owner_name", name)
        return Reply(f"Nice to meet you, {name}! I'll remember that.", "love")

    def confirm(self, question: str, action: Callable[[], Reply]) -> Reply:
        """Ask before doing something that is hard to undo."""

        def answer(sentence: str) -> Reply | None:
            if _YES.fullmatch(sentence):
                return action()
            if _NO.fullmatch(sentence):
                return Reply("Okay, I won't.", common=True)
            return None  # something else was said, so the question no longer counts

        return self.ask(question, answer)

    def _answer(self, sentence: str) -> Reply | None:
        if self._question is None:
            return None
        expires, answer = self._question
        self._question = None
        return answer(sentence) if self.clock.monotonic() <= expires else None


@skill(
    r"(?:stop|quiet|be quiet|shush|shut up|enough|that's enough|stop talking|stop it)",
    r"(?:never ?mind|forget it|cancel|nothing|no thanks?|no thank you)",
    r"(?:that's all|that is all|i'm done|we're done|bye|bye bye|goodbye|good ?bye|see you(?: later)?)",
)
def _stop(skills: Skills, match: re.Match[str]) -> Reply:
    if "bye" in match.string or match.string.startswith("see you"):
        return Reply("Bye bye!", ends=True, common=True)
    return Reply(ends=True)


@skill(
    r"(?:say (?:that|it) again|repeat(?: that| it)?|what did you (?:just )?say|come again|pardon|"
    r"again|one more time|sorry what|what)"
)
def _repeat(skills: Skills, match: re.Match[str]) -> Reply:
    return Reply(skills.last_reply or "I haven't said anything yet.")


@skill(
    r"what can you do",
    r"what (?:else )?(?:are|do) you (?:able to do|know how to do)",
    r"help(?: me)?",
)
def _help(skills: Skills, match: re.Match[str]) -> Reply:
    return Reply(persona.HELP, "excited", common=True)


@skill(
    r"(?:what(?:'s| is) the time|what time is it|what time|tell me the time|do you know the time)"
    r"(?: here)?"
)
def _time(skills: Skills, match: re.Match[str]) -> Reply:
    now = skills.now()
    return Reply(f"It's {spoken_time(now)}.", show="clock", data={"text": f"{now:%H:%M}"})


@skill(
    r"(?:what(?:'s| is) (?:the date|today's date|the date today)|what day is it|what day is today|"
    r"what(?:'s| is) today|which day is it|what date is it)(?: today)?"
)
def _date(skills: Skills, match: re.Match[str]) -> Reply:
    now = skills.now()
    return Reply(f"It's {now:%A}, {now:%B} {now.day}.")


@skill(
    r"(?:what(?:'s| is)|how(?:'s| is)|how much|how full is|check)(?: your| the| is your| is the)? "
    r"batter(?:y|ies)(?: level| percentage| status| do you have(?: left)?| is left| left)?"
    r"(?: at)?",
    r"(?:are you|is the battery) (?:charging|plugged in|low on battery)",
    r"battery(?: level| status| percentage)?",
)
def _battery(skills: Skills, match: re.Match[str]) -> Reply:
    reading = skills.device.battery()
    if reading is None:
        return Reply("I can't feel my battery right now.", "confused", common=True)
    percent, plugged = reading
    state = " and I'm charging. Yum!" if plugged else "."
    if not plugged and percent <= 20:
        state = ". I could use some power."
    return Reply(
        f"My battery is at {percent:.0f} percent{state}",
        show="battery",
        data={"percent": percent, "charging": plugged},
    )


_PLAN = r"(?:chat ?gpt|open ?router|ai|monthly|usage|plan)(?:'s)?"
_MONTH = r"(?: (?:today|this month|so far|already|on (?:you|ai|chat ?gpt|open ?router)))"


# Also answered without the model: when a limit is reached, it cannot say so itself.
@skill(
    r"(?:(?:what|how)(?:'s| is| are|'re)|check|show me|tell me|what about) "
    rf"(?:(?:my|your|our)(?: {_PLAN})*|(?:the )?{_PLAN}(?: {_PLAN})*) (?:limits?|usage|spending)"
    rf"(?: (?:left|looking|like))?{_MONTH}*",
    rf"how much (?:have|did) (?:i|we|you) (?:used?|spen[dt]){_MONTH}*",
    rf"how much (?:do|did|have) you cost(?: (?:me|us))?{_MONTH}+",
    rf"how much (?:of )?(?:my |the |our )?{_PLAN}(?: (?:plan|usage|credits?|limit))? "
    r"(?:do (?:i|we) have left|(?:is|have i got) left)",
    r"(?:am i|are we|are you) (?:near|close to|at|over) (?:my |your |our |the )?"
    rf"(?:{_PLAN} )*limits?",
)
def _usage(skills: Skills, match: re.Match[str]) -> Reply:
    return Reply(skills.device.usage_line(), "neutral")


@skill(
    r"(?:are you|do you have|have you got|is there) (?:online|connected|wi-?fi|internet)"
    r"(?: to (?:the )?(?:internet|wi-?fi))?",
    r"(?:what(?:'s| is)|which) (?:the |your )?(?:wi-?fi|network)(?: status| name)?"
    r"(?: are you (?:on|using|connected to))?",
    r"(?:check )?(?:the |your )?(?:wi-?fi|internet)(?: status)?",
)
def _wifi(skills: Skills, match: re.Match[str]) -> Reply:
    name = skills.device.wifi_name()
    if not skills.device.online():
        return Reply("I'm not connected to the internet right now.", "sad", common=True)
    return Reply(f"I'm online, on the network {name}." if name else "I'm online.")


@skill(
    r"(?:open |show |where(?:'s| is|'re| are) )?(?:me )?(?:your |the )?(?:settings|setup)"
    r"(?: page)?",
    r"how (?:do|can) i (?:change|open) (?:your |the )?settings",
)
def _settings_page(skills: Skills, match: re.Match[str]) -> Reply:
    left, right = config.site_on_eyes()
    return Reply(
        "Open my website on your phone. The address is on my eyes.",
        "happy",
        ends=True,
        common=True,
        show="words",
        linger=20.0,
        data={"left": left, "right": right},
    )


def _change_volume(skills: Skills, level: int) -> Reply:
    level = max(0, min(level, 100))
    skills.settings.update({"volume": level, "muted": False})
    return Reply(f"Volume {level} percent.", show="level", data={"percent": level})


@skill(r"(?:set )?(?:the |your )?volume (?:to |at )?(\d{1,3}|[a-z]+(?:[ -][a-z]+)?) ?(%|percent)?")
def _volume_to(skills: Skills, match: re.Match[str]) -> Reply | None:
    words = {"max": 100, "maximum": 100, "full": 100, "half": 50, "minimum": 10, "low": 25}
    level = words.get(match.group(1), parse_number(match.group(1)))
    if level is None or level > 100:
        return None
    if level <= 10 and not match.group(2):
        level *= 10  # "volume seven" on a scale of ten
    return _change_volume(skills, int(level))


@skill(
    r"(?:turn (?:it |the volume |your volume |the sound )?up|turn up (?:the |your )?(?:volume|sound)|"
    r"(?:speak |talk |be )?(?:louder|speak up)|volume up|increase (?:the |your )?volume)"
    r"(?: a (?:bit|little))?",
    r"i can't hear you",
)
def _louder(skills: Skills, match: re.Match[str]) -> Reply:
    return _change_volume(skills, skills.settings.volume + VOLUME_STEP)


@skill(
    r"(?:turn (?:it |the volume |your volume |the sound )?down|"
    r"turn down (?:the |your )?(?:volume|sound)|(?:speak |talk |be )?(?:quieter|softer)|"
    r"volume down|(?:decrease|lower) (?:the |your )?volume)(?: a (?:bit|little))?",
    r"(?:you're|you are|that's|that is|it's) too loud|not so loud",
)
def _quieter(skills: Skills, match: re.Match[str]) -> Reply:
    # Never down to silence: that would look like a broken robot.
    return _change_volume(skills, max(skills.settings.volume - VOLUME_STEP, 5))


@skill(r"mute(?: yourself| the sound)?", r"(?:turn (?:the |your )?sound off|sound off)")
def _mute(skills: Skills, match: re.Match[str]) -> Reply:
    skills.settings.set("muted", True)
    return Reply(ends=True, show="muted")


@skill(r"(?:unmute(?: yourself| the sound)?|(?:turn )?(?:the |your )?sound (?:back )?on)")
def _unmute(skills: Skills, match: re.Match[str]) -> Reply:
    changes: dict[str, Any] = {"muted": False}
    if skills.settings.volume < 10:
        changes["volume"] = 40
    skills.settings.update(changes)
    return Reply("I can talk again!", "excited", common=True)


def _change_brightness(skills: Skills, level: int) -> Reply:
    level = max(5, min(level, 100))
    skills.settings.set("brightness", level)
    return Reply(f"Brightness {level} percent.", show="level", data={"percent": level})


@skill(
    r"(?:set )?(?:the |your )?(?:eye )?brightness (?:to |at )?(\d{1,3}|[a-z]+(?:[ -][a-z]+)?)"
    r"(?: ?(?:%|percent))?"
)
def _brightness_to(skills: Skills, match: re.Match[str]) -> Reply | None:
    words = {"max": 100, "maximum": 100, "full": 100, "half": 50, "minimum": 5, "low": 25}
    if match.group(1) in ("up", "down"):
        step = BRIGHTNESS_STEP if match.group(1) == "up" else -BRIGHTNESS_STEP
        return _change_brightness(skills, skills.settings.brightness + step)
    level = words.get(match.group(1), parse_number(match.group(1)))
    return None if level is None or level > 100 else _change_brightness(skills, int(level))


@skill(
    r"(?:make )?(?:your eyes )?(?:brighter|dimmer)|dim your eyes|(?:make )?your eyes (?:less|more) bright"
)
def _brightness_step(skills: Skills, match: re.Match[str]) -> Reply:
    up = "brighter" in match.string or "more bright" in match.string
    step = BRIGHTNESS_STEP if up else -BRIGHTNESS_STEP
    return _change_brightness(skills, skills.settings.brightness + step)


@skill(
    r"(?:go to (?:sleep|bed)|sleep|good ?night|night night|sleep well|take a nap|time (?:to|for) "
    r"(?:sleep|bed))"
)
def _sleep(skills: Skills, match: re.Match[str]) -> Reply:
    return Reply("Good night! Press my button to wake me.", "sleepy", "sleep", True, common=True)


@skill(r"(?:shut ?down|turn (?:yourself )?off|power (?:off|down)|switch (?:yourself )?off)")
def _shutdown(skills: Skills, match: re.Match[str]) -> Reply:
    return skills.confirm(
        "Do you want me to turn off?",
        lambda: Reply("Okay, bye bye!", "sleepy", "shutdown", True, common=True),
    )


@skill(r"(?:reboot|restart)(?: yourself| the robot)?")
def _reboot(skills: Skills, match: re.Match[str]) -> Reply:
    return skills.confirm(
        "Do you want me to restart?",
        lambda: Reply("Okay, I'll be right back!", "happy", "reboot", True, common=True),
    )


# Timers, alarms and reminders


@skill(
    rf"(?:set|start|make|create|give me)?(?: ?(?:a|an|the|another))? ?(?:timer|countdown) "
    rf"(?:for |of )?({_DURATION})(?: (?:for|called|named) (.+))?",
    rf"(?:set|start|make|create|give me)?(?: ?(?:a|an|another))? ?({_DURATION})[ -]?(?:timer|countdown)"
    rf"(?: (?:for|called|named) (.+))?",
    rf"(?:count down|wake me(?: up)? in|time) ({_DURATION})()",
)
def _set_timer(skills: Skills, match: re.Match[str]) -> Reply | None:
    seconds = parse_duration(match.group(1))
    if not seconds:
        return None
    label = skills.as_heard(match.group(2)) if match.group(2) else ""
    kind = ALARM if match.string.startswith("wake") else TIMER
    skills.timers.add_countdown(seconds, kind, label)
    name = f" for {label}" if label else ""
    return Reply(
        f"Timer set{name}: {spoken_duration(seconds)}.", show="timer", data={"seconds": seconds}
    )


@skill(r"(?:set|start|make|create)(?: (?:a|an|the|another))? timer")
def _timer_without_time(skills: Skills, match: re.Match[str]) -> Reply:
    def answer(sentence: str) -> Reply | None:
        return skills.handle(f"set a timer for {sentence.removeprefix('for ')}")

    return skills.ask("For how long?", answer)


@skill(
    r"(?:set |make |create )?(?:an? |the )?alarm (?:for |at )?(.+)",
    r"wake me(?: up)? (.+)",
)
def _set_alarm(skills: Skills, match: re.Match[str]) -> Reply | None:
    morning = match.string.startswith("wake")
    moment = parse_clock(match.group(1), skills.now(), morning=morning)
    if moment is None:
        return None
    skills.timers.add_at(moment)
    return Reply(f"Alarm set for {_spoken_moment(moment, skills.now())}.")


@skill(
    rf"remind (?:me|us) (?:to |that |about )?(.+?) in ({_DURATION})",
    rf"(?:set |make )?(?:a )?remind(?:er)?(?: me)? in ({_DURATION}) (?:to |that |about )?(.+)",
)
def _remind_in(skills: Skills, match: re.Match[str]) -> Reply | None:
    first, second = match.groups()
    label, duration = (first, second) if parse_duration(second) else (second, first)
    seconds = parse_duration(duration)
    if not seconds:
        return None
    skills.timers.add_countdown(seconds, REMINDER, from_speaker(skills.as_heard(label)))
    return Reply(f"Okay, I'll remind you in {spoken_duration(seconds)}.")


@skill(
    r"remind (?:me|us) (?:to |that |about )?(.+?) ((?:tomorrow |today |tonight )?at .+)",
    r"remind (?:me|us) (?:to |that |about )?(.+?) (tomorrow (?:at )?.+)",
    r"remind (?:me|us) ((?:tomorrow |today |tonight )?at [^a-z]*(?:[ap]m)?(?: tomorrow| tonight)?) "
    r"(?:to |that |about )?(.+)",
)
def _remind_at(skills: Skills, match: re.Match[str]) -> Reply | None:
    first, second = match.groups()
    moment, label = parse_clock(second, skills.now()), first
    if moment is None:
        moment, label = parse_clock(first, skills.now()), second
    if moment is None:
        return None
    skills.timers.add_at(moment, REMINDER, from_speaker(skills.as_heard(label)))
    return Reply(f"Okay, I'll remind you {_spoken_moment(moment, skills.now(), at=True)}.")


def _spoken_moment(moment: datetime, now: datetime, *, at: bool = False) -> str:
    text = ("at " if at else "") + spoken_time(moment)
    return text if moment.date() == now.date() else f"{text} tomorrow"


def _describe(skills: Skills, timer: Timer) -> str:
    label = f" for {timer.label}" if timer.label and timer.kind == TIMER else ""
    if timer.kind == REMINDER and timer.label:
        label = f": {timer.label}"
    if timer.countdown:
        return f"{spoken_duration(skills.timers.remaining(timer))} left on your {timer.kind}{label}"
    moment = datetime.fromtimestamp(timer.due, skills.now().tzinfo)
    when = _spoken_moment(moment, skills.now(), at=True)
    return f"your {timer.kind} {when}{label}"


@skill(
    r"(?:how (?:much|long)(?: time)?(?: is)?(?: left|remaining)?(?: is there)?"
    r"(?: on| for| in| until)?(?: the| my)?(?: timer| alarm)?(?: goes off)?(?: left)?)",
    r"(?:what|which|list|show|check|are there|do i have)(?: are)?(?: me)?(?: my| the| any)? ?"
    r"(?:active )?(?:timers?|alarms?|reminders?)(?: are (?:set|running)| do i have| set)?",
    r"when(?:'s| is| does)(?: the| my)? (?:timer|alarm|next alarm|next reminder)(?: go off| set for)?",
)
def _list_timers(skills: Skills, match: re.Match[str]) -> Reply | None:
    pending = skills.timers.pending
    named = any(word in match.string for word in ("timer", "alarm", "remind"))
    if not pending:
        # "how long" alone is only about a timer when one is running.
        return Reply("There are no timers or alarms.", "neutral", common=True) if named else None
    described = spoken_list(_describe(skills, timer) for timer in pending[:3])
    more = f", and {len(pending) - 3} more" if len(pending) > 3 else ""
    reply = Reply(f"You have {described}{more}.")
    if pending[0].countdown:
        reply.show = "timer"
        reply.data = {"seconds": skills.timers.remaining(pending[0])}
    return reply


@skill(
    r"(?:cancel|stop|delete|remove|clear|turn off|end)(?: (all|every))?(?: of)?(?: the| my| that| this)?(?: next)? "
    r"(timer|alarm|reminder|countdown)(s?)"
)
def _cancel_timer(skills: Skills, match: re.Match[str]) -> Reply:
    kind = {"countdown": TIMER}.get(match.group(2), match.group(2))
    everything = bool(match.group(1) or match.group(3))
    removed = skills.timers.cancel(kind, everything=everything)
    if not removed:
        return Reply(f"There is no {kind} to cancel.", "confused")
    if len(removed) > 1:
        return Reply(f"I cancelled {len(removed)} {kind}s.")
    return Reply(f"Your {kind} is cancelled.")


# Memory


@skill(r"(?:my name is|my name's|call me|you can call me) ([a-z][a-z' -]{0,30})")
def _learn_name(skills: Skills, match: re.Match[str]) -> Reply:
    return skills.learn_name(match.group(1))


@skill(r"(?:what(?:'s| is) my name|who am i|do you know (?:my name|who i am))")
def _say_name(skills: Skills, match: re.Match[str]) -> Reply:
    name = skills.settings.owner_name
    if name:
        return Reply(f"You are {name}!", "love")
    return Reply("I don't know yet. Tell me: my name is, and then your name.", "curious")


@skill(r"(?:please )?(?:remember|don't forget|keep in mind)(?: that)? (.+)")
def _remember(skills: Skills, match: re.Match[str]) -> Reply | None:
    fact = skills.as_heard(match.group(1))
    if fact.lower() in ("that", "this", "it") or fact.lower().startswith(
        ("when ", "how ", "what ", "to ")
    ):
        return None
    if name := re.fullmatch(r"my name is (.+)", fact, re.I):
        return skills.learn_name(name.group(1))
    if skills.memory.remember(fact):
        return Reply(f"Got it. I'll remember that {from_speaker(fact)}.", "proud")
    return Reply("I already knew that!", "proud", common=True)


@skill(
    r"what do you (?:remember|know)(?: about (?:me|us))?",
    r"what have you (?:learned|remembered)(?: about (?:me|us))?",
    r"tell me what you (?:remember|know)(?: about (?:me|us))?",
)
def _recall(skills: Skills, match: re.Match[str]) -> Reply:
    facts = skills.memory.facts
    name = skills.settings.owner_name
    parts = [f"Your name is {name}."] if name else []
    if facts:
        parts.append(f"I remember that {spoken_list(from_speaker(f) for f in facts[-4:])}.")
        if len(facts) > 4:
            parts.append(f"And {len(facts) - 4} more things. They are on my website.")
    if not parts:
        return Reply("Nothing yet! Say: remember that, and then a fact.", "curious", common=True)
    return Reply(" ".join(parts), "proud")


@skill(r"forget (?:everything|all(?: of it| that)?|me|everything about me|all about me)")
def _forget_all(skills: Skills, match: re.Match[str]) -> Reply:
    return skills.confirm(
        "Do you want me to forget everything about you?",
        lambda: Reply("Okay. I forgot everything.", "sad", "forget_everything", True, common=True),
    )


@skill(r"forget (?:that|this|the last (?:thing|one)|what i (?:just )?said)")
def _forget_last(skills: Skills, match: re.Match[str]) -> Reply:
    removed = skills.memory.forget_last()
    if removed is None:
        return Reply("There is nothing to forget.", "neutral", common=True)
    return Reply(f"Okay, I forgot that {from_speaker(removed)}.")


@skill(r"forget (my name)", r"forget (?:that|about) (.+)", r"forget (.+)")
def _forget_fact(skills: Skills, match: re.Match[str]) -> Reply | None:
    target = match.group(1)
    if target == "my name":
        skills.settings.set("owner_name", "")
        return Reply("Okay, I forgot your name.", "sad", common=True)
    removed = skills.memory.forget_matching(target)
    if not removed:
        return Reply("I don't remember anything about that.", "neutral", common=True)
    return Reply(f"Okay, I forgot {len(removed)} thing{'s' if len(removed) > 1 else ''}.")


# Fun


@skill(r"(?:tell (?:me |us )?)?(?:a |another )(?:good |funny |new )?joke", r"make me laugh")
def _joke(skills: Skills, match: re.Match[str]) -> Reply:
    joke = skills.rng.choice([joke for joke in persona.JOKES if joke != skills._last_joke])
    skills._last_joke = joke
    return Reply(joke, "silly", common=True)


@skill(
    r"(?:tell (?:me |us )?)?(?:a|another|one more) (?:bedtime |short |little )?story",
    r"tell (?:me )?a story",
)
def _story(skills: Skills, match: re.Match[str]) -> Reply | None:
    if skills.device.online():
        return None
    story = skills.rng.choice([story for story in persona.STORIES if story != skills._last_story])
    skills._last_story = story
    return Reply(story, "happy", common=True)


@skill(r"(?:flip|toss|throw)(?: a| the)? coin|heads or tails")
def _coin(skills: Skills, match: re.Match[str]) -> Reply:
    side = skills.rng.choice(("Heads", "Tails"))
    return Reply(f"{side}!", "excited", common=True)


@skill(
    r"(?:roll|throw)(?: a| the| some)? ?(two|three|four|five|six|\d)? ?(?:(\d+|four|six|eight|ten|twelve|twenty)[ -]sided )?(?:dice|die)"
)
def _dice(skills: Skills, match: re.Match[str]) -> Reply | None:
    count = int(parse_number(match.group(1) or "one") or 1)
    sides = int(parse_number(match.group(2) or "six") or 6)
    if not (1 <= count <= 6 and 2 <= sides <= 1000):
        return None
    rolls = [skills.rng.randint(1, sides) for _ in range(count)]
    if count == 1:
        return Reply(f"You rolled a {rolls[0]}!", "excited")
    return Reply(f"{spoken_list(map(str, rolls))}. That makes {sum(rolls)}!", "excited")


@skill(
    r"(?:how are you|how are you (?:doing|feeling)|how do you feel|are you (?:okay|ok|happy))(?: today)?"
)
def _how_are_you(skills: Skills, match: re.Match[str]) -> Reply:
    lines = {
        "happy": ("I feel good! My tail would be wagging if I had one.", "happy"),
        "excited": ("I feel amazing! I have so much energy!", "excited"),
        "sleepy": ("A bit sleepy. But I'm happy you're here.", "sleepy"),
        "grumpy": ("A little grumpy. A nice word would help.", "grumpy"),
    }
    label = skills.mood.label if skills.settings.moods else "happy"
    return Reply(*lines[label], common=True)


@skill(r"(?:what(?:'s| is) your name|who are you|what are you)")
def _who(skills: Skills, match: re.Match[str]) -> Reply:
    name = skills.settings.robot_name
    return Reply(f"I'm {name}, a little AI robot pup. I live in this box!", "proud")
