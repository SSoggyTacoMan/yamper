"""The connection with the website, against a website that lives in this file."""

import base64
import json
import os
import queue
import time

import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from yamper import config, network
from yamper import link as module
from yamper.link import Link, Traffic, fact_id
from yamper.sealed import (
    FROM_BROWSER,
    Seal,
    SealError,
    _decrypt,
    _encrypt,
    public_bytes,
    shared_key,
)
from yamper.settings import SettingError, Settings
from yamper.timers import REMINDER

from tests.fakes import make_robot

SITE = "https://yamper.ssoggy.com"


class Website:
    """One socket. ``tell`` sends to Yamper; ``heard`` is what Yamper said."""

    def __init__(self):
        self.messages, self.heard, self.closed = queue.Queue(), [], False
        self.opened = []
        self.now = 0.0
        self.alive = True

    def connect(self, url, headers):
        self.opened.append((url, headers["Authorization"]))
        return self

    def tell(self, **message):
        self.messages.put(json.dumps(message))

    def send(self, text):
        self.heard.append(text)
        if text == "p" and self.alive:
            self.messages.put("o")

    def recv(self, timeout=None):
        try:
            message = self.messages.get_nowait()
        except queue.Empty:
            self.now += timeout
            raise TimeoutError from None
        if isinstance(message, Exception):
            raise message
        return message

    def close(self):
        self.closed = True

    def said(self, key):
        found = [json.loads(text) for text in self.heard if text != "p"]
        return [message[key] for message in found if key in message]


class Browser:
    """The other side of the sealing."""

    def __init__(self):
        self.own = ec.generate_private_key(ec.SECP256R1())
        self.key = b""

    def public(self):
        return base64.b64encode(public_bytes(self.own)).decode()

    def accept(self, message):
        shared = shared_key(self.own, base64.b64decode(message["k"]))
        self.key = _decrypt(shared, message["w"], b"yamper key")

    def open(self, text):
        return json.loads(_decrypt(self.key, text, b"yamper"))

    def close(self, value):
        return _encrypt(self.key, json.dumps(value).encode(), FROM_BROWSER)


@pytest.fixture
def world():
    robot = make_robot()
    site = Website()
    link = Link(robot, site=SITE, connect=site.connect, version="1", monotonic=lambda: site.now)
    robot.link = link
    link._set_home(True)
    link._code_wanted = False
    robot.tick()
    yield robot, link, site
    robot.light.close()


def visit(link, site, *, seconds=0.0, each=lambda: None):
    """Let the connection live until every message was handled and ``seconds`` passed."""
    until = site.now + seconds
    receive = site.recv

    def recv(timeout=None):
        each()
        if site.messages.empty() and site.now >= until and not link._answers:
            link._stopped.set()
        return receive(timeout)

    site.recv = recv
    link.visit()
    site.recv = receive
    link._stopped.clear()


# --- What is sent, and how often ---


def test_first_message_is_everything_and_then_silence(world):
    robot, link, site = world
    visit(link, site, seconds=80)
    assert site.opened[0][0] == "wss://yamper.ssoggy.com/api/device"
    assert site.opened[0][1].startswith(f"Yamper {link._identity['id']}.")
    state = json.loads(site.heard[0])["s"]
    assert state["volume"] == robot.settings.volume and state["battery"] == 80
    assert set(module.SHARED) <= set(state)
    assert len(site.heard) == 1


def test_nothing_private_or_secret_is_sent_in_the_open(world, monkeypatch):
    robot, link, site = world
    monkeypatch.setattr(config, "OPENROUTER_API_KEY", "sk-or-private")
    robot.settings.set("owner_name", "Maaren")
    robot.memory.remember("my bike is called Bliksem")
    robot.timers.add_countdown(600, REMINDER, "call the doctor")
    robot.eyes.set_state("alarm", label="call the doctor")
    robot.voice.saying = "You're free until three."
    browser = Browser()
    site.tell(t="watch", on=True)
    site.tell(t="key", c="7", k=browser.public())
    visit(link, site, seconds=1)
    text = "".join(site.heard)
    for secret in ("Maaren", "Bliksem", "doctor", "three", "sk-or", link._identity["secret"]):
        assert secret not in text
    browser.accept(next(json.loads(t) for t in site.heard if '"key"' in t))
    private = {}
    for sealed in site.said("p"):
        try:
            private |= browser.open(sealed)
        except SealError:
            pytest.fail("sealed with another key")
    assert private["say"] == "You're free until three." and private["ring"] == "call the doctor"
    assert [text for _, text in private["facts"]] == [
        "Your name is Maaren",
        "Your bike is called Bliksem",
    ]


