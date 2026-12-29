"""State for one authenticated voice connection. Only explicit memories may outlive it."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from yamper import config, persona, skills
from yamper.clock import Clock
from yamper.history import trim_history
from yamper.memory import Memory
from yamper.mood import Mood
from yamper.settings import Settings
from yamper.skills import Handler, Reply, Skills, normalise
from yamper.state import JsonFile
from yamper.timers import Timers
from yamper.toolbox import Reports

from . import schedule
from .countdown import duration_seconds, timer_request


@dataclass(frozen=True)
class Levels:
    volume: int
    muted: bool
    brightness: int


@dataclass(frozen=True)
class Command:
    name: str
    value: str = ""


class SessionStore(JsonFile):
    """Use V1 state objects without opening the Pi's local files."""

    def __init__(self, initial: dict[str, Any] | None = None):
        self.data = initial or {}

    def load(self) -> dict[str, Any]:
        return self.data

    def save(self, data: dict[str, Any]) -> bool:
        self.data = data
        return True

    def delete(self) -> None:
        self.data = {}


class Link:
    def battery(self) -> None:
        return None

    def wifi_name(self) -> None:
        return None

    def online(self) -> bool:
        return True

    def usage_line(self) -> str:
        return "I can't see your usage from this device yet."


class Companion(Skills):
    def __init__(self, directory: Path | None = None, clock: Clock | None = None):
        self.profile = JsonFile(directory / "v2-profile.json") if directory else None
        saved = self.profile.load() if self.profile else {}
        cfg = config.Config(
            robot_name=config.ROBOT_NAME, timezone=config.TIMEZONE, learn_from_chat=False
        )
        super().__init__(
            settings=Settings(SessionStore({"owner_name": saved.get("name", "")}), cfg),
            memory=Memory(SessionStore({"facts": saved.get("facts", [])}), clock),
            mood=Mood(SessionStore(), clock),
            timers=Timers(SessionStore(), clock),
            device=Link(),
            clock=clock,
        )
        self.reports = Reports(SessionStore(), clock)
        self.history: list[dict[str, str]] = []
        self.last_used = self.clock.monotonic()
        self.levels: Levels | None = None
        self.scheduled = False

    def invoke(self, handler: Handler, match: re.Match[str]) -> Reply | None:
        # Keep Pi-only requests out of both the model and the bridge host.
        if handler in (skills._shutdown, skills._reboot, skills._settings_page):
            return Reply("That control isn't available on this build.", "confused")
        if not self.scheduled and handler in (
            skills._set_timer,
            skills._timer_without_time,
            skills._set_alarm,
            skills._remind_in,
            skills._remind_at,
            skills._cancel_timer,
            skills._list_timers,
        ):
            return Reply("I can run one countdown. Try saying set a timer for five minutes.")
        if handler is skills._set_timer and duration_seconds(match[1]) is None:
            return Reply("Try one duration, like five minutes.")
        if handler is skills._remind_in and not any(
            duration_seconds(part) for part in match.groups()
        ):
            return Reply("Try one duration, like five minutes.")
        if (
            handler
            in (
                skills._volume_to,
                skills._louder,
                skills._quieter,
                skills._mute,
                skills._unmute,
                skills._brightness_to,
                skills._brightness_step,
                skills._sleep,
            )
            and not self.levels
        ):
            return Reply("This device doesn't support that control yet.")
        if handler is skills._help:
            return Reply(
                "Ask me a question, tell me something to remember, ask the time, "
                "roll dice, or set a timer. I can also change my volume and eye brightness.",
                "excited",
            )
        if handler is skills._wifi:
            return Reply("I'm connected to my voice bridge.")
        result = super().invoke(handler, match)
        if result and handler is skills._recall:
            result.speech = result.speech.removesuffix(" They are on my website.")
        if result and handler is skills._forget_last and result.speech.startswith("Okay,"):
            # The removed fact shouldn't be sent to TTS or available through repeat.
            result.speech = "Okay, I forgot the last thing."
        return result

    def clear_chat(self) -> None:
        self.history.clear()
        self.last_reply = ""
        self._question = None

    def forget_profile(self) -> None:
        self.clear_chat()
        self.memory.forget_everything()
        self.reports.clear()
        self.settings.set("owner_name", "")
        self.mood.reset()
        if self.profile:
            self.profile.delete()

    def defer_question(self) -> Callable[[], None]:
        """Only arm a confirmation after the device has received its question."""
        pending, self._question = self._question, None

        def arm() -> None:
            if pending:
                self._question = self.clock.monotonic() + skills.CONFIRM_SECONDS, pending[1]

        return arm

    def local(
        self,
        text: str,
        remaining: int | None,
        levels: Levels | None,
        slots: tuple[schedule.Slot, ...] | None = None,
        elapsed: float = 0,
    ) -> tuple[Reply | None, Command | None]:
        if self.clock.monotonic() - self.last_used > config.CONVERSATION_TIMEOUT:
            self.clear_chat()
        self.last_used = self.clock.monotonic()
        self.mood.tick(hour=self.now().hour)
        self.mood.on_talk(text)
        self.levels = levels
        if levels:
            self.settings.update(
                {"volume": levels.volume, "muted": levels.muted, "brightness": levels.brightness}
            )

        sentence = normalise(text)
        if sentence == "check my battery":
            text = "check the battery"
        if sentence in (
            "what sources did you use",
            "list sources",
            "read last report",
            "read my last report",
        ):
            self._question = None
            if not self.reports.items:
                return Reply("I haven't looked anything up in this conversation yet."), None
            latest = self.reports.items[-1]
            if "sources" in sentence:
                titles = [title[:100] for title, _ in latest["sources"][:5] if title]
                return Reply(". ".join(titles) or "No sources were returned."), None
            excerpt = re.sub(r"[#*_]", "", latest["text"]).strip()
            if len(excerpt) > 800:
                excerpt = excerpt[:800].rsplit(" ", 1)[0] + "…"
            return Reply(excerpt or "That report was empty."), None
        self.scheduled = slots is not None
        if slots is not None:
            # Never keep a second, drifting copy of the device's deadlines.
            self.timers = Timers(SessionStore(), self.clock)
            if slots and slots[0].seconds <= elapsed:
                return Reply("An alert is due. Please try again."), None
            schedule.mirror(self.timers, slots, self.clock.time() - elapsed)
        timer = timer_request(text, remaining) if slots is None else None
        if timer:
            self._question = None
            change = Command("timer", str(timer.seconds)) if timer.seconds is not None else None
            return Reply(timer.speech), change

        before = self.settings.owner_name, self.memory.facts
        reply = self.handle(text)
        if not reply:
            return None, None
        if slots is not None:
            try:
                operation = schedule.change(self.timers, slots, self.clock.time())
            except ValueError as exc:
                return Reply(str(exc), "confused"), None
            if operation:
                return reply, Command(*operation)
        if reply.action == "forget_everything":
            self.forget_profile()
        else:
            if not reply.listen and sentence.startswith("forget "):
                self.clear_chat()
            name, facts = self.settings.owner_name, self.memory.facts
            if (
                self.profile
                and before != (name, facts)
                and not self.profile.save({"name": name, "facts": facts})
            ):
                return Reply("I couldn't save that change to disk.", "confused"), None

        if levels:
            s = self.settings
            if (s.volume, s.muted) != (levels.volume, levels.muted):
                return reply, Command("sound", f"{s.volume} {int(s.muted)}")
            if s.brightness != levels.brightness:
                return reply, Command("light", str(s.brightness))
        return reply, None

    def messages(self, text: str, apps: str = "") -> list[dict[str, Any]]:
        prompt = persona.build_prompt(
            self.settings.robot_name,
            owner=self.settings.owner_name,
            now=self.now(),
            mood_hint=self.mood.prompt_hint,
            memory_notes=self.memory.prompt_notes(),
            length="short",
            apps=apps,
        )
        return [
            {"role": "system", "content": prompt},
            *self.history,
            {"role": "user", "content": text},
        ]

    def finish(self, text: str, spoken: str, *, chat: bool) -> None:
        self.last_used = self.clock.monotonic()
        self.last_reply = spoken
        if chat:
            self.history = trim_history(
                [
                    *self.history,
                    {"role": "user", "content": text},
                    {"role": "assistant", "content": spoken},
                ]
            )
