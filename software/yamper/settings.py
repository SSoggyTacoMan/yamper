"""Settings the owner can change while Yamper runs, by voice, with the dial or on the website.

Defaults come from ``software/.env`` (see ``config.py``). Changes are stored in
``settings.json`` in the state directory, so the ``.env`` file is never edited
for them and an update cannot overwrite them.
"""

from __future__ import annotations

import re
import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from . import config
from .clock import load_timezone
from .state import JsonFile, state_dir
from .wake import CHOICES

_COLOR = re.compile(r"#[0-9a-f]{6}")


class SettingError(ValueError):
    """A value was refused; the message is meant for the owner."""


@dataclass(frozen=True)
class Setting:
    name: str
    label: str
    kind: type
    default: Any
    group: str
    minimum: float | None = None
    maximum: float | None = None
    choices: tuple[str, ...] | None = None
    help: str = ""
    kind_of: str = ""  # "color" for a text that must be a colour
    longest: int = 60


def _definitions(cfg: config.Config) -> list[Setting]:
    return [
        Setting("owner_name", "Your name", str, cfg.owner_name, "You"),
        Setting(
            "timezone",
            "Timezone",
            str,
            cfg.timezone,
            "You",
            help="For example Europe/Amsterdam. Empty uses the clock of the Pi.",
        ),
        Setting("robot_name", "Robot name", str, cfg.robot_name, "Personality"),
        Setting("playful", "Playful extras", bool, True, "Personality", help="Jokes and barks."),
        Setting(
            "moods",
            "Moods",
            bool,
            True,
            "Personality",
            help="Energy and mood change with the time of day, battery and attention.",
        ),
        Setting(
            "learn_from_chat",
            "Learn from conversations",
            bool,
            cfg.learn_from_chat,
            "Personality",
            help='Remember simple facts such as "I like dinosaurs" without being asked.',
        ),
        Setting(
            "wishes",
            "How Yamper should be",
            str,
            "",
            "Personality",
            help="In your own words. It becomes part of the instructions for the AI.",
            longest=600,
        ),
        Setting(
            "talk_length",
            "Length of answers",
            str,
            "normal",
            "Personality",
            choices=("short", "normal", "long"),
        ),
        Setting(
            "web",
            "Look things up on the web",
            bool,
            True,
            "AI",
            help="A search costs about a cent, and counts for the monthly limit.",
        ),
        Setting(
            "when_docked",
            "While charging",
            str,
            "clock",
            "Eyes and light",
            choices=("clock", "eyes", "sleep"),
            help="Show the time, stay awake with open eyes, or sleep as usual. Not at night.",
        ),
        Setting("volume", "Volume", int, cfg.volume, "Sound", 0, 100),
        Setting("muted", "Muted", bool, False, "Sound"),
        Setting("sounds", "Sound effects", bool, cfg.sounds, "Sound"),
        Setting(
            "tts_voice",
            "Voice",
            str,
            cfg.tts_voice,
            "Sound",
            help="Voice name of the speech provider. Empty uses its default.",
        ),
        Setting(
            "brain",
            "Brain",
            str,
            cfg.brain,
            "AI",
            choices=(*config.BRAINS, config.CHATGPT),
            help="Which model answers through OpenRouter, or the owner's ChatGPT plan.",
        ),
        Setting(
            "gpt_model",
            "ChatGPT model",
            str,
            "",
            "AI",
            help="Which model of the ChatGPT plan answers. Empty takes the first one.",
        ),
        Setting(
            "thinking",
            "Thinking",
            str,
            "auto",
            "AI",
            choices=("auto", "quick", "deep"),
            help="Automatic answers quickly, and takes a smarter model or more time when needed.",
        ),
        Setting(
            "monthly_limit",
            "Monthly limit in dollars",
            float,
            cfg.monthly_limit,
            "AI",
            0.5,
            1000,
            help="Chatting through OpenRouter stops when this month has cost this much.",
        ),
        Setting("case_color", "Colour of the case", str, "#ec5a22", "Looks", kind_of="color"),
        Setting("dial_color", "Colour of the dial", str, "#f6ead2", "Looks", kind_of="color"),
        Setting("speech_rate", "Speaking speed", float, cfg.speech_rate, "Sound", 0.5, 2.0),
        Setting(
            "talk_mode",
            "Button",
            str,
            cfg.talk_mode,
            "Conversation",
            choices=("auto", "hold", "toggle"),
            help="auto: hold to talk, or tap once and just speak.",
        ),
        Setting(
            "wake_word",
            "Wake word, only while charging",
            str,
            cfg.wake_word,
            "Conversation",
            choices=CHOICES,
            help="Say it, wait for the sound, then talk. The microphone is then always open "
            "while the charger is connected, and the button light blinks every two seconds. "
            "Sound stays on Yamper until it hears the wake word.",
        ),
        Setting(
            "follow_up_seconds",
            "Keep listening after a reply (seconds)",
            float,
            cfg.follow_up_seconds,
            "Conversation",
            0,
            30,
            help="0 turns this off. The button light is on while Yamper listens.",
        ),
        Setting("brightness", "Eye brightness", int, cfg.brightness, "Eyes and light", 1, 100),
        Setting("led_effects", "Button light effects", bool, cfg.led_effects, "Eyes and light"),
        Setting(
            "idle_dim_seconds",
            "Dim the eyes after (seconds)",
            float,
            cfg.idle_dim_seconds,
            "Sleep",
            0,
            86400,
            help="0 never dims.",
        ),
        Setting(
            "idle_sleep_seconds",
            "Fall asleep after (seconds)",
            float,
            cfg.idle_sleep_seconds,
            "Sleep",
            0,
            86400,
            help="The eyes turn off. 0 never sleeps.",
        ),
        Setting(
            "idle_shutdown_minutes",
            "Power off after (minutes)",
            float,
            cfg.idle_shutdown_minutes,
            "Sleep",
            0,
            10080,
            help="0 never powers off. Yamper warns first, and not while charging.",
        ),
    ]