def test_live_details_only_while_someone_looks(world):
    robot, link, site = world
    robot.eyes.set_state("listening")
    visit(link, site, seconds=5)
    assert site.said("l") == []
    site.tell(t="watch", on=True)
    moods = iter(["listening", "thinking", "speaking"])

    def each():
        if link.watched and (mood := next(moods, None)):
            robot.eyes.set_state(mood)

    visit(link, site, seconds=2, each=each)
    states = [live["eyes"][0] for live in site.said("l") if "eyes" in live]
    assert states == ["listening", "thinking", "speaking"]
    site.tell(t="watch", on=True)
    site.tell(t="watch", on=False)
    visit(link, site)
    site.heard.clear()
    robot.eyes.set_state("thinking")
    visit(link, site, seconds=5)
    assert site.said("l") == []


def test_changes_wait_ten_minutes_when_nobody_looks(world):
    robot, link, site = world
    volumes = iter(range(10, 60, 5))

    def each():
        if site.now % 60 < 1 and (volume := next(volumes, None)):
            robot.settings.set("volume", volume)

    visit(link, site, seconds=700, each=each)
    assert [s["volume"] for s in site.said("s") if "volume" in s][1:] == [55]
    assert site.heard.count("p") == pytest.approx(700 / 90, abs=1)


def test_heartbeat_is_rare_and_a_dead_line_is_noticed(world):
    _, link, site = world
    site.alive = False
    with pytest.raises(TimeoutError, match="heartbeat"):
        link.visit()
    assert site.heard.count("p") == 1 and site.now == pytest.approx(111, abs=3)
    assert site.closed and not link.connected


def test_traffic_counts_frames():
    traffic = Traffic()
    traffic.out("p")
    traffic.out("x" * 200)
    traffic.back("o")
    assert (traffic.sent, traffic.sent_bytes) == (2, 1 + 6 + 200 + 8)
    assert (traffic.received, traffic.received_bytes) == (1, 3)


# --- What the website changes ---


def test_a_change_is_confirmed_with_its_number_and_value(world):
    robot, link, site = world
    site.tell(t="set", s={"volume": [5, 35], "case_color": [6, "#112233"]})
    visit(link, site)
    assert robot.settings.volume == 35 and robot.settings.case_color == "#112233"
    answer = next(json.loads(t) for t in site.heard if '"a"' in t)
    assert answer["a"] == [{"n": 5}, {"n": 6}]
    assert answer["s"] == {"volume": 35, "case_color": "#112233"}


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("volume", 200),
        ("case_color", "red; background:url(x)"),
        ("owner_name", "Eve"),
        ("brain", "gpt"),
        ("robot_name", ""),
        ("monthly_limit", 0),
    ],
)
def test_a_bad_change_is_refused_and_nothing_happens(world, name, value):
    robot, link, site = world
    before = robot.settings.as_dict()
    site.tell(t="set", s={name: [5, value]})
    visit(link, site)
    assert site.said("a")[0][0]["n"] == 5 and site.said("a")[0][0]["no"]
    assert robot.settings.as_dict() == before


def test_colours_are_checked_and_kept(tmp_path):
    settings = Settings()
    settings.set("dial_color", "#ABCDEF")
    assert Settings().dial_color == "#abcdef"
    with pytest.raises(SettingError):
        settings.set("dial_color", "#abc")


def paired_browser(link, site):
    browser = Browser()
    site.tell(t="watch", on=True)
    site.tell(t="key", c="1", k=browser.public())
    visit(link, site)
    browser.accept(next(json.loads(t) for t in reversed(site.heard) if '"key"' in t))
    link._reset_session = lambda: None  # the same visit goes on
    return browser


def do(robot, link, site, name, **message):
    site.tell(t="do", n=9, do=name, **message)
    visit(link, site, each=robot.tick)
    return site.said("a")[-1][-1]


