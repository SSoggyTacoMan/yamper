"""State for one authenticated voice connection. Persistence is opt-in."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from threading import Lock, RLock
from typing import Any

from yamper import config, persona, skills
from yamper.clock import Clock
from yamper.history import trim_history
from yamper.link import fact_id
from yamper.memory import Memory, from_speaker
from yamper.mood import Mood
from yamper.settings import Settings
from yamper.skills import Handler, Reply, Skills, normalise
from yamper.state import JsonFile
from yamper.timers import Timers
from yamper.toolbox import Reports

from . import schedule
from .countdown import duration_seconds, timer_request

PREFERENCES = (
    "robot_name",
    "timezone",
    "speech_rate",
    "tts_voice",
    "talk_length",
    "playful",
    "moods",
    "case_color",
    "dial_color",
)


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
    def __init__(
        self,
        directory: Path | None = None,
        clock: Clock | None = None,
        profile_lock: Lock | None = None,
        lock: RLock | None = None,
    ):
        # Provider workers and the dashboard share this session. Keep all disk
        # and memory edits together. No lock is held during a provider request.
        # A shared lock orders this load after a previous session's last edit.
        self.lock = lock or RLock()
        self.revision = 0
        self.chat_revision = 0
        self.profile = JsonFile(directory / "v2-profile.json", profile_lock) if directory else None
        with self.lock:
            saved = self.profile.load() if self.profile else {}
        cfg = config.Config(
            robot_name=config.ROBOT_NAME,
            timezone=config.TIMEZONE,
            learn_from_chat=False,
            speech_rate=config.SPEECH_RATE,
            tts_voice=config.TTS_VOICE,
        )
        super().__init__(
            settings=Settings(
                SessionStore(
                    {
                        "owner_name": saved.get("name", ""),
                        "wishes": saved.get("wishes", ""),
                        "talk_length": "short",
                    }
                ),
                cfg,
            ),
            memory=Memory(SessionStore({"facts": saved.get("facts", [])}), clock),
            mood=Mood(SessionStore(), clock),
            timers=Timers(SessionStore(), clock),
            device=Link(),
            clock=clock,
        )
        self.reports = Reports(SessionStore(), clock)
        self.history: list[dict[str, str]] = []
        self.last_used = self.clock.monotonic()
        self.battery_mv = 0
        self.levels: Levels | None = None
        self.scheduled = False
        self.talks = 0

    def invoke(self, handler: Handler, match: re.Match[str]) -> Reply | None:
        if handler is skills._battery and self.battery_mv:
            return Reply(
                f"My battery reads {self.battery_mv / 1000:.2f} volts. "
                "I can't tell if I'm charging."
            )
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
        if handler is skills._remind_in and not duration_seconds(match["duration"]):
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
        self.chat_revision += 1
        self.history.clear()
        self.last_reply = ""
        self._question = None

    def expired(self) -> bool:
        return self.clock.monotonic() - self.last_used > config.CONVERSATION_TIMEOUT

    def forget_profile(self) -> None:
        with self.lock:
            if self.profile:
                self.profile.delete()
            self.clear_chat()
            self.memory.forget_everything()
            self.reports.clear()
            self.settings.update({"owner_name": "", "wishes": ""})
            self.mood.reset()
            self.talks = 0
            self.revision += 1

    def profile_data(self) -> dict[str, Any]:
        data = {"name": self.settings.owner_name, "facts": self.memory.facts}
        if self.settings.wishes:
            data["wishes"] = self.settings.wishes
        return data

    def save_profile(self, before: dict[str, Any]) -> None:
        data = self.profile_data()
        if before == data:
            return
        if self.profile and not self.profile.save(data):
            self.settings.update({"owner_name": before["name"], "wishes": before.get("wishes", "")})
            self.memory = Memory(SessionStore({"facts": before["facts"]}), self.clock)
            raise OSError("Profile write failed")
        self.revision += 1

    def private_fields(self) -> dict[str, Any]:
        with self.lock:
            facts = []
            if self.settings.owner_name:
                facts.append(["name", f"Your name is {self.settings.owner_name}"])
            for fact in reversed(self.memory.facts):
                line = from_speaker(fact)
                facts.append([fact_id(fact), line[:1].upper() + line[1:]])
            return {
                "owner_name": self.settings.owner_name,
                "wishes": self.settings.wishes,
                "facts": facts,
                "memory": self.profile_data(),
            }

    def edit_profile(self, action: str, data: dict[str, Any]) -> dict[str, Any] | None:
        """Return a single undo snapshot only when something was removed."""
        with self.lock:
            before = self.profile_data()
            if action == "personal":
                if not data or data.keys() - {"owner_name", "wishes"}:
                    raise ValueError
                self.settings.update(data)
            elif action == "learn":
                if not isinstance(data["text"], str) or not normalise(data["text"]):
                    raise ValueError
                self.memory.remember(data["text"][:200])
            elif action == "forget":
                if data["id"] == "name":
                    if not self.settings.owner_name:
                        raise ValueError
                    self.settings.set("owner_name", "")
                else:
                    fact = next((f for f in self.memory.facts if fact_id(f) == data["id"]), None)
                    if fact is None or not self.memory.forget_exactly(fact):
                        raise ValueError
            else:
                raise ValueError
            self.save_profile(before)
            self.clear_chat()
            return before if action == "forget" else None

    def undo_forget(self, revision: int, snapshot: dict[str, Any]) -> None:
        with self.lock:
            if revision != self.revision:
                raise ValueError
            before = self.profile_data()
            self.settings.set("owner_name", snapshot["name"])
            self.memory = Memory(SessionStore({"facts": snapshot["facts"]}), self.clock)
            self.save_profile(before)
            self.clear_chat()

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
        with self.lock:
            return self._local(text, remaining, levels, slots, elapsed)

    def _local(
        self,
        text: str,
        remaining: int | None,
        levels: Levels | None,
        slots: tuple[schedule.Slot, ...] | None,
        elapsed: float,
    ) -> tuple[Reply | None, Command | None]:
        if self.expired():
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

        before = self.profile_data()
        reply = self.handle(text)
        try:
            if reply and reply.action == "forget_everything":
                self.forget_profile()
            else:
                self.save_profile(before)
        except OSError:
            return Reply("I couldn't save that change to disk.", "confused"), None
        if not reply:
            return None, None
        if slots is not None:
            try:
                operation = schedule.change(self.timers, slots, self.clock.time())
            except ValueError as exc:
                return Reply(str(exc), "confused"), None
            if operation:
                return reply, Command(*operation)
        if not reply.listen and sentence.startswith("forget "):
            self.clear_chat()

        if levels:
            s = self.settings
            if (s.volume, s.muted) != (levels.volume, levels.muted):
                return reply, Command("sound", f"{s.volume} {int(s.muted)}")
            if s.brightness != levels.brightness:
                return reply, Command("light", str(s.brightness))
        return reply, None

    def messages(self, text: str, apps: str = "") -> list[dict[str, Any]]:
        with self.lock:
            return self._messages(text, apps)

    def _messages(self, text: str, apps: str) -> list[dict[str, Any]]:
        prompt = persona.build_prompt(
            self.settings.robot_name,
            owner=self.settings.owner_name,
            now=self.now(),
            mood_hint=self.mood.prompt_hint if self.settings.moods else "",
            playful=self.settings.playful,
            wishes=self.settings.wishes,
            memory_notes=self.memory.prompt_notes(),
            length=self.settings.talk_length,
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
        self.talks += 1
        if chat:
            self.history = trim_history(
                [
                    *self.history,
                    {"role": "user", "content": text},
                    {"role": "assistant", "content": spoken},
                ]
            )