class Settings:
    def __init__(self, store: JsonFile | None = None, cfg: config.Config | None = None):
        self._store = store or JsonFile(state_dir() / "settings.json")
        self.definitions = {item.name: item for item in _definitions(cfg or config.load_config())}
        self._lock = threading.RLock()
        self._values: dict[str, Any] = {}
        self._listeners: list[Callable[[str, Any], None]] = []
        for name, value in self._store.load().items():
            try:
                self._values[name] = self.validate(name, value)
            except SettingError:
                continue  # removed or invalid since it was written

    def __getattr__(self, name: str) -> Any:
        definitions = self.__dict__.get("definitions", {})
        if name not in definitions:
            raise AttributeError(name)
        with self._lock:
            return self._values.get(name, definitions[name].default)

    def validate(self, name: str, value: Any) -> Any:
        definition = self.definitions.get(name)
        if definition is None:
            raise SettingError(f"Unknown setting: {name}")
        if definition.kind is bool:
            if not isinstance(value, bool):
                raise SettingError(f"{definition.label} must be on or off.")
            return value
        if definition.kind is str:
            if not isinstance(value, str):
                raise SettingError(f"{definition.label} must be text.")
            text = " ".join(value.split())[: definition.longest]
            if definition.choices and text not in definition.choices:
                raise SettingError(
                    f"{definition.label} must be one of: {', '.join(definition.choices)}."
                )
            if definition.kind_of == "color":
                text = text.lower()
                if not _COLOR.fullmatch(text):
                    raise SettingError(f"{definition.label} must look like #ec5a22.")
            if name == "timezone" and text and load_timezone(text) is None:
                raise SettingError(f"Unknown timezone: {text}")
            if name == "robot_name" and not text:
                raise SettingError("The robot needs a name.")
            return text
        if isinstance(value, bool) or not isinstance(value, (int, float, str)):
            raise SettingError(f"{definition.label} must be a number.")
        try:
            number = float(value)
        except ValueError:
            raise SettingError(f"{definition.label} must be a number.") from None
        low, high = definition.minimum, definition.maximum
        if not (low is None or number >= low) or not (high is None or number <= high):
            raise SettingError(f"{definition.label} must be between {low:g} and {high:g}.")
        return round(number) if definition.kind is int else number

    def update(self, changes: dict[str, Any]) -> dict[str, Any]:
        """Validate everything first, so a form is applied completely or not at all."""
        valid = {name: self.validate(name, value) for name, value in changes.items()}
        with self._lock:
            changed = {name: value for name, value in valid.items() if getattr(self, name) != value}
            self._values.update(changed)
            if changed:
                self._store.save(self._values)
        for name, value in changed.items():
            for listener in self._listeners:
                listener(name, value)
        return changed

    def set(self, name: str, value: Any) -> None:
        self.update({name: value})

    def on_change(self, listener: Callable[[str, Any], None]) -> None:
        self._listeners.append(listener)

    def as_dict(self) -> dict[str, Any]:
        return {name: getattr(self, name) for name in self.definitions}

    def reset(self) -> None:
        with self._lock:
            self._values.clear()
            self._store.delete()
        for name in self.definitions:
            for listener in self._listeners:
                listener(name, getattr(self, name))