def test_say_find_sleep_and_wake(world):
    robot, link, site = world
    browser = paired_browser(link, site)
    assert do(robot, link, site, "say", x=browser.close({"text": "Dinner's ready!"})) == {"n": 9}
    assert robot.ai.spoken[-1] == "Dinner's ready!"
    assert do(robot, link, site, "sleep") == {"n": 9} and robot.asleep
    assert do(robot, link, site, "wake") == {"n": 9} and not robot.asleep
    robot.button.tap()
    assert do(robot, link, site, "find") == {"n": 9}
    assert do(robot, link, site, "pet") == {"n": 9}
    assert {"surprised", "love"} & {robot.eyes.face.emotion}
    assert "too old" in do(robot, link, site, "dance")["no"]


def test_forget_and_undo(world):
    robot, link, site = world
    robot.settings.set("owner_name", "Maaren")
    robot.memory.remember("my bike is called Bliksem")
    browser = paired_browser(link, site)
    key = fact_id("my bike is called Bliksem")
    do(robot, link, site, "forget", x=browser.close({"id": key}))
    assert robot.memory.facts == []
    do(robot, link, site, "undo")
    assert robot.memory.facts == ["my bike is called Bliksem"]
    do(robot, link, site, "forget", x=browser.close({"id": "name"}))
    assert robot.settings.owner_name == ""
    do(robot, link, site, "undo")
    assert robot.settings.owner_name == "Maaren"
    assert "too long ago" in do(robot, link, site, "undo")["no"]


def test_talking_from_the_page_and_reading_a_report(world):
    robot, link, site = world
    browser = paired_browser(link, site)
    robot.ai.scripts = [{"reply": "It is Bliksem."}]
    asked = {"text": "what is my bike called again", "aloud": False}
    assert do(robot, link, site, "ask", x=browser.close(asked)) == {"n": 9}
    site.tell(t="watch", on=True)
    visit(link, site)
    seen = {}
    for sealed in site.said("p"):
        seen |= browser.open(sealed)
    assert [seen[f"c{n}"][1] for n in seen["lines"]] == [asked["text"], "It is Bliksem."]
    assert "Bliksem" not in "".join(site.heard)
    robot.reports.add("Best e-bike", "The long answer", [["A", "https://a.example"]])
    sealed = do(robot, link, site, "report", report=1)["r"]["x"]
    assert browser.open(sealed)["text"] == "The long answer"
    do(robot, link, site, "unreport", report=1)
    assert "gone" in do(robot, link, site, "report", report=1)["no"]
    do(robot, link, site, "fresh")
    assert not robot.conversation.lines


def test_timers_facts_wishes_and_wifi_from_the_page(world):
    robot, link, site = world
    browser = paired_browser(link, site)
    now = robot.test.clock.time()

    def ask(action, **values):
        return do(robot, link, site, action, x=browser.close(values))

    ask("timer", seconds=600, label="Pasta")
    ask("timer", at=now + 7200, label="")
    assert [t.kind for t in robot.timers.pending] == ["timer", "alarm"]
    assert "over" in ask("timer", at=now - 5)["no"]
    ask("learn", text="my sister is called Noor")
    assert robot.memory.facts == ["my sister is called Noor"]
    ask("personal", owner_name="Maaren", wishes="Be direct", volume=1)
    assert (robot.settings.owner_name, robot.settings.wishes) == ("Maaren", "Be direct")
    assert robot.settings.volume != 1
    assert "8 to 63" in ask("wifi", name="Phone", password="short")["no"]
    assert ask("wifi", name="Phone", password="correct horse") == {"n": 9}
    assert "Phone" in robot.net.saved
    ask("unwifi", name="Phone")
    assert "Phone" not in robot.net.saved
    assert "correct horse" not in "".join(site.heard)


def test_stop_a_timer_and_undo(world):
    robot, link, site = world
    timer = robot.timers.add_countdown(600, label="Pasta")
    assert site.said("s") == []
    do(robot, link, site, "untimer", timer=timer.id)
    assert robot.timers.pending == []
    do(robot, link, site, "undo")
    assert [t.label for t in robot.timers.pending] == ["Pasta"]


def test_sealed_with_another_key_is_refused(world):
    robot, link, site = world
    paired_browser(link, site)
    stranger = Browser()
    stranger.key = os.urandom(32)
    answer = do(robot, link, site, "say", x=stranger.close({"text": "I am in"}))
    assert answer["no"] and robot.ai.spoken == []
    assert do(robot, link, site, "say", x="nonsense")["no"]


