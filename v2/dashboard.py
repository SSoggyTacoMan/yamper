"""Opt-in client for the existing V1 household WebSocket. One identity per bridge."""

from __future__ import annotations

import asyncio
import json
import re
import secrets
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from websockets.asyncio.client import ClientConnection, connect
from websockets.asyncio.server import ServerConnection
from websockets.exceptions import WebSocketException
from yamper import config, persona
from yamper.apps import TOOLS, OwnTool
from yamper.sealed import Seal, SealError
from yamper.state import JsonFile

from .companion import Companion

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
STATES = ("offline", "idle", "listening", "thinking", "speaking", "error")
MODES = ("auto", "hold", "toggle")


@dataclass(frozen=True)
class Site:
    origin: str
    directory: Path
    reads: tuple[str, ...] = ()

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
        if set(self.reads) - set(READS):
            raise ValueError("Unsupported app tool.")
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.identity()

    def identity(self) -> dict[str, Any]:
        saved = self.store().load()
        if saved and saved.get("origin") != self.origin:
            raise ValueError("Use a separate identity directory for each dashboard.")
        if saved and not (
            re.fullmatch("[a-f0-9]{24}", str(saved.get("id", "")))
            and re.fullmatch("[A-Za-z0-9_-]{43}", str(saved.get("secret", "")))
            and type(saved.get("paired")) is bool
        ):
            raise ValueError("Invalid V2 household identity.")
        return saved

    def store(self) -> JsonFile:
        return JsonFile(self.directory / "v2-household.json")


class Dashboard:
    def __init__(self, site: Site, device: ServerConnection, pup: Companion):
        self.site = site
        self.device = device
        self.pup = pup
        self.loop = asyncio.get_running_loop()
        self.store = site.store()
        self.identity = site.identity()
        self.requested = asyncio.Event()

        self.socket: ClientConnection | None = None
        self.apps: frozenset[str] = frozenset()
        self.number = 0
        self.waiting: dict[int, asyncio.Future[Any]] = {}
        self.changes: dict[str, tuple[int, int | bool]] = {}
        self.state: dict[str, Any] = {
            "version": "esp32-v2",
            "robot_name": config.ROBOT_NAME,
            "timezone": config.TIMEZONE,
        }
        self.live: dict[str, Any] = {}
        self.watch = False
        self.seal = Seal()
        self.wipe: int | None = None
        self.dirty = True

    def panel(self, line: str) -> None:
        # Only bounded, non-personal device fields can cross to the dashboard.
        match = re.fullmatch(
            r"panel (\d{1,3}) ([01]) (\d{1,3}) ([012]) ([01]) ([0-5]) (\d{1,2})", line
        )
        if not match:
            raise ValueError
        volume, muted, light, mode, asleep, state, emotion = map(int, match.groups())
        if volume > 100 or not 1 <= light <= 100 or emotion >= len(persona.EMOTIONS):
            raise ValueError
        if self.identity.get("paired"):
            self.requested.set()
        if self.identity.get("wiped"):
            return
        self.state.update(
            volume=volume,
            muted=bool(muted),
            brightness=light,
            talk_mode=MODES[mode],
            asleep=bool(asleep),
        )
        name = "asleep" if asleep else STATES[state]
        self.live = {
            "eyes": [name, persona.EMOTIONS[emotion], {}],
            "light": int(name == "listening"),
        }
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
        # Remote controls cannot activate the microphone, enable follow-ups
        # or change trigger modes. Confirm only after the actual board applies it.
        allowed = (
            (name == "muted" and type(value) is bool)
            or (name == "volume" and type(value) is int and 0 <= value <= 100)
            or (name == "brightness" and type(value) is int and 1 <= value <= 100)
        )
        if not allowed or self.wipe is not None or not 0 < number <= 2**31 - 1:
            await self.answer(number, "Change this setting on the V2 dial.")
            return
        self.changes[name] = (number, value)
        await self.device.send(f"adjust {number} {name} {int(value)}")

    async def applied(self, number: int) -> None:
        for name, (pending, value) in self.changes.items():
            if number == pending:
                del self.changes[name]
                self.state[name] = value
                self.dirty = True
                # The household may have disconnected after dispatching the change.
                # It retries pending settings on reconnect.
                with suppress(OSError, WebSocketException):
                    await self.answer(number)
                return

    async def receive(self, message: dict[str, Any]) -> bool:
        kind = message.get("t")
        if kind == "gone" or (kind == "code" and self.identity.get("wiped")):
            if self.identity.get("wiped"):
                self.store.delete()
                self.identity = {}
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
            if not self.store.save(self.identity):
                raise OSError
            await self.device.send("link HOME")
            return False  # reconnect to the household
        elif kind == "apps":
            # The household sends this first, including after a lost pairing ACK.
            if not self.identity.get("paired"):
                self.identity["paired"] = True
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
                self.wipe = number
                await self.device.send("wipe")
            elif action == "report" and self.watch:
                report = self.pup.reports.get(int(message["report"]))
                if report:
                    await self.answer(number, result={"x": self.seal.close(report)})
                else:
                    await self.answer(number, "That report is gone.")
            else:
                await self.answer(number, "This action is unavailable on V2.")
        return True

    async def wiped(self) -> None:
        if self.wipe is None:
            raise ValueError
        # The device has already physically confirmed and cleared its NVS.
        self.pup.forget_profile()
        self.identity["wiped"] = True
        if not self.store.save(self.identity):
            raise OSError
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
        key = f"Yamper {self.identity['id']}.{self.identity['secret']}"
        url = self.site.origin.replace("http", "ws", 1) + "/api/device"
        async with connect(
            url,
            additional_headers={"Authorization": key},
            compression=None,
            max_size=65536,
            open_timeout=10,
            close_timeout=1,
        ) as socket:
            self.socket = socket
            self.watch = False
            self.seal.renew()
            ready = False
            sent = self.loop.time()
            reports: list[Any] | None = None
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
                        reports = None
                if ready and self.wipe is None and not self.identity.get("wiped"):
                    current = [(r["id"], r["title"], r["at"]) for r in self.pup.reports.items[::-1]]
                    if self.dirty or (self.watch and reports != current):
                        update: dict[str, Any] = {"t": "now"}
                        if previous != self.state:
                            update["s"] = self.state
                            previous = self.state.copy()
                        if self.watch:
                            update["l"] = self.live
                            if reports != current:
                                update["p"] = self.seal.close({"reports": current})
                                reports = current
                        if len(update) > 1:
                            await self.send(update)
                            sent = self.loop.time()
                        self.dirty = False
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
                self.seal.renew()
                self.changes.clear()
                self.apps = frozenset()
                for future in list(self.waiting.values()):
                    if not future.done():
                        future.set_exception(ConnectionError())
            if self.requested.is_set():
                await asyncio.sleep(1)
