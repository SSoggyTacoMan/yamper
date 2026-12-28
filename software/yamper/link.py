"""The one connection with the website, opened by Yamper.

What goes over it, and when:

- Only what changed. Nobody looking: at most one message every ten minutes, and a heartbeat.
  Somebody looking: at once, but never more than ten times a second.
- What the eyes do is one short word ("listening"), never a picture. Sound is never sent.
- Memories, spoken words and names of timers are sealed for the browsers (``sealed.py``) and
  are only sent while somebody looks.
- A change from the website counts when Yamper confirms it. The answer has the number of the
  change and the new value.

Yamper does not need the website for anything else. When it is gone, this thread waits and
tries again, and the rest of the robot does not notice.
"""

from __future__ import annotations

import hashlib
import json
import random
import secrets
import threading
import time
from collections import deque
from collections.abc import Callable
from concurrent.futures import Future
from datetime import datetime
from typing import TYPE_CHECKING, Any, Protocol

from . import config, network
from .eyes import OFF
from .memory import from_speaker
from .openrouter import LoginError
from .sealed import Seal, SealError
from .settings import SettingError
from .state import JsonFile, state_dir
from .timers import ALARM, REMINDER, TIMER
from .update import UpdateError

if TYPE_CHECKING:
    from .robot import Robot

HEARTBEAT, WATCHED_HEARTBEAT, ANSWER_SECONDS = 90.0, 30.0, 20.0
TICK, IDLE_TICK = 0.1, 1.0
FLUSH_SECONDS = 600.0
SIGNAL_SECONDS = 10.0
RETRY = (2.0, 300.0)
APP_SECONDS = 25.0
UNDO_SECONDS = 30.0
MAX_MESSAGE = 64 * 1024
STRANGE = 5  # so often may the website not know this Yamper, before it believes that
PING, PONG = "p", "o"

# The settings that the website may see and change. The rest belongs to the .env file.
SHARED = (
    *("robot_name", "volume", "muted", "brightness", "tts_voice", "playful", "moods"),
    *("learn_from_chat", "wake_word", "idle_sleep_seconds", "brain", "monthly_limit"),
    *("case_color", "dial_color", "timezone", "speech_rate", "sounds", "talk_mode", "talk_length"),
    *("follow_up_seconds", "led_effects", "idle_dim_seconds", "idle_shutdown_minutes", "web"),
    *("when_docked", "gpt_model", "thinking"),
)
# These say something about a person, so they only travel sealed.
PERSONAL = ("owner_name", "wishes")


class Socket(Protocol):
    def send(self, message: str) -> None: ...
    def recv(self, timeout: float | None = None) -> str | bytes: ...
    def close(self) -> None: ...


def open_socket(url: str, headers: dict[str, str]) -> Socket:
    from websockets.sync.client import connect

    return connect(  # type: ignore[return-value]
        url,
        additional_headers=headers,
        user_agent_header="yamper",
        compression=None,  # the messages are too short for it
        open_timeout=15,
        close_timeout=1,
        ping_interval=None,  # our own heartbeat also tells the website that Yamper is there
        max_size=MAX_MESSAGE,
    )


def _number(value: float) -> int | float:
    return int(value) if float(value).is_integer() else round(value, 2)