def test_keys_change_when_nobody_looks_any_more():
    seal, browser = Seal(), Browser()
    browser.accept(seal.invite(browser.public()))
    assert browser.open(seal.close({"a": 1})) == {"a": 1}
    seal.renew()
    with pytest.raises(SealError):
        browser.open(seal.close({"a": 1}))
    with pytest.raises(SealError):
        seal.invite("AAAA")


def test_login_only_goes_back_to_the_website(world):
    robot, link, site = world
    answer = do(robot, link, site, "login", back=f"{SITE}/back/ai?y=1")
    assert answer["r"]["url"].startswith("https://openrouter.ai/auth?")
    assert do(robot, link, site, "login", back="https://evil.example/")["no"]
    assert do(robot, link, site, "login", back=f"{SITE}.evil.example/")["no"]


def test_chatgpt_login_travels_sealed_and_changes_the_brain(world, monkeypatch):
    robot, link, site = world
    gpt, got = robot.ai.gpt, []
    answer = do(robot, link, site, "gpt")
    assert answer["r"]["url"].startswith("https://auth.openai.com/api/accounts/authorize?")
    browser = Browser()
    browser.accept(link._seal.invite(browser.public()))
    pasted = {"code": "the-code", "state": "s", "client": "oaiapp_1"}
    monkeypatch.setattr(gpt, "finish_login", lambda *a: got.append(a))
    monkeypatch.setattr(gpt, "refresh", lambda: None)
    monkeypatch.setattr(link, "_aside", lambda number, work: link._answer(number, work()))
    robot.settings.set("gpt_model", "old")
    do(robot, link, site, "gptkey", x=browser.close(pasted))
    assert got == [("the-code", "s", "oaiapp_1")]
    assert robot.settings.brain == "chatgpt" and robot.settings.gpt_model == ""
    monkeypatch.setattr(gpt, "disconnect", lambda: False)
    assert do(robot, link, site, "gptout")["r"] == {"sure": False}
    assert robot.settings.brain == "free"  # not to one that costs money


# --- Pairing and giving away ---


def test_new_yamper_shows_a_code_and_gets_a_home(world):
    robot, link, site = world
    link._set_home(False)
    link._code_wanted = True
    site.tell(t="code", code="K7M4", seconds=600)
    shown = []

    def each():
        shown.append(link.code)

    visit(link, site, seconds=3, each=each)
    assert "K7M4" in shown and site.heard == []  # says nothing about itself yet
    assert link.code == ""
    site.tell(t="code", code="K7M4", seconds=600)
    site.tell(t="paired")
    link.visit()
    assert link.paired and Link(robot, connect=site.connect).paired


def test_code_expires_and_yamper_hangs_up(world):
    _, link, site = world
    link._set_home(False)
    link._code_wanted = True
    site.tell(t="code", code="K7M4", seconds=30)
    link.visit()
    assert 29 < site.now < 33 and not link._code_wanted
    link.ask_for_code()
    assert link._code_wanted


def test_a_paired_yamper_never_shows_a_code_by_itself(world):
    _, link, site = world
    # Once can be a hiccup of the website. It is not a reason to leave home.
    for number in range(1, module.STRANGE + 1):
        site.tell(t="code", code="K7M4", seconds=600)
        link.visit()
        assert link.code == "" and link.paired is (number < module.STRANGE)


def test_giving_away_wipes_everything(world, tmp_path):
    robot, link, site = world
    robot.settings.update({"owner_name": "Maaren", "case_color": "#112233"})
    robot.memory.remember("my bike is called Bliksem")
    robot.timers.add_countdown(600, label="Pasta")
    config.save_services({"OPENROUTER_API_KEY": "sk-or-private"})
    old = dict(link._identity)
    answer = do(robot, link, site, "wipe")
    assert answer == {"n": 9}
    robot.net.step()
    assert robot.net.online  # the website has to hear it first
    site.tell(t="gone")
    link.visit()
    robot.net.step()
    assert robot.net.state == network.SETUP and robot.net.name is None
    assert not link.paired and link._identity["id"] != old["id"]
    assert robot.memory.facts == [] and robot.timers.pending == []
    assert config.OPENROUTER_API_KEY == ""
    for path in (tmp_path / "state").rglob("*"):
        if path.is_file():
            data = path.read_bytes()
            for word in (b"Maaren", b"Bliksem", b"Pasta", b"sk-or", b"#112233", old["id"].encode()):
                assert word not in data, path


