"""Simulation helpers: fake providers, fake network/battery, eye PNG rendering.

The simulator runs the same Robot, Conversation and skills as the real robot. Only
the outside world (clocks, hardware, online services) is replaced, so a scripted
simulation is deterministic and needs no Pi, microphone or API key.
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from . import errors
from .apps import ToolCall
from .battery import BatteryReading
from .chatgpt import ChatGPT
from .clock import Clock
from .dsp import Clip
from .errors import ServiceError
from .face import Face, H, W
from .openrouter import Account


def _error_kind(value: Any) -> str:
    if isinstance(value, str) and value.lower() in errors.SPOKEN:
        return value.lower()
    return errors.UNAVAILABLE


class MockAI:
    """A deterministic AI provider for the simulator and tests.

    ``scripts`` is a list of turns. A turn can be a plain reply string, or a dict:
    ``{"transcript": ..., "reply": ..., "error": "timeout", "transcribe_error": ...,
    "tts_error": ..., "tool": {"name": ..., "arguments": {...}}}``.
    Scripts are consumed in order; after the last one, MockAI
    replies with ``[happy] You said: <text>``.
    """

    def __init__(
        self,
        scripts: list[Any] | None = None,
        *,
        transcript: str = "hello",
        delay: float = 0.0,
        chunk_size: int = 12,
        clock: Clock | None = None,
    ):
        self.account = Account()
        self.gpt = ChatGPT()
        self.refused = self.plan_full = False
        self.gpt_model: Any = lambda: ""
        self.thinking: Any = lambda: "auto"
        self.smarter = False  # is there a smarter model for hard questions?
        self.deep: list[bool] = []  # which questions went to it
        self.searched: list[str] = []
        self.brain: Any = lambda: "free"
        self.limit: Any = lambda: 5.0
        self.seconds = 0.0  # how long a spoken line takes; 0 is one short sound
        self.scripts = [
            ({"reply": item} if isinstance(item, str) else dict(item)) for item in (scripts or [])
        ]
        self.transcript = transcript
        self.delay = delay
        self.chunk_size = chunk_size
        self.clock = clock
        self.messages: list[list[dict[str, str]]] = []
        self.transcribed: list[bytes] = []
        self.spoken: list[str] = []
        self.replies: list[str] = []
        self.last_reply = ""
        self.tts_error: str | None = None
        self.stt_error: str | None = None
        self.llm_error: str | None = None
        self._pending: dict[str, Any] | None = None
        self._pending_tts_error: str | None = None

    def _next(self) -> dict[str, Any]:
        return self.scripts.pop(0) if self.scripts else {}

    def transcribe(self, wav: bytes) -> str:
        self.transcribed.append(wav)
        if self.stt_error:
            raise ServiceError(_error_kind(self.stt_error), "stt")
        script = self._next()
        kind = script.get("transcribe_error")
        if kind:
            raise ServiceError(_error_kind(kind), "stt")
        self._pending = script
        return str(script.get("transcript", self.transcript))

    def can_search(self) -> bool:
        return True

    def can_think(self) -> bool:
        return self.smarter

    def search(
        self, question: str, instructions: str, *, deep: bool = False
    ) -> tuple[str, list[list[str]]]:
        self.searched.append(question)
        text = "It is sunny, 21 degrees."
        if deep:
            text = f"# {question}\n\nThe short answer is yes.\n\n## Why\n\n- One good reason\n"
        return text, [["Example weather", "https://example.com/weather"]]

    def stream(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        *,
        deep: bool = False,
    ) -> Iterator[str | ToolCall]:
        self.messages.append(list(messages))
        self.deep.append(deep)
        if self.llm_error:
            raise ServiceError(_error_kind(self.llm_error), "llm")
        if self._pending is not None:
            script, self._pending = self._pending, None
        else:
            script = self._next()
        kind = script.get("error")
        if kind:
            raise ServiceError(_error_kind(kind), "llm")
        if script.get("tts_error"):
            self._pending_tts_error = str(script["tts_error"])
        call = script.get("tool")
        if call and tools and messages[-1].get("role") != "tool":
            self.scripts.insert(0, {key: script[key] for key in script if key != "tool"})
            yield ToolCall("call-1", call["name"], call.get("arguments", {}))
            return
        user = next((m["content"] for m in reversed(messages) if m.get("role") == "user"), "")
        reply = str(script.get("reply") or f"[happy] You said: {user}")
        self.last_reply = reply
        self.replies.append(reply)
        for start in range(0, len(reply), max(self.chunk_size, 1)):
            piece = reply[start : start + self.chunk_size]
            if self.delay > 0:
                if self.clock is not None:
                    self.clock.sleep(self.delay)
                else:
                    time.sleep(self.delay)
            yield piece

    def speak(self, text: str, voice: str = "", rate: float = 1.0, feeling: str = "") -> Clip:
        if self.tts_error:
            raise ServiceError(_error_kind(self.tts_error), "tts")
        if self._pending_tts_error:
            kind, self._pending_tts_error = self._pending_tts_error, None
            raise ServiceError(_error_kind(kind), "tts")
        self.spoken.append(text)
        from . import sounds

        return sounds.render("listen")

    def prewarm(self) -> None:
        return

    def has_chat_key(self) -> bool:
        return True

    def has_key(self) -> bool:
        return True

    def unblock(self) -> None:
        self.plan_full = False
        self.llm_error = None
        self.stt_error = None
        self.tts_error = None


class SimWifi:
    """Always-online fake WiFi commands for the simulator."""

    def __init__(self, online: bool = True, name: str = "sim-wifi"):
        self.is_online = online
        self.name: str | None = name
        self.saved = {name}

    def saved_networks(self) -> set[str]:
        return set(self.saved)

    def internet_ok(self) -> bool:
        return self.is_online

    def current_network(self) -> str | None:
        return self.name if self.is_online else None

    def scan(self) -> list[Any]:
        return []

    def start_hotspot(self) -> str:
        return ""

    def stop_hotspot(self) -> None:
        self.name = None

    def connect(self, name: str, password: str) -> str:
        if password.startswith("wrong"):
            return "password"
        self.name = name
        self.is_online = True
        return ""

    def forget(self) -> None:
        self.name, self.is_online = None, False

    def bars(self) -> int:
        return 3

    def remember(self, name: str, password: str) -> bool:
        self.saved.add(name)
        return True

    def remove(self, name: str) -> None:
        self.saved.discard(name)


class SimBattery:
    """A configurable battery; can supply a list of readings for a scripted day."""

    def __init__(
        self,
        percent: float = 80.0,
        plugged: bool = False,
        readings: list[tuple[float, bool]] | None = None,
    ):
        self.readings = list(readings or [])
        self.percent = percent
        self.plugged = plugged

    def read(self) -> BatteryReading:
        if self.readings:
            percent, plugged = self.readings.pop(0)
            self.percent, self.plugged = percent, plugged
        return BatteryReading(percent=self.percent, plugged=self.plugged)


def fixture_audio(seconds: float = 0.8, amplitude: int = 6000, freq: float = 220.0) -> Any:
    """Speech-like test audio: a tone loud enough for the voice detector."""
    import numpy as np

    from . import config

    rate = config.MIC_SAMPLE_RATE
    t = np.arange(int(rate * seconds)) / rate
    wave = np.sin(2 * np.pi * freq * t) * amplitude
    return wave.astype(np.int16)


def preview_frames(
    state: str,
    emotion: str = "happy",
    *,
    times: tuple[float, ...] = (0.0, 0.3, 0.8, 1.5),
    data: dict[str, Any] | None = None,
    seed: int = 3,
) -> list[tuple[Any, Any]]:
    face = Face(seed=seed)
    face.set_emotion(emotion)
    face.set_state(state, 0.0, **(data or {}))
    return [face.frame(now) for now in times]


def render_frames(
    directory: Path | str,
    states: list[str] | None = None,
    *,
    emotions: tuple[str, ...] = ("happy",),
    times: tuple[float, ...] = (0.0, 0.4, 1.2),
) -> list[Path]:
    """Render both eye displays side by side to PNG files for review."""
    from PIL import Image

    target = Path(directory)
    target.mkdir(parents=True, exist_ok=True)
    wanted = states or [
        "idle",
        "listening",
        "thinking",
        "speaking",
        "asleep",
        "waking",
        "boot",
        "goodbye",
        "wifi_error",
        "wifi_setup",
        "wifi_try",
        "press_dial",
        "setup_needed",
        "error",
        "low_battery",
        "battery",
        "charging",
        "clock",
        "timer",
        "alarm",
        "level",
        "muted",
        "words",
        "menu",
        "power_off",
        "updating",
    ]
    written: list[Path] = []
    for state in wanted:
        for emotion in emotions if state in ("idle", "speaking") else ("happy",):
            data = _sample_data(state)
            try:
                frames = preview_frames(state, emotion, times=times, data=data)
            except ValueError:
                continue
            left, right = frames[-1]
            sheet = Image.new("1" if left.mode == "1" else "L", (W * 2 + 4, H), 0)
            sheet.paste(left.convert(sheet.mode), (0, 0))
            sheet.paste(right.convert(sheet.mode), (W + 4, 0))
            suffix = f"_{emotion}" if state in ("idle", "speaking") else ""
            path = target / f"{state}{suffix}.png"
            sheet.save(path)
            written.append(path)
    return written


def _sample_data(state: str) -> dict[str, Any]:
    samples: dict[str, dict[str, Any]] = {
        "wifi_setup": {"ssid": "Yamper Setup", "password": ""},
        "words": {"left": "K7", "right": "M4"},
        "menu": {"left": "Wake word", "right": "Hey Yamper"},
        "battery": {"percent": 64, "charging": False},
        "charging": {"percent": 64},
        "low_battery": {"percent": 12},
        "clock": {"text": "09:30"},
        "timer": {"seconds": 125},
        "alarm": {"label": "Wake up"},
        "level": {"percent": 70},
        "power_off": {"seconds": 12},
    }
    return samples.get(state, {})


def write_eye_sheet(directory: Path | str) -> Path:
    """A quick contact sheet of the main expressions, for docs and review."""
    from PIL import Image

    target = Path(directory)
    target.mkdir(parents=True, exist_ok=True)
    names = ["idle", "listening", "thinking", "speaking", "asleep", "error", "wifi_error"]
    tiles = []
    for name in names:
        left, right = preview_frames(name, times=(0.4,))[0]
        tile = Image.new("L", (W * 2 + 4, H), 0)
        tile.paste(left.convert("L"), (0, 0))
        tile.paste(right.convert("L"), (W + 4, 0))
        tiles.append(tile)
    sheet = Image.new("L", ((W * 2 + 4), (H + 4) * len(tiles)), 0)
    for index, tile in enumerate(tiles):
        sheet.paste(tile, (0, index * (H + 4)))
    path = target / "eyes.png"
    sheet.save(path)
    return path


__all__ = [
    "MockAI",
    "SimBattery",
    "SimWifi",
    "fixture_audio",
    "preview_frames",
    "render_frames",
    "write_eye_sheet",
]
