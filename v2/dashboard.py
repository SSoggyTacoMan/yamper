"""Opt-in client for the existing V1 household WebSocket. One identity per bridge."""

from __future__ import annotations

import asyncio
import json
import math
import re
import secrets
from collections.abc import Awaitable, Callable
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from websockets.asyncio.client import ClientConnection, connect
from websockets.asyncio.server import ServerConnection
from websockets.exceptions import WebSocketException
from yamper import persona
from yamper.apps import TOOLS, OwnTool
from yamper.sealed import Seal, SealError
from yamper.state import JsonFile

from . import schedule
from .companion import PREFERENCES, Companion

# Explicit list. New V1 tools must be reviewed before they can be enabled here.
READS = (
    "calendar_read",
    "todo_read",
    "notes_find",
    "notes_read",
    "messages_read",
    "mail_read",
    "files_find",
    "files_read",
    "github_read",
    "issues_read",
)
STATES = (
    "offline",
    "idle",
    "listening",
    "thinking",
    "speaking",
    "error",
    "alarm",
    "searching",
    "reading",
    "writing",
)
MODES = ("auto", "hold", "toggle")
MENU_ITEMS = ("Timer", "Talk", "Follow", "Eyes", "Sleep", "Pair", "Exit")


def canonical_origin(origin: str) -> str:
    url = urlsplit(origin)
    host = url.hostname
    if not host:
        raise ValueError("Invalid site origin.")
    if ":" in host:
        host = f"[{host}]"
    netloc = host + (f":{url.port}" if url.port is not None else "")
    return url._replace(scheme=url.scheme.lower(), netloc=netloc).geturl()


@dataclass(frozen=True)
class Prompt:
    number: int
    text: str
    aloud: bool
    repeat: bool
    token: str = ""