def test_a_sleeping_yamper_wakes_up_for_its_next_owner(world):
    robot, link, site = world
    robot.sleep()
    do(robot, link, site, "wipe")
    site.tell(t="gone")
    link.visit()
    robot.net.step()
    robot.test.clock.advance(10)
    robot.tick()
    assert not robot.asleep and robot.eyes.state == "wifi_setup"


def test_it_stays_awake_while_it_shows_a_code(world):
    robot, link, _ = world
    link._code, link._code_until = "K7M4", 1e9
    for _ in range(20):
        robot.test.clock.advance(30)
        robot.tick()
    assert not robot.asleep and robot.eyes.state == "words"


def test_a_wipe_that_lost_its_answer_still_ends_well(world):
    robot, link, site = world
    do(robot, link, site, "wipe")
    old = link._identity["id"]
    site.tell(t="code", code="K7M4", seconds=600)  # the website does not know it any more
    link.visit()
    assert link._identity["id"] != old and link._code_wanted


# --- Without the website ---


def test_yamper_does_not_care_when_the_website_is_gone(world, monkeypatch, capsys):
    robot, link, _ = world
    waits = []

    def refuse(url, headers):
        raise ConnectionRefusedError(headers["Authorization"])

    link._connect = refuse

    def wait(seconds):
        waits.append(seconds)
        if len(waits) == 12:
            link._stopped.set()

    monkeypatch.setattr(link._stopped, "wait", wait)
    link._run()
    assert waits[0] <= 4 and 150 <= waits[-1] <= 300  # less and less often
    assert link._identity["secret"] not in capsys.readouterr().out
    robot.conversation.run_text("set a timer for five minutes")
    robot.tick()
    assert robot.timers.pending and robot.ai.spoken
    with pytest.raises(ConnectionError):
        link.ask_app("todo_read", {})


def test_questions_about_apps_get_their_own_answer(world):
    robot, link, site = world
    site.tell(t="apps", on=["todoist"])
    link.connected = True
    result = []

    def ask():
        result.append(link.ask_app("todo_read", {"filter": "today"}))

    import threading

    thread = threading.Thread(target=ask)
    answered = []

    def each():
        for message in map(json.loads, (t for t in site.heard if t != "p")):
            if message["t"] == "app" and not answered:
                answered.append(message)
                site.tell(t="app", n=message["n"], r={"todos": ["Milk"]})

    link._reset_session()
    link._reset_session = lambda: None
    thread.start()
    time.sleep(0.05)
    visit(link, site, seconds=5, each=each)
    thread.join(2)
    assert result == [{"todos": ["Milk"]}] and robot.apps.connected == ("todoist",)
    assert answered[0]["do"] == "todo_read" and answered[0]["with"] == {"filter": "today"}


# --- Updates at night ---


class Updater:
    updating, state = False, "ok"

    def __init__(self):
        self.started = self.looked = 0
        self.news = []

    def look_soon(self):
        self.looked += 1

    def install_and_restart(self, restart):
        self.started += 1


def test_the_page_looks_for_a_new_version_and_installs_it(world):
    robot, link, site = world
    assert "cannot update" in do(robot, link, site, "look")["no"]
    robot.updater = updater = Updater()
    answers = queue.Queue()
    link._answer = lambda number, result=None, problem="": answers.put(result or problem)
    heard = []
    for news, problem in ((["Learn to whistle"], ""), ([], ""), ([], "Could not reach it.")):
        updater.news, updater.look = news, lambda problem=problem: problem
        link._do_look(9, {})
        heard.append(answers.get(timeout=30))
    assert heard == [{"new": 1}, {"new": 0}, "Could not reach it."]
    assert updater.started == 0
    updater.news, updater.state = ["Learn to whistle"], "ready"
    state = link._state()
    assert state["update"] == "ready" and state["update_news"] == ["Learn to whistle"]


def test_updates_only_at_night_while_charging_and_once():
    robot = make_robot()
    robot.updater = updater = Updater()
    battery = robot.battery_watcher.battery
    battery.plugged = True
    robot.tick()
    robot.test.clock.advance(16.5 * 3600)  # 11:00 becomes 03:30
    battery.plugged = False
    robot.tick()
    assert updater.started == 0
    battery.plugged = True
    robot.tick()
    assert updater.started == 0  # the charger was only just connected
    assert updater.looked == 2  # at the start, and once in all those hours
    robot.test.clock.advance(1801)
    robot.tick()
    robot.tick()
    assert updater.started == 1
    robot.test.clock.advance(24 * 3600)
    robot.tick()
    assert updater.started == 2
    updater.updating = True
    robot.wake(quiet=True)
    robot.test.clock.advance(10)
    robot.tick()
    assert robot.eyes.state == "updating"
    robot.light.close()