def fact_id(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


class Traffic:
    """How many messages and bytes went over the connection, with their WebSocket frames."""

    def __init__(self) -> None:
        self.sent = self.sent_bytes = self.received = self.received_bytes = 0

    @staticmethod
    def _frame(size: int, masked: bool) -> int:
        return size + 2 + (0 if size < 126 else 2 if size < 65536 else 8) + (4 if masked else 0)

    def out(self, text: str) -> None:
        self.sent += 1
        self.sent_bytes += self._frame(len(text.encode("utf-8")), True)

    def back(self, text: str) -> None:
        self.received += 1
        self.received_bytes += self._frame(len(text.encode("utf-8")), False)


class Link:
    def __init__(
        self,
        robot: Robot,
        *,
        site: str = "",
        connect: Callable[[str, dict[str, str]], Socket] = open_socket,
        version: str = "",
        store: JsonFile | None = None,
        monotonic: Callable[[], float] = time.monotonic,
    ):
        self._robot = robot
        self.site = site or config.SITE_URL
        self._connect = connect
        self._version = version
        self._store = store or JsonFile(state_dir() / "identity.json")
        self._monotonic = monotonic
        self._identity = self._load_identity()
        self._stopped = threading.Event()
        self._thread: threading.Thread | None = None
        self._seal = Seal()
        self._code = ""
        self._code_until = 0.0
        self._ask, self._ask_until = "", 0.0  # which question of the website, and until when
        self._asked = ""  # the question that is really on the eyes
        self._pressed = ""  # the question that was answered with the dial
        self._face, self._face_until = "", 0.0
        self._code_wanted = not self.paired  # a new Yamper shows a code as soon as it is online
        self._hurry = False
        self._strange = 0
        self._waiting: dict[int, Future[Any]] = {}  # questions about apps
        self._number = 0
        self._undo: tuple[float, Callable[[], Any]] | None = None
        self._bars: tuple[float, int] = (-SIGNAL_SECONDS, 0)
        self._lock = threading.Lock()
        self.connected = False
        self.traffic = Traffic()
        self._reset_session()
        robot.apps._ask = self.ask_app

    def _reset_session(self) -> None:
        self.watched = False
        self._sent: dict[str, Any] = {}
        self._sent_live: dict[str, Any] = {}
        self._sent_private: dict[str, Any] = {}
        self._dirty_since: float | None = None
        self._answers: deque[dict[str, Any]] = deque()
        self._outbox: deque[dict[str, Any]] = deque()

    # --- Who this Yamper is ---

    def _load_identity(self) -> dict[str, Any]:
        stored = self._store.load()
        if isinstance(stored.get("id"), str) and isinstance(stored.get("secret"), str):
            return stored
        return self._new_identity()

    def _new_identity(self) -> dict[str, Any]:
        identity = {"id": secrets.token_hex(12), "secret": secrets.token_urlsafe(32), "home": False}
        self._store.save(identity)
        return identity

    @property
    def paired(self) -> bool:
        return bool(self._identity.get("home"))

    def _set_home(self, home: bool) -> None:
        if home != self.paired:
            self._identity["home"] = home
            self._store.save(self._identity)

    @property
    def code(self) -> str:
        return self._code if self._code and self._monotonic() < self._code_until else ""

    @property
    def asking(self) -> bool:
        """The eyes show "Press my dial" for a question that still counts."""
        return bool(self._ask) and self._ask == self._asked and self._monotonic() < self._ask_until

    def show_question(self) -> bool:
        """The eyes show it from now on. Before that a press on the dial is about something else."""
        self._asked = self._ask
        return self.asking

    def confirm(self) -> None:
        """The dial was pressed: yes, this one."""
        with self._lock:
            self._outbox.append({"t": "press", "k": self._asked})
        pressed = self._asked
        self._forget_question()
        self._pressed = pressed

    @property
    def face(self) -> str:
        """The person has to say on the website which face this is."""
        return self._face if self._monotonic() < self._face_until else ""

    def _forget_question(self) -> None:
        self._ask, self._asked, self._pressed, self._ask_until = "", "", "", 0.0
        self._face, self._face_until = "", 0.0

    def ask_for_code(self) -> None:
        self._code_wanted = True

    # --- The thread ---

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="link", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stopped.set()
        if self._thread:
            self._thread.join(timeout=4.0)

    def _run(self) -> None:
        failures = 0
        while not self._stopped.is_set():
            if not (self.paired or self._code_wanted) or not self._robot.net.online:
                self._stopped.wait(1.0)
                continue
            started = self._monotonic()
            try:
                self.visit()
            except Exception as exc:  # whatever it is, Yamper itself must not notice
                print(f"website: {type(exc).__name__}")
            if self._hurry:  # the next connection is the one of the household
                self._hurry, failures = False, 0
                continue
            failures = 0 if self._monotonic() - started > 60 else failures + 1
            pause = min(RETRY[0] * 2 ** min(failures, 10), RETRY[1])
            self._stopped.wait(pause * random.uniform(0.5, 1.0))

    def visit(self) -> None:
        """One connection, from opening it until it is gone."""
        address = self.site.replace("http", "ws", 1) + "/api/device"
        key = f"Yamper {self._identity['id']}.{self._identity['secret']}"
        socket = self._connect(address, {"Authorization": key, "X-Yamper-Dial": "1"})
        self._reset_session()
        self.connected = True
        try:
            if self.paired:
                self._flush(socket)
            self._talk(socket)
        finally:
            self.connected = False
            self.watched = False
            self._code = ""
            self._forget_question()
            for question in self._waiting.values():
                question.cancel()
            self._waiting.clear()
            socket.close()

    def _talk(self, socket: Socket) -> None:
        last_sent, asked_at = self._monotonic(), None
        while not self._stopped.is_set():
            if not self._robot.net.online:
                return  # without internet this line is dead, also when nobody has noticed yet
            if self._code and not self.code:
                self._code_wanted = False
                return  # nobody typed the code
            try:
                message = socket.recv(TICK if self.watched or self._busy else IDLE_TICK)
            except TimeoutError:
                message = None
            now = self._monotonic()
            if message is not None:
                text = message if isinstance(message, str) else message.decode("utf-8", "replace")
                self.traffic.back(text)
                asked_at = None  # any message proves that the website is still there
                if text != PONG and not self._receive(json.loads(text)):
                    return
            if asked_at is not None and now - asked_at > ANSWER_SECONDS:
                raise TimeoutError("no heartbeat")
            if self._flush(socket):
                last_sent = now
            pause = WATCHED_HEARTBEAT if self.watched else HEARTBEAT
            if asked_at is None and now - last_sent >= pause:
                self._send(socket, PING)
                last_sent = asked_at = now
        if self.paired:
            self._flush(socket, last=True)

    @property
    def _busy(self) -> bool:
        return bool(self._waiting or self._answers or self._outbox)

    def _send(self, socket: Socket, message: dict[str, Any] | str) -> None:
        text = (
            message
            if isinstance(message, str)
            else json.dumps(message, ensure_ascii=False, separators=(",", ":"))
        )
        self.traffic.out(text)
        socket.send(text)

    # --- What Yamper tells ---

    def _state(self) -> dict[str, Any]:
        robot = self._robot
        settings = robot.settings
        state: dict[str, Any] = {name: getattr(settings, name) for name in SHARED}
        state = {k: _number(v) if isinstance(v, float) else v for k, v in state.items()}
        reading = robot.battery()
        state |= {
            "version": self._version,
            "battery": round(reading[0]) if reading else None,
            "plugged": bool(reading and reading[1]),
            "wifi": robot.wifi_name() or "",
            "bars": self._signal(),
            "asleep": robot.asleep,
            "timers": [
                [timer.id, timer.kind, round(timer.due), int(timer.countdown)]
                for timer in robot.timers.pending
            ],
            "ai": robot.ai.has_chat_key() and not robot.ai.refused,
            "gpt": robot.ai.gpt.connected,
            "router": robot.ai.has_key(),
            "models": robot.ai.gpt.models,
            "plan_full": robot.ai.plan_full,
            "used": round(robot.ai.account.used(), 2),
            "used_today": round(robot.ai.account.today(), 2),
            "plan_used": robot.ai.gpt.used(),
            "update": robot.update_state(),
            "update_news": list(robot.updater.news) if robot.updater else [],
        }
        return state

    def _signal(self) -> int:
        now = self._monotonic()
        if now - self._bars[0] >= SIGNAL_SECONDS:
            self._bars = (now, self._robot.net.bars())
        return self._bars[1]

    def _live(self) -> dict[str, Any]:
        """What the eyes and the light do. Without the words that are on the eyes."""
        robot = self._robot
        face = robot.eyes.face
        data = {k: v for k, v in face.data.items() if k not in ("label", "ssid", "password")}
        if "seconds" in data:
            data["seconds"] = round(float(data["seconds"]))
        mood = face.emotion if face.state == "speaking" else face.resting
        return {
            "eyes": ["off"] if robot.eyes.power == OFF else [face.state, mood, data],
            "light": int(robot.light.pattern == "recording"),
            "doing": "find" if robot.finding else robot.apps.doing,
        }

    def _private(self) -> dict[str, Any]:
        robot = self._robot
        name = robot.settings.owner_name
        facts = [[fact_id(fact), _sentence(from_speaker(fact))] for fact in robot.memory.facts]
        memory = robot.memory.export()
        return {
            # Every line apart, so a longer conversation does not make every message longer.
            **{f"c{n}": [who, text, at] for n, who, text, at in list(robot.conversation.lines)},
            "lines": [line[0] for line in list(robot.conversation.lines)],
            "reports": [[r["id"], r["title"], r["at"]] for r in robot.reports.items[::-1]],
            "wifis": robot.net.saved,
            "owner_name": name,
            "wishes": robot.settings.wishes,
            "together": [round(memory["first_met"]), robot.stats.total("conversations")],
            "say": robot.voice.saying,
            "ring": str(robot.eyes.face.data.get("label", "")),
            "labels": {str(t.id): t.label for t in robot.timers.pending if t.label},
            "facts": ([["name", f"Your name is {name}"]] if name else []) + facts[::-1],
        }

    @staticmethod
    def _changed(new: dict[str, Any], old: dict[str, Any]) -> dict[str, Any]:
        return {key: value for key, value in new.items() if key not in old or old[key] != value}

    def _flush(self, socket: Socket, last: bool = False) -> bool:
        """Send what is new, if this is the moment for it. True when something was sent."""
        messages: list[dict[str, Any]] = []
        with self._lock:
            while self._outbox:
                messages.append(self._outbox.popleft())
            answers = list(self._answers)
            self._answers.clear()
        if self.paired:
            state = self._state()
            changes = self._changed(state, self._sent)
            now = self._monotonic()
            if changes and self._dirty_since is None:
                self._dirty_since = now
            due = self._dirty_since is not None and now - self._dirty_since >= FLUSH_SECONDS
            message: dict[str, Any] = {}
            if changes and (self.watched or answers or due or last or not self._sent):
                message["s"] = changes
                self._sent = state
                self._dirty_since = None
            if answers:
                message["a"] = answers
            if self.watched:
                live = self._live()
                news = self._changed(live, self._sent_live)
                if news:
                    message["l"] = news
                    self._sent_live = live
                private = self._private()
                news = self._changed(private, self._sent_private)
                if news:
                    message["p"] = self._seal.close(news)
                    self._sent_private = private
            if message:
                messages.append({"t": "now", **message})
        for item in messages:
            self._send(socket, item)
        return bool(messages)

    # --- What the website asks ---

    def _answer(self, number: Any, result: Any = None, problem: str = "") -> None:
        answer: dict[str, Any] = {"n": number}
        if problem:
            answer["no"] = problem
        elif result:
            answer["r"] = result
        with self._lock:
            self._answers.append(answer)

    def _receive(self, message: dict[str, Any]) -> bool:
        """Handle one message. False when this connection is over."""
        kind = message.get("t")
        if kind == "code":
            if self._identity.get("wiped"):  # it said goodbye, but the connection broke
                self._start_over()
                return False
            if self.paired:
                self._strange += 1
                print("website: it does not know this Yamper")
                self._set_home(self._strange < STRANGE)
            if not self._code_wanted or self.paired:
                return False
            self._code = str(message.get("code", ""))[:4]
            self._code_until = self._monotonic() + float(message.get("seconds", 600))
        elif kind == "ask":
            if not self.paired and self._code and message.get("k") != self._pressed:
                wanted, now = str(message.get("k", "")), self._monotonic()
                new = wanted != self._ask or now >= self._ask_until
                if new:
                    self._forget_question()
                self._ask = wanted
                self._ask_until = now + min(float(message.get("seconds", 0)), 30.0)
                if new:
                    self._robot.submit(self._robot.ask_for_press)
        elif kind == "show":
            if self._pressed and message.get("k") == self._pressed:
                self._face = str(message.get("face", ""))
                self._face_until = self._monotonic() + min(float(message.get("seconds", 0)), 120.0)
        elif kind == "hide":
            self._forget_question()
        elif kind == "paired":
            self._code_wanted, self._code = False, ""
            self._forget_question()
            self._set_home(True)
            self._hurry = True
            self._robot.submit(self._robot.welcome)
            return False
        elif kind == "watch":
            self._watch(bool(message.get("on")))
        elif kind == "apps":
            self._strange = 0
            self._robot.apps.connect(message.get("on") or ())
        elif kind == "set":
            self._set(message)
        elif kind == "do":
            self._do(message)
        elif kind == "key":
            self._invite(message)
        elif kind == "app":
            question = self._waiting.pop(int(message.get("n", 0)), None)
            if question and not question.done():
                question.set_result(message.get("r"))
        elif kind == "gone":  # the website knows that everything was wiped
            self._start_over()
            return False
        return True

    def _start_over(self) -> None:
        self._identity = self._new_identity()
        self._code_wanted = True
        self._robot.net.forget()

    def _watch(self, on: bool) -> None:
        self.watched = on
        self._sent_live, self._sent_private = {}, {}
        if not on:
            self._seal.renew()
        else:
            self._robot.check_usage()
            threading.Thread(target=self._robot.net.look_at_saved, daemon=True).start()

    def _invite(self, message: dict[str, Any]) -> None:
        try:
            keys = self._seal.invite(str(message.get("k", "")))
        except SealError:
            return
        self._outbox.append({"t": "key", "c": message.get("c"), **keys})
        self._sent_private = {}  # the new browser has nothing yet

    def _set(self, message: dict[str, Any]) -> None:
        """Every setting has its own number, so a bad value does not stop the others."""
        for name, (number, value) in (message.get("s") or {}).items():
            if name not in SHARED:
                self._answer(number, problem="This Yamper does not know that setting.")
                continue
            try:
                self._robot.settings.update({name: value})
                self._answer(number)
            except SettingError as exc:
                self._answer(number, problem=str(exc))

    def _do(self, message: dict[str, Any]) -> None:
        number, name = message.get("n"), str(message.get("do"))
        action = getattr(self, f"_do_{name}", None)
        if action is None:
            self._answer(number, problem="This Yamper is too old for that. It updates at night.")
            return
        try:
            action(number, message)
        except (SealError, KeyError, TypeError, ValueError) as exc:
            print(f"website asked for {name}: {type(exc).__name__}")
            self._answer(number, problem="That did not work. Try again.")

    def _in_loop(self, number: Any, work: Callable[[], Any]) -> None:
        """Do it in the main loop, and confirm it when it starts."""

        def run() -> None:
            self._answer(number)
            work()

        self._robot.submit(run)

    def _aside(self, number: Any, work: Callable[[], Any]) -> None:
        """Do something slow in a thread of its own, and confirm it when it is done."""

        def run() -> None:
            try:
                self._answer(number, work())
            except (LoginError, UpdateError) as exc:
                self._answer(number, problem=str(exc))
            except Exception as exc:
                print(f"website request failed: {type(exc).__name__}")
                self._answer(number, problem="That did not work. Try again.")

        threading.Thread(target=run, name="request", daemon=True).start()

    def _do_say(self, number: Any, message: dict[str, Any]) -> None:
        text = " ".join(str(self._seal.open(message["x"])["text"]).split())[:120]
        if text:
            self._in_loop(number, lambda: self._robot.announce(text))

    def _do_ask(self, number: Any, message: dict[str, Any]) -> None:
        asked = self._seal.open(message["x"])
        text = " ".join(str(asked["text"]).split())[:600]
        aloud = bool(asked.get("aloud", True))
        if text:
            self._in_loop(number, lambda: self._robot.typed(text, aloud))

    def _do_fresh(self, number: Any, message: dict[str, Any]) -> None:
        self._in_loop(number, self._robot.conversation.forget)

    def _do_personal(self, number: Any, message: dict[str, Any]) -> None:
        for name, value in self._seal.open(message["x"]).items():
            if name in PERSONAL:
                self._robot.settings.update({name: value})
        self._answer(number)

    def _do_learn(self, number: Any, message: dict[str, Any]) -> None:
        self._robot.memory.remember(str(self._seal.open(message["x"])["text"])[:200])
        self._answer(number)

    def _do_timer(self, number: Any, message: dict[str, Any]) -> None:
        asked = self._seal.open(message["x"])
        timers, label = self._robot.timers, " ".join(str(asked.get("label", "")).split())[:60]
        if "seconds" in asked:
            timers.add_countdown(min(max(float(asked["seconds"]), 1.0), 30 * 86400.0), TIMER, label)
        else:
            moment = datetime.fromtimestamp(float(asked["at"]), self._robot.skills.now().tzinfo)
            if moment <= self._robot.skills.now():
                return self._answer(number, problem="That time is already over.")
            timers.add_at(moment, REMINDER if label else ALARM, label)
        self._answer(number)

    def _do_report(self, number: Any, message: dict[str, Any]) -> None:
        report = self._robot.reports.get(int(message["report"]))
        if report is None:
            return self._answer(number, problem="That report is gone.")
        self._answer(number, {"x": self._seal.close(report)})

    def _do_unreport(self, number: Any, message: dict[str, Any]) -> None:
        self._robot.reports.remove(int(message["report"]))
        self._answer(number)

    def _do_wifi(self, number: Any, message: dict[str, Any]) -> None:
        asked = self._seal.open(message["x"])
        try:
            name, password = network.check_credentials(asked["name"], asked.get("password", ""))
        except network.CredentialError as exc:
            return self._answer(number, problem=str(exc))

        def work() -> None:
            if not self._robot.net.remember(name, password):
                raise RuntimeError("not saved")

        self._aside(number, work)

    def _do_unwifi(self, number: Any, message: dict[str, Any]) -> None:
        name = str(self._seal.open(message["x"])["name"])
        self._aside(number, lambda: self._robot.net.remove(name))

    def _do_restart(self, number: Any, message: dict[str, Any]) -> None:
        self._in_loop(number, self._robot.restart)

    def _do_look(self, number: Any, message: dict[str, Any]) -> None:
        """Ask GitHub for a new version, without installing it."""
        updater = self._robot.updater
        if updater is None:
            return self._answer(number, problem="This Yamper cannot update itself.")

        def work() -> dict[str, Any]:
            if problem := updater.look():
                raise UpdateError(problem)
            return {"new": len(updater.news)}

        self._aside(number, work)

    def _do_update(self, number: Any, message: dict[str, Any]) -> None:
        robot = self._robot
        if robot.updater is None:
            return self._answer(number, problem="This Yamper cannot update itself.")
        robot.updater.install_and_restart(lambda: robot.submit(robot.restart))
        self._answer(number)

    def _do_voice(self, number: Any, message: dict[str, Any]) -> None:
        self._robot.settings.set("tts_voice", str(message["v"]))
        name = self._robot.settings.robot_name
        self._in_loop(
            number, lambda: self._robot.announce(f"Hi, I'm {name}. Do you like this voice?")
        )

    def _do_hello(self, number: Any, message: dict[str, Any]) -> None:
        name = self._robot.settings.robot_name
        self._in_loop(number, lambda: self._robot.announce(f"Hi! I'm {name}. Nice to meet you!"))

    def _do_cheer(self, number: Any, message: dict[str, Any]) -> None:
        self._in_loop(number, self._robot.cheer)

    def _do_hush(self, number: Any, message: dict[str, Any]) -> None:
        self._robot.hush()
        self._answer(number)

    def _do_find(self, number: Any, message: dict[str, Any]) -> None:
        self._in_loop(number, self._robot.find)

    def _do_pet(self, number: Any, message: dict[str, Any]) -> None:
        self._in_loop(number, self._robot.pet)

    def _do_sleep(self, number: Any, message: dict[str, Any]) -> None:
        self._in_loop(number, self._robot.sleep)

    def _do_wake(self, number: Any, message: dict[str, Any]) -> None:
        self._in_loop(number, self._robot.wake)

    def _do_untimer(self, number: Any, message: dict[str, Any]) -> None:
        timers = self._robot.timers
        timer = next((t for t in timers.pending if t.id == int(message["timer"])), None)
        if timer and timers.cancel_id(timer.id):
            self._remember_undo(lambda: timers.restore(timer))
        self._answer(number)

    def _do_forget(self, number: Any, message: dict[str, Any]) -> None:
        wanted = str(self._seal.open(message["x"])["id"])
        memory, settings = self._robot.memory, self._robot.settings
        if wanted == "name":
            name = settings.owner_name
            settings.set("owner_name", "")
            self._remember_undo(lambda: settings.set("owner_name", name))
        for fact in memory.facts:
            if fact_id(fact) == wanted:
                memory.forget_exactly(fact)
                self._remember_undo(lambda fact=fact: memory.remember(fact))  # type: ignore[misc]
        self._answer(number)

    def _remember_undo(self, undo: Callable[[], Any]) -> None:
        self._undo = (self._monotonic() + UNDO_SECONDS, undo)

    def _do_undo(self, number: Any, message: dict[str, Any]) -> None:
        undo, self._undo = self._undo, None
        if undo is None or self._monotonic() > undo[0]:
            self._answer(number, problem="That is too long ago.")
            return
        undo[1]()
        self._answer(number)

    def _do_login(self, number: Any, message: dict[str, Any]) -> None:
        back = str(message["back"])
        if not back.startswith(self.site + "/"):
            raise ValueError("another website")
        self._answer(number, {"url": self._robot.ai.account.start_login(back)})

    def _do_key(self, number: Any, message: dict[str, Any]) -> None:
        def work() -> None:
            robot = self._robot
            robot.ai.account.finish_login(str(message["code"]), str(message["state"]))
            robot.ai.unblock()
            unused = robot.settings.brain == config.CHATGPT and not robot.ai.gpt.connected
            if robot.settings.brain == "free" or unused:
                robot.settings.set("brain", "everyday")
            robot.ai.account.refresh()

        self._aside(number, work)

    def _do_gpt(self, number: Any, message: dict[str, Any]) -> None:
        self._answer(number, {"url": self._robot.ai.gpt.start_login()})

    def _do_gptkey(self, number: Any, message: dict[str, Any]) -> None:
        pasted = self._seal.open(message["x"])

        def work() -> None:
            robot = self._robot
            code, state, client = (str(pasted.get(k) or "") for k in ("code", "state", "client"))
            robot.ai.gpt.finish_login(code, state, client)
            robot.settings.update({"brain": config.CHATGPT, "gpt_model": ""})
            robot.ai.unblock()
            robot.ai.gpt.refresh()

        self._aside(number, work)

    def _do_gptout(self, number: Any, message: dict[str, Any]) -> None:
        def work() -> dict[str, Any]:
            robot = self._robot
            sure = robot.ai.gpt.disconnect()
            if robot.settings.brain == config.CHATGPT:
                robot.settings.set("brain", "free")  # never by itself to one that costs money
            return {"sure": sure}

        self._aside(number, work)

    def _do_wipe(self, number: Any, message: dict[str, Any]) -> None:
        def run() -> None:
            self._robot.give_away()
            self._undo = None
            self._identity["wiped"] = True
            self._store.save(self._identity)
            self._answer(number)

        self._robot.submit(run)

    # --- Questions about apps ---

    def ask_app(self, name: str, arguments: dict[str, Any]) -> Any:
        """Ask the website to look in an app. Called from the thread of a conversation."""
        if not self.connected or not self.paired:
            raise ConnectionError("not connected")
        with self._lock:
            self._number += 1
            number = self._number
            question: Future[Any] = Future()
            self._waiting[number] = question
            self._outbox.append({"t": "app", "n": number, "do": name, "with": arguments})
        try:
            return question.result(APP_SECONDS)
        finally:
            self._waiting.pop(number, None)


def _sentence(text: str) -> str:
    return text[:1].upper() + text[1:]