@dataclass(frozen=True)
class Site:
    origin: str
    directory: Path
    reads: tuple[str, ...] = ()
    share_memory: bool = False
    household_chat: bool = False
    share_timers: bool = False
    removal: asyncio.Event = field(default_factory=asyncio.Event, init=False, compare=False)

    def __post_init__(self) -> None:
        url = urlsplit(self.origin)
        if (
            not url.hostname
            or url.username is not None
            or url.path
            or url.query
            or url.fragment
            or url.port == 0
            or not (
                url.scheme == "https"
                or (url.scheme == "http" and url.hostname in ("127.0.0.1", "::1"))
            )
        ):
            raise ValueError("Use an HTTPS site origin or an HTTP loopback origin without a path.")
        object.__setattr__(self, "origin", canonical_origin(self.origin))
        if set(self.reads) - set(READS):
            raise ValueError("Unsupported app tool.")
        if self.household_chat and not self.share_memory:
            raise ValueError("--household-chat requires --share-memory; chat can recall facts.")
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        if self.identity().get("wiped"):
            self.removal.set()

    def identity(self) -> dict[str, Any]:
        saved = self.store().load()
        if saved:
            try:
                origin = canonical_origin(str(saved.get("origin", "")))
            except ValueError:
                origin = ""
            if origin != self.origin:
                raise ValueError("Use a separate identity directory for each dashboard.")
        if "receipt" in saved:
            if saved.keys() != {"origin", "receipt"} or not re.fullmatch(
                "[a-f0-9]{32}", str(saved["receipt"])
            ):
                raise ValueError("Invalid V2 removal receipt.")
            return {}
        if saved and not (
            re.fullmatch("[a-f0-9]{24}", str(saved.get("id", "")))
            and re.fullmatch("[A-Za-z0-9_-]{43}", str(saved.get("secret", "")))
            and type(saved.get("paired")) is bool
            and type(saved.get("wiped", False)) is bool
            and ("cleaned" not in saved or type(saved["cleaned"]) is bool)
            and ("met" not in saved or type(saved["met"]) is int)
            and ("talks" not in saved or type(saved["talks"]) is int)
            and ("ticket" not in saved or re.fullmatch("[a-f0-9]{32}", str(saved["ticket"])))
        ):
            raise ValueError("Invalid V2 household identity.")
        return saved

    def store(self) -> JsonFile:
        return JsonFile(self.directory / "v2-household.json")

    def release(self, saved: dict[str, Any]) -> None:
        # A lost final reply must not strand a confirmed board. Keep no household credentials.
        if "ticket" in saved:
            # Keep the valid identity until the receipt is durable, but do not
            # leave a quarantined copy of household data behind.
            self.store().path.with_suffix(".corrupt").unlink(missing_ok=True)
            if not self.store().save({"origin": self.origin, "receipt": saved["ticket"]}):
                raise OSError
        else:
            self.store().delete()

    def connection(self, identity: dict[str, Any]) -> connect:
        key = f"Yamper {identity['id']}.{identity['secret']}"
        url = urlsplit(self.origin)
        endpoint = url._replace(
            scheme="wss" if url.scheme == "https" else "ws", path="/api/device"
        ).geturl()
        return connect(
            endpoint,
            additional_headers={"Authorization": key},
            compression=None,
            max_size=65536,
            open_timeout=10,
            close_timeout=1,
        )

    @staticmethod
    def check_cleanup(saved: dict[str, Any], memory_dir: Path | None) -> str | None:
        # A ticket must not follow a change of --memory-dir across a restart.
        path = str(memory_dir.resolve()) if memory_dir else None
        if "cleanup" in saved and saved["cleanup"] != path:
            raise ValueError("Restart with the original memory directory.")
        return path

    def finish_cleanup(self, saved: dict[str, Any], memory_dir: Path | None) -> None:
        if not saved.get("wiped") or "cleanup" not in saved:
            raise ValueError("No confirmed removal to finish.")
        self.check_cleanup(saved, memory_dir)
        if saved.get("cleaned"):
            return
        # Never use a file path from the saved identity as a deletion target.
        if memory_dir:
            JsonFile(memory_dir / "v2-profile.json").delete()
        JsonFile(self.directory / "v2-preferences.json").delete()
        done = dict(saved, cleaned=True)
        if not self.store().save(done):
            raise OSError
        saved.clear()
        saved.update(done)

    async def finish_removals(self, memory_dir: Path | None = None) -> None:
        """A wiped board no longer has Wi-Fi. Finish only previously confirmed removals."""
        last_cleanup_error = ""
        while True:
            await self.removal.wait()
            try:
                saved = self.identity()
                if saved.get("wiped") and "cleanup" in saved and not saved.get("cleaned"):
                    self.finish_cleanup(saved, memory_dir)
            except ValueError as exc:
                message = str(exc)
                if message != last_cleanup_error:
                    print(f"V2 removal cleanup will retry: {message}", flush=True)
                    last_cleanup_error = message
                await asyncio.sleep(5)
                continue
            except OSError:
                await asyncio.sleep(5)
                continue
            try:
                if saved.get("wiped"):
                    async with asyncio.timeout(30), self.connection(saved) as socket:
                        while True:
                            message = json.loads(await socket.recv())
                            if message.get("t") in ("gone", "code"):
                                self.release(saved)
                                break
                            if message.get("t") == "do" and message.get("do") == "wipe":
                                await socket.send(
                                    json.dumps({"t": "now", "a": [{"n": message["n"]}]})
                                )
                self.removal.clear()
                last_cleanup_error = ""
            except (OSError, WebSocketException, KeyError, TypeError, ValueError):
                await asyncio.sleep(5)