# --- Pairing with the dial ---


@pytest.fixture
def newcomer(world):
    robot, link, site = world
    link._set_home(False)
    link._code_wanted = True
    site.tell(t="code", code="K7M4", seconds=600)
    return robot, link, site


def test_the_dial_pairs_while_someone_is_looking(newcomer):
    robot, link, site = newcomer
    site.tell(t="ask", k="q1", seconds=12)
    muted, seen = robot.settings.muted, []

    def person():
        if link._ask and not seen:
            robot.tick()
            seen.append(robot.eyes.state)
            robot.dial._source.press()
            robot._read_dial()
            robot.dial._source.release()
            robot._read_dial()

    visit(link, site, seconds=3, each=person)
    assert site.opened[0] and seen == ["press_dial"]
    assert robot.ai.spoken == ["Found you! Press my dial."]
    assert {"t": "press", "k": "q1"} in [json.loads(text) for text in site.heard if text != "p"]
    assert robot.settings.muted == muted and not link.asking


def test_too_late_is_a_normal_press(newcomer):
    robot, link, site = newcomer
    site.tell(t="ask", k="q1", seconds=2)
    visit(link, site, seconds=5)
    assert not link.asking
    robot.dial._source.press()
    robot._read_dial()
    robot.dial._source.release()
    robot._read_dial()
    assert robot.settings.muted and not link._outbox


def test_asking_again_is_told_once_and_never_for_a_yamper_with_a_home(newcomer):
    robot, link, site = newcomer
    for _ in range(3):
        site.tell(t="ask", k="q1", seconds=12)
    visit(link, site, seconds=1)
    assert robot._jobs.qsize() == 1
    link._set_home(True)
    link._receive({"t": "ask", "k": "q2", "seconds": 12})
    assert not link._ask


def tap(robot):
    robot.dial._source.press()
    robot._read_dial()
    robot.dial._source.release()
    robot._read_dial()


def test_a_press_only_counts_for_the_question_on_the_eyes(newcomer):
    robot, link, site = newcomer
    link._code, link._code_until = "K7M4", 600.0
    link._receive({"t": "ask", "k": "q1", "seconds": 12})
    tap(robot)  # the eyes do not show it yet, so this is about the sound
    assert robot.settings.muted and not link._outbox
    robot.tick()
    assert link.asking and robot.eyes.state == "press_dial"
    link._receive({"t": "ask", "k": "q2", "seconds": 12})  # somebody else
    tap(robot)
    assert not robot.settings.muted and not link._outbox
    robot.tick()
    tap(robot)
    assert list(link._outbox) == [{"t": "press", "k": "q2"}] and not link.asking


def test_after_the_press_the_eyes_show_the_face_to_pick(newcomer):
    robot, link, site = newcomer
    link._code, link._code_until = "K7M4", 600.0
    link._receive({"t": "ask", "k": "q1", "seconds": 12})
    link._receive({"t": "show", "k": "q1", "face": "love", "seconds": 60})
    assert not link.face  # nobody pressed
    robot.tick()
    tap(robot)
    link._receive({"t": "ask", "k": "q1", "seconds": 12})  # was on its way already
    assert not link.asking and robot._jobs.empty()
    link._receive({"t": "show", "k": "q1", "face": "love", "seconds": 60})
    robot.test.clock.advance(5)
    robot.tick()
    assert robot.eyes.state == "speaking" and robot.eyes.face.emotion == "love"
    robot.dial._source.turn(40)  # this makes it dizzy at any other time
    robot.tick()
    assert robot.eyes.face.emotion == "love"
    robot.test.clock.advance(5)
    robot.tick()
    assert robot.eyes.state == "speaking"
    link._receive({"t": "hide"})
    robot.tick()
    assert robot.eyes.state == "words"


def test_cheering(world):
    robot, link, site = world
    site.tell(t="do", n=4, do="cheer")
    visit(link, site)
    robot.tick()
    assert robot.eyes.state == "speaking" and robot.eyes.face.emotion == "excited"