class Dashboard:
    def __init__(self, site: Site, device: ServerConnection, pup: Companion):
        self.site = site
        self.device = device
        self.pup = pup
        self.loop = asyncio.get_running_loop()
        self.store = site.store()
        self.identity = site.identity()
        talks = self.identity.get("talks", 0)
        if type(talks) is int and talks > 0:
            pup.talks = talks
        self.memory_dir = pup.profile.path.parent if pup.profile else None
        site.check_cleanup(self.identity, self.memory_dir)
        self.requested = asyncio.Event()

        self.socket: ClientConnection | None = None
        self.apps: frozenset[str] = frozenset()
        self.number = 0
        self.waiting: dict[int, asyncio.Future[Any]] = {}
        self.changes: dict[int, tuple[str, int | bool]] = {}
        self.interrupt: Callable[[], Awaitable[None]] | None = None
        self.extended = False
        self.interactive = False
        self.prompt: Prompt | None = None
        # Bumped when a memory edit cancels pending conversation work, so a
        # prompt being acknowledged cannot escape the invalidation.
        self.prompt_gen = 0
        self.prompt_until = 0.0
        self.lines: list[tuple[int, str, str, str]] = []
        self.line_id = 0
        self.chat_revision = pup.chat_revision
        self.agenda_revision: int | None = None
        self.alerts: dict[int, tuple[schedule.Slot, float]] = {}
        self.preferences = JsonFile(site.directory / "v2-preferences.json")
        self.allowed = (*PREFERENCES, "learn_from_chat") if site.share_memory else PREFERENCES
        for name, value in self.preferences.load().items():
            if name in self.allowed:
                with suppress(ValueError):
                    self.pup.settings.set(name, value)
        self.state: dict[str, Any] = {
            "version": "esp32-v2",
            "learn_from_chat": False,
            **{k: getattr(pup.settings, k) for k in self.allowed},
        }
        self.undo: tuple[float, int, dict[str, Any]] | None = None
        self.live: dict[str, Any] = {}
        self.menu_view: dict[str, Any] | None = None
        self.face = ("offline", "neutral")
        self.level_until = 0.0
        self.panel_sound: tuple[int, bool] | None = None
        self.ringing: str | None = None
        self.doing = ""
        self.saying = ""
        self.saying_owner: object | None = None
        self.watch = False
        self.seal = Seal()
        self.wipe: int | None = None
        self.ticketed = False
        self.dirty = True

    def panel(self, line: str) -> None:
        # Only bounded, non-personal device fields can cross to the dashboard.
        match = re.fullmatch(
            r"panel (\d{1,3}) ([01]) (\d{1,3}) ([012]) ([01]) ([0-9]) (\d{1,2})"
            r"(?: ([01]) (\d{1,5}) (\d{1,5})( v2)?)?",
            line,
        )
        if not match:
            raise ValueError
        volume, muted, light, mode, asleep, state, emotion = map(int, match.groups()[:7])
        if volume > 100 or not 1 <= light <= 100 or emotion >= len(persona.EMOTIONS):
            raise ValueError
        if self.identity.get("paired"):
            self.requested.set()
        if self.identity.get("wiped"):
            return
        sound = (volume, bool(muted))
        sound_changed = sound != self.panel_sound
        self.panel_sound = sound
        self.extended = match[8] is not None
        if self.extended:
            follow, dim, sleep = map(int, match.groups()[7:10])
            self.interactive = bool(match[11])
            if dim > 86400 or sleep > 86400:
                raise ValueError
            self.state.update(
                follow_up_seconds=8 if follow else 0,
                idle_dim_seconds=dim,
                idle_sleep_seconds=sleep,
            )
        self.state.update(
            volume=volume,
            muted=bool(muted),
            brightness=light,
            talk_mode=MODES[mode],
            asleep=bool(asleep),
        )
        name = "asleep" if asleep else STATES[state]
        if name != "alarm":
            self.ringing = None
        self.face = (name, persona.EMOTIONS[emotion])
        seen = bool(self.live)
        self.live = {
            "eyes": [
                "menu" if self.menu_view else name,
                persona.EMOTIONS[emotion],
                self.menu_view or {},
            ],
            "light": int(name == "listening"),
            # The site merges live fields; "" clears a finished find.
            "doing": "find" if name == "alarm" and self.ringing == "OVER HERE" else self.doing,
        }
        # A dial turn shows the level on the board's eyes for a moment; mirror it.
        if sound_changed and seen and name not in ("listening", "alarm") and not self.menu_view:
            self.level_until = self.loop.time() + 1
            self.live["eyes"] = ["muted" if muted else "level", self.face[1], {"percent": volume}]
        self.timer_eyes()
        self.dirty = True

    def timer_eyes(self) -> None:
        """The board counts down its next alert on the eyes; the site counts down itself."""
        if self.level_until and self.loop.time() >= self.level_until:
            self.level_until = 0
            if self.live.get("eyes", [""])[0] in ("level", "muted"):
                self.live["eyes"] = [
                    "menu" if self.menu_view else self.face[0],
                    self.face[1],
                    self.menu_view or {},
                ]
                self.dirty = True
        if not self.live or self.menu_view or self.level_until:
            return
        name, mood = self.face
        if self.live["eyes"][0] not in (name, "timer"):
            return
        if name not in ("idle", "offline", "error"):
            if self.live["eyes"][0] == "timer":
                self.live["eyes"] = [name, mood, {}]
            return
        remaining = min(
            (due - self.pup.clock.time() for _, due in self.alerts.values()), default=None
        )
        if remaining and remaining > 0:
            self.live["eyes"] = ["timer", mood, {"seconds": math.ceil(remaining)}]
        elif self.live["eyes"][0] == "timer":
            self.live["eyes"] = [name, mood, {}]

    def menu(self, shown: tuple[int, int, str, str] | None) -> None:
        if shown is None:
            self.menu_view = None
        else:
            self.menu_view = {"left": shown[2], "right": shown[3]}
            if shown[1] == 0:
                self.menu_view.update(at=shown[0], count=len(MENU_ITEMS))
            elif shown[1] == 1:
                self.menu_view["edit"] = True
        if self.live:
            self.live["eyes"] = [
                "menu" if shown else self.face[0],
                self.face[1],
                self.menu_view or {},
            ]
        if shown is None:
            self.timer_eyes()
        self.dirty = True

    def wifi(self, name: str) -> None:
        if self.state.get("wifi") != name:
            self.state["wifi"] = name
            self.dirty = True

    def work(self, label: str) -> None:
        self.doing = "" if label == "thinking" else label[:40]
        if self.live.get("doing") not in ("find", self.doing):
            self.live["doing"] = self.doing
            self.dirty = True

    def done(self, owner: object | None = None) -> None:
        if self.identity.get("met") and self.identity.get("talks") != self.pup.talks:
            self.identity["talks"] = self.pup.talks
            self.store.save(self.identity)
        if self.saying and (owner is None or owner is self.saying_owner):
            self.saying = ""
            self.saying_owner = None
            self.dirty = True
        if not self.doing:
            return
        self.doing = ""
        if self.live.get("doing") not in (None, "", "find"):
            self.live["doing"] = ""
            self.dirty = True

    def ring(self, label: str) -> None:
        self.ringing = label.removesuffix("!")
        if self.ringing == "OVER HERE" and self.live.get("eyes", [""])[0] == "alarm":
            self.live["doing"] = "find"
        self.dirty = True

    async def pair(self, active: bool) -> None:
        if self.identity.get("paired"):
            if active:
                await self.device.send("link HOME")
            return
        if active:
            self.requested.set()
        else:
            self.requested.clear()
            if self.socket:
                await self.socket.close()

    def tools(self) -> dict[str, OwnTool]:
        # Called from a provider worker thread. Recheck access on the event loop.
        def make(name: str) -> OwnTool:
            def ask(fields: dict[str, str]) -> Any:
                result = asyncio.run_coroutine_threadsafe(self._ask(name, fields), self.loop)
                try:
                    return result.result(timeout=26)
                finally:
                    result.cancel()

            return OwnTool(
                TOOLS[name], "Looking up information", ask, lambda: TOOLS[name].app in self.apps
            )

        return {name: make(name) for name in self.site.reads if TOOLS[name].app in self.apps}

    async def _ask(self, name: str, fields: dict[str, str]) -> Any:
        if (
            not self.socket
            or self.wipe is not None
            or not self.identity.get("paired")
            or name not in self.site.reads
            or TOOLS[name].app not in self.apps
        ):
            raise ConnectionError
        self.number += 1
        number = self.number
        future = self.loop.create_future()
        self.waiting[number] = future
        try:
            async with asyncio.timeout(25):
                await self.send({"t": "app", "n": number, "do": name, "with": fields})
                return await future
        finally:
            self.waiting.pop(number, None)

    async def send(self, message: dict[str, Any]) -> None:
        if self.socket is None:
            raise ConnectionError
        await self.socket.send(json.dumps(message, separators=(",", ":")))

    async def answer(self, number: int, problem: str = "", result: Any = None) -> None:
        answer: dict[str, Any] = {"n": number}
        if problem:
            answer["no"] = problem
        if result is not None:
            answer["r"] = result
        await self.send({"t": "now", "a": [answer]})

    async def configure(self, name: str, number: int, value: Any) -> None:
        if self.wipe is not None or not 0 < number <= 2**31 - 1:
            await self.answer(number, "This setting is unavailable.")
            return
        if name in self.allowed:
            try:
                accepted = self.pup.settings.validate(name, value)
            except ValueError:
                await self.answer(number, "Check that setting and try again.")
                return
            updated = {key: self.state[key] for key in self.allowed}
            updated[name] = accepted
            if not self.preferences.save(updated):
                await self.answer(number, "I couldn't save this setting.")
                return
            self.pup.settings.set(name, accepted)
            self.state[name] = accepted
            self.dirty = True
            await self.answer(number)
            return
        # Remote controls cannot activate the microphone, enable follow-ups
        # or change trigger modes. Confirm only after the actual board applies it.
        allowed = (
            (name == "muted" and type(value) is bool)
            or (name == "volume" and type(value) is int and 0 <= value <= 100)
            or (name == "brightness" and type(value) is int and 1 <= value <= 100)
            or (
                self.extended
                and name in ("idle_dim_seconds", "idle_sleep_seconds")
                and type(value) is int
                and 0 <= value <= 86400
            )
        )
        if not allowed:
            await self.answer(number, "Change this setting on the V2 dial.")
            return
        await self.adjust(name, number, value)

    async def adjust(self, name: str, number: int, value: int | bool) -> None:
        if len(self.changes) >= 32 or not 0 < number <= 2**31 - 1:
            await self.answer(number, "The board is busy. Try again in a moment.")
            return
        self.changes[number] = (name, value)
        await self.device.send(f"adjust {number} {name} {int(value)}")

    async def applied(self, number: int, accepted: bool) -> None:
        if self.prompt and self.prompt.number == number and not accepted:
            self.prompt = None
            with suppress(OSError, WebSocketException):
                await self.answer(number, "Wake the board and finish any active turn first.")
            return
        change = self.changes.pop(number, None)
        if not change:
            return
        name, value = change
        if accepted and name not in ("hush", "agenda", "find", "pet", "restart", "cheer"):
            self.state[name] = value
            self.dirty = True
        with suppress(OSError, WebSocketException):
            await self.answer(number, "" if accepted else "Finish the current action on the board.")

    def agenda(self, line: str) -> None:
        if not (self.site.share_timers or self.site.household_chat):
            return
        match = re.fullmatch(r"agenda (\d{1,10}) (\d{1,5}) (.+)", line)
        if not match or int(match[1]) > 0xFFFFFFFF:
            raise ValueError
        slots = schedule.decode(match[3], int(match[2]))
        self.agenda_revision = int(match[1])
        # IDs expire with the snapshot, even across board or bridge restarts.
        first = secrets.randbelow(999_999_990) + 1
        now = self.pup.clock.time()
        self.alerts = {first + i: (slot, now + slot.seconds) for i, slot in enumerate(slots)}
        self.timer_eyes()
        self.dirty = True

    async def change_alert(self, number: int, message: dict[str, Any]) -> None:
        if self.agenda_revision is None or not 0 < number < 2**31:
            await self.answer(number, "Timer access is unavailable on this board.")
            return
        try:
            if message["do"] == "timer":
                if len(self.alerts) >= schedule.CAPACITY:
                    await self.answer(number, "All eight alert slots are in use.")
                    return
                data = self.seal.open(message["x"])
                operation = schedule.requested(data, self.pup.clock.time()).encode()
            else:
                key = message["timer"]
                if type(key) is not int or key not in self.alerts:
                    await self.answer(number, "The schedule changed. Please refresh.")
                    return
                operation = f"-{list(self.alerts).index(key)}"
        except (KeyError, TypeError, ValueError, OverflowError):
            await self.answer(number, "Use a time within 24 hours and up to 30 plain characters.")
            return
        if any(name == "agenda" for name, _ in self.changes.values()):
            await self.answer(number, "Wait for the board to confirm the previous change.")
            return
        self.changes[number] = ("agenda", 0)
        await self.device.send(f"agenda {number} {self.agenda_revision} {operation}")

    def line(self, who: str, text: str, token: str = "") -> None:
        if not self.site.household_chat or self.wipe is not None:
            return
        if self.chat_revision != self.pup.chat_revision:
            self.lines.clear()
            self.chat_revision = self.pup.chat_revision
        self.line_id += 1
        self.lines.append((self.line_id, who, text[:1000], token[:80]))
        del self.lines[:-20]

    async def ask(self, number: int, action: str, message: dict[str, Any]) -> None:
        if not self.site.household_chat or not self.interactive:
            await self.answer(number, "Household chat is unavailable on this bridge or board.")
            return
        if action == "say" and (self.state.get("muted") or not self.state.get("volume")):
            await self.answer(number, "Turn up the speaker first.")
            return
        if self.prompt and self.loop.time() < self.prompt_until:
            await self.answer(number, "Please wait for the previous question.")
            return
        try:
            data = self.seal.open(message["x"])
            text = data["text"]
            aloud = data.get("aloud", False)
            token = data.get("token", "")
            if (
                type(aloud) is not bool
                or not isinstance(text, str)
                or not 1 <= len(text.strip()) <= 600
                or not isinstance(token, str)
                or len(token) > 80
                or not token.isascii()
                or not token.isprintable()
                or not 0 < number < 2**31
            ):
                raise ValueError
        except (ValueError, KeyError, TypeError):
            await self.answer(number, "Check your message and try again.")
            return
        self.prompt = Prompt(number, text.strip(), aloud or action == "say", action == "say", token)
        self.prompt_until = self.loop.time() + 8
        await self.device.send(f"prompt {number}")

    async def take_prompt(self, number: int) -> Prompt | None:
        if not self.prompt or self.prompt.number != number:
            return None
        pending, self.prompt = self.prompt, None
        generation = (self.pup.chat_revision, self.prompt_gen)
        if not self.watch or self.wipe is not None or self.loop.time() >= self.prompt_until:
            return None
        try:
            await self.answer(number)
        except (OSError, WebSocketException):
            return None
        # A reset or memory edit during the ack wait invalidates this prompt.
        if (
            generation != (self.pup.chat_revision, self.prompt_gen)
            or not self.watch
            or self.wipe is not None
            or self.loop.time() >= self.prompt_until
        ):
            return None
        return pending

    def private(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "reports": [(r["id"], r["title"], r["at"]) for r in self.pup.reports.items[::-1]],
            "share_memory": self.site.share_memory,
        }
        if self.site.share_memory:
            result.update(self.pup.private_fields())
        if self.pup.battery_mv:
            result["battery_mv"] = self.pup.battery_mv
            # Single-cell Li-ion: ~4.2 V full, ~3.4 V empty.
            result["battery"] = round(min(100, max(0, (self.pup.battery_mv - 3400) / 8)))
        if self.identity.get("met"):
            result["together"] = [self.identity["met"], self.pup.talks]
        if self.ringing:
            result["ring"] = self.ringing
        if self.site.household_chat and self.interactive:
            if self.chat_revision != self.pup.chat_revision or self.pup.expired():
                self.lines.clear()
            result["lines"] = [n for n, _, _, _ in self.lines]
            result.update(
                {
                    f"c{n}": [who, text] + ([token] if token else [])
                    for n, who, text, token in self.lines
                }
            )
            if self.live.get("eyes", [""])[0] == "speaking" and self.saying:
                result["say"] = self.saying[:200]
        if self.agenda_revision is not None:
            result["timers"] = [
                [key, slot.kind, due, slot.kind == "timer"]
                for key, (slot, due) in self.alerts.items()
            ]
            result["labels"] = {str(k): s.label for k, (s, _) in self.alerts.items() if s.label}
        return result

    async def edit(self, number: int, action: str, message: dict[str, Any]) -> None:
        if not self.site.share_memory:
            await self.answer(number, "Memory sharing is off on this bridge.")
            return
        try:
            if action == "undo":
                undo, self.undo = self.undo, None
                if not undo or self.loop.time() >= undo[0]:
                    raise ValueError
                self.pup.undo_forget(undo[1], undo[2])
            else:
                data = self.seal.open(message["x"])
                with self.pup.lock:
                    old = self.pup.edit_profile(action, data)
                    self.undo = (self.loop.time() + 30, self.pup.revision, old) if old else None
        except (KeyError, TypeError, SealError, ValueError, OSError):
            await self.answer(number, "Couldn't change that memory. Refresh and try again.")
            return
        if self.interrupt:
            self.prompt = None
            self.prompt_gen += 1
            await self.interrupt()
        await self.answer(number)

    async def receive(self, message: dict[str, Any]) -> bool:
        kind = message.get("t")
        if (
            self.identity.get("wiped")
            and "cleanup" in self.identity
            and not self.identity.get("cleaned")
        ):
            return False
        if kind == "gone" or (kind == "code" and self.identity.get("wiped")):
            if self.identity.get("wiped"):
                self.site.release(self.identity)
                legacy = "ticket" not in self.identity
                self.identity = {}
                if legacy:
                    await self.device.send("wiped")
            self.requested.clear()
            return False
        if self.identity.get("wiped"):
            if kind == "do" and message.get("do") == "wipe":
                await self.answer(int(message["n"]))
            return True
        if kind == "code":
            if self.identity.get("paired") or not self.requested.is_set():
                self.requested.clear()
                return False
            code = message.get("code", "")
            if not re.fullmatch("[A-Z2-9]{4}", code):
                return False
            await self.device.send("link " + code)
        elif kind == "paired":
            self.identity["paired"] = True
            self.identity.setdefault("met", int(self.pup.clock.time()))
            if not self.store.save(self.identity):
                raise OSError
            await self.device.send("link HOME")
            return False  # reconnect to the household
        elif kind == "apps":
            # The household sends this first, including after a lost pairing ACK.
            if not self.identity.get("paired"):
                self.identity["paired"] = True
                self.identity.setdefault("met", int(self.pup.clock.time()))
                if not self.store.save(self.identity):
                    raise OSError
                await self.device.send("link HOME")
            self.apps = frozenset(message.get("on", []))
            self.dirty = True
        elif not self.identity.get("paired"):
            return False
        elif kind == "watch":
            self.watch = bool(message.get("on"))
            if not self.watch:
                self.undo = None
                self.prompt = None
                self.seal.renew()
            self.dirty = True
        elif kind == "key" and self.watch:
            try:
                keys = self.seal.invite(str(message.get("k", "")))
            except SealError:
                return True
            await self.send({"t": "key", "c": message.get("c"), **keys})
            self.dirty = True
        elif kind == "app":
            future = self.waiting.get(int(message["n"]))
            if future and not future.done():
                future.set_result(message.get("r"))
        elif kind == "set":
            for name, (number, value) in message["s"].items():
                await self.configure(name, int(number), value)
        elif kind == "do":
            number = int(message["n"])
            action = message.get("do")
            if action == "wipe":
                self.apps = frozenset()
                self.prompt = None
                self.wipe = number
                if self.ticketed:
                    if "ticket" not in self.identity:
                        saved = dict(
                            self.identity,
                            ticket=secrets.token_hex(16),
                            cleanup=self.site.check_cleanup(self.identity, self.memory_dir),
                        )
                        if not self.store.save(saved):
                            raise OSError
                        self.identity = saved
                    await self.device.send("wipe " + self.identity["ticket"])
                else:
                    await self.device.send("wipe")
            elif self.wipe is not None or not self.watch:
                await self.answer(number, "Reopen the dashboard to use this action.")
            elif action in ("learn", "personal", "forget", "undo"):
                await self.edit(number, action, message)
            elif action in ("ask", "say"):
                await self.ask(number, action, message)
            elif action == "hello":
                # The "say something" check has no text: speak a greeting through
                # the same prompt path as say. It still needs chat and sound.
                if not self.site.household_chat or not self.interactive:
                    await self.answer(
                        number, "Household chat is unavailable on this bridge or board."
                    )
                elif self.state.get("muted") or not self.state.get("volume"):
                    await self.answer(number, "Turn up the speaker first.")
                elif self.prompt and self.loop.time() < self.prompt_until:
                    await self.answer(number, "Please wait for the previous question.")
                else:
                    self.prompt = Prompt(number, "Hello!", True, True)
                    self.prompt_until = self.loop.time() + 8
                    await self.device.send(f"prompt {number}")
            elif action in ("timer", "untimer"):
                await self.change_alert(number, message)
            elif action == "fresh":
                self.prompt = None
                with self.pup.lock:
                    self.pup.clear_chat()
                if self.interrupt:
                    await self.interrupt()
                await self.answer(number)
            elif self.extended and action in (
                "sleep",
                "wake",
                "hush",
                "find",
                "pet",
                "restart",
                "cheer",
            ):
                if action == "hush":
                    await self.adjust("hush", number, 1)
                elif action in ("find", "pet", "restart", "cheer"):
                    await self.adjust(action, number, 1)
                else:
                    await self.adjust("asleep", number, action == "sleep")
            elif action == "unreport":
                self.pup.reports.remove(int(message["report"]))
                await self.answer(number)
            elif action == "report":
                report = self.pup.reports.get(int(message["report"]))
                if report:
                    await self.answer(number, result={"x": self.seal.close(report)})
                else:
                    await self.answer(number, "That report is gone.")
            else:
                await self.answer(number, "This action is unavailable on V2.")
        return True

    async def wiped(self, ticket: str | None = None) -> None:
        if ticket is not None and not self.identity and self.store.load().get("receipt") == ticket:
            await self.device.send("wipe-saved " + ticket)
            return
        if ticket is None:
            if self.wipe is None or self.ticketed:
                raise ValueError
        elif self.identity.get("ticket") != ticket:
            raise ValueError
        cleanup = self.site.check_cleanup(self.identity, self.memory_dir)
        completed = bool(
            self.identity.get("wiped")
            and (self.identity.get("cleaned") or "cleanup" not in self.identity)
        )
        if not completed:
            # Journal confirmation before touching either private file. The
            # directory binding stays until the household retires the ticket.
            saved = dict(self.identity, wiped=True, cleanup=cleanup, cleaned=False)
            if not self.store.save(saved):
                raise OSError
            self.identity = saved
            self.pup.forget_profile()
            self.preferences.delete()
            self.undo = None
            done = dict(saved, cleaned=True)
            if not self.store.save(done):
                raise OSError
            self.identity = done
        if ticket is not None:
            await self.device.send("wipe-saved " + ticket)
        if self.wipe is not None:
            with suppress(OSError, WebSocketException):
                await self.answer(self.wipe)

    async def visit(self) -> None:
        if not self.identity:
            self.identity = {
                "origin": self.site.origin,
                "id": secrets.token_hex(12),
                "secret": secrets.token_urlsafe(32),
                "paired": False,
            }
            if not self.store.save(self.identity):
                self.identity = {}
                raise OSError
        async with self.site.connection(self.identity) as socket:
            self.socket = socket
            self.watch = False
            self.seal.renew()
            ready = False
            sent = self.loop.time()
            private: dict[str, Any] | None = None
            previous: dict[str, Any] = {}
            while self.requested.is_set():
                try:
                    raw = await asyncio.wait_for(socket.recv(), timeout=0.25)
                except TimeoutError:
                    raw = None
                if raw and raw != "o":
                    message = json.loads(raw)
                    if not await self.receive(message):
                        return
                    if message.get("t") == "apps":
                        ready = True
                    elif message.get("t") in ("watch", "key"):
                        private = None
                if ready and self.wipe is None and not self.identity.get("wiped"):
                    if self.undo and (
                        self.loop.time() >= self.undo[0] or self.pup.revision != self.undo[1]
                    ):
                        self.undo = None
                    if self.level_until and self.loop.time() >= self.level_until:
                        self.timer_eyes()
                        self.dirty = True
                    current = self.private() if self.watch else None
                    if self.dirty or (self.watch and private != current):
                        # Clear before the send: a board update arriving while
                        # send() waits on backpressure stays dirty for next time.
                        self.dirty = False
                        update: dict[str, Any] = {"t": "now"}
                        if previous != self.state:
                            update["s"] = self.state
                            previous = self.state.copy()
                        if self.watch:
                            update["l"] = self.live
                            if private != current:
                                update["p"] = self.seal.close(current)
                                private = current
                        if len(update) > 1:
                            await self.send(update)
                            sent = self.loop.time()
                if self.loop.time() - sent >= 25:
                    await socket.send("p")
                    sent = self.loop.time()

    async def run(self) -> None:
        while True:
            await self.requested.wait()
            try:
                await self.visit()
            except (OSError, WebSocketException, KeyError, TypeError, ValueError):
                pass
            finally:
                self.socket = None
                self.prompt = None
                self.undo = None
                self.seal.renew()
                self.changes.clear()
                self.apps = frozenset()
                for future in list(self.waiting.values()):
                    if not future.done():
                        future.set_exception(ConnectionError())
            if self.requested.is_set():
                await asyncio.sleep(1)
