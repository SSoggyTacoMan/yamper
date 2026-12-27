"""The dial and its menu, with the kernel's own file format and without a real kernel."""

import os
import struct
import threading
import time

import numpy as np
import pytest
from yamper import menu, network, wake
from yamper.clock import VirtualClock
from yamper.dial import Dial, Moved
from yamper.dsp import Clip
from yamper.face import CX, MIN_TEXT, SCREENS, WIDEST, Face, _font, short_lines
from yamper.hardware import FakeDial, KernelDial

from tests.fakes import hold_to_talk, make_robot

TONE = Clip(np.array([900, -900, 900], dtype=np.int16), 8000)


@pytest.fixture
def robot():
    robot = make_robot()
    robot.ai.speak_offline = lambda text, rate=1.0: robot.ai.offline.append(text) or TONE
    robot.ai.offline = []
    robot.tick()
    yield robot
    robot.light.close()


def play(robot, *steps):
    """Feed one thing to the dial every time the menu looks at it."""
    source = robot.dial._source
    todo = list(steps)
    sleep = robot.clock.sleep

    def next_step(seconds):
        sleep(seconds)
        if source.pressed:
            if source.pressed != "hold":
                source.release()
        elif todo:
            step = todo.pop(0)
            if step == "press":
                source.press()
            elif step == "hold":
                source.pressed = "hold"
            else:
                source.turn(step)

    robot.clock.sleep = next_step
    robot.open_menu()
    robot.clock.sleep = sleep
    source.release()
    robot.dial.read()
    return robot


# --- The part itself ---


def test_kernel_events_become_clicks_and_presses(tmp_path):
    pipes = {}
    for number, name in enumerate(("vc4-hdmi", "rotary@5", "button@d")):
        folder = tmp_path / "class" / f"event{number}" / "device"
        folder.mkdir(parents=True)
        (folder / "name").write_text(name + "\n")
        (tmp_path / "dev").mkdir(exist_ok=True)
        os.mkfifo(tmp_path / "dev" / f"event{number}")
    dial_type = KernelDial(tmp_path / "class", tmp_path / "dev")
    for name, number in (("turn", 1), ("press", 2)):
        pipes[name] = os.open(tmp_path / "dev" / f"event{number}", os.O_WRONLY)

    def event(pipe, kind, value):
        # Every real event is followed by an empty one.
        os.write(pipes[pipe], struct.pack("llHHi", 0, 0, kind, 0, value) + bytes(24))

    for value in (1, 1, -1, 1):
        event("turn", 2, value)
    assert dial_type.turned() == 2 and dial_type.turned() == 0
    event("press", 1, 1)
    assert dial_type.is_pressed()
    event("press", 1, 0)
    assert not dial_type.is_pressed()
    dial_type.cleanup()
    for pipe in pipes.values():
        os.close(pipe)
    with pytest.raises(FileNotFoundError, match="rotary"):
        KernelDial(tmp_path / "nothing", tmp_path / "dev")


def test_tap_hold_and_turning_while_pressed():
    clock, source = VirtualClock(), FakeDial()
    dial = Dial(source, clock)
    assert not dial.read()
    source.press()
    assert not dial.read()
    clock.advance(0.2)
    source.release()
    assert dial.read() == Moved(tapped=True)
    source.press()
    dial.read()
    clock.advance(0.8)
    assert dial.read() == Moved(held=True)
    assert not dial.read()  # says it once
    source.release()
    assert not dial.read()  # letting go after holding is not a tap
    source.press()
    source.turn(2)
    assert dial.read() == Moved(2)
    source.release()
    assert not dial.read()


# --- Volume and mute ---


def test_turning_changes_the_volume_and_pressing_mutes(robot):
    robot.settings.set("volume", 50)
    robot.dial._source.turn(3)
    robot.tick()
    assert robot.settings.volume == 65
    assert robot.eyes.state == "level" and robot.eyes.face.data == {"percent": 65}
    robot.dial._source.turn(-40)
    robot.tick()
    assert robot.settings.volume == 0
    robot.dial._source.press()
    robot.tick()
    robot.dial._source.release()
    robot.tick()
    assert robot.settings.muted and robot.eyes.state == "muted"
    robot.dial._source.turn(1)
    robot.tick()
    assert not robot.settings.muted and robot.settings.volume == 5


def test_volume_works_while_yamper_talks_and_leaves_the_eyes_alone(robot):
    robot.settings.set("volume", 50)
    robot.test.clock.advance(5)
    robot.eyes.states.clear()
    waiting = threading.Event()
    robot.voice.speaker.play = lambda *_a, **_k: waiting.wait(5)

    def turn():
        robot.dial._source.turn(2)
        while robot.settings.volume != 60:
            time.sleep(0.01)
        waiting.set()

    threading.Thread(target=turn, daemon=True).start()
    robot.say("A long story")
    assert robot.settings.volume == 60 and "level" not in robot.eyes.states


def test_dial_wakes_yamper_but_not_with_a_speech(robot):
    robot.sleep()
    robot.dial._source.turn(1)
    robot.tick()
    assert not robot.asleep and robot.ai.spoken == []


# --- The menu ---


def test_menu_speaks_every_choice_without_internet(robot):
    robot.net.state = network.OFFLINE

    def no_internet(*_args, **_kwargs):
        raise AssertionError("the menu must not wait for the internet")

    robot.ai.speak = no_internet
    play(robot, *([1] * len(menu.ITEMS)), "hold")
    deadline = time.monotonic() + 3
    while len(robot.ai.offline) < 7 and time.monotonic() < deadline:
        time.sleep(0.01)
    assert set(robot.ai.offline) >= {f"{item}." for item in menu.ITEMS}
    assert {"menu"} <= set(robot.eyes.states)


def test_menu_prefers_the_nice_voice_when_it_was_fetched_before(robot):
    robot.voice.synthesize(menu.DONE_LINE, common=True)
    robot.speak(menu.DONE_LINE, quick=True)
    assert menu.DONE_LINE not in robot.ai.offline


def test_every_fixed_menu_line_is_fetched_beforehand():
    from yamper.robot import OFFLINE_LINES

    assert set(menu.LINES) <= set(OFFLINE_LINES)
    assert {menu.brightness_line(p) for p in range(10, 101, 10)} <= set(menu.LINES)


def test_menu_brightness_and_wake_word(robot):
    robot.settings.set("brightness", 80)
    play(robot, "press", -3, "press")
    assert robot.settings.brightness == 50
    play(robot, 1, "press", 1, "press")
    assert robot.settings.wake_word == wake.YAMPER  # one further than "off"


def test_menu_sleep_status_and_wifi(robot):
    play(robot, -1, "press")
    assert robot.asleep
    robot.wake(quiet=True)
    robot.ai.has_chat_key = lambda: False
    play(robot, -2, "press")
    assert robot.ai.spoken[-1] == "My battery is at 80 percent. I'm online. I have no brain yet."
    play(robot, -3, "press")
    robot.net.step()
    assert robot.net.state == network.SETUP


def test_menu_pairing_only_without_a_home(robot):
    asked = []

    class Link:
        paired, code = True, ""

        def ask_for_code(self):
            asked.append(1)

    robot.link = Link()
    play(robot, 2, "press")
    assert menu.HOME_LINE in robot.ai.offline and not asked
    robot.link.paired = False
    play(robot, 2, "press")
    assert menu.CODE_LINE in robot.ai.offline and asked
    robot.net.state = network.OFFLINE
    play(robot, 2, "press")
    assert menu.NO_WIFI_LINE in robot.ai.offline


def test_a_cancelled_line_is_not_made_any_more(robot):
    cancel = threading.Event()
    cancel.set()
    assert robot.voice.say(menu.OPEN_LINE, quick=True, cancel=cancel)
    assert menu.OPEN_LINE not in robot.ai.offline


def test_menu_leaves_by_itself_and_by_the_button(robot):
    before = robot.settings.as_dict()
    started = robot.clock.monotonic()
    play(robot)
    assert robot.clock.monotonic() - started >= menu.LEAVE_SECONDS
    robot.button.tap()
    play(robot, 1)
    assert robot.settings.as_dict() == before


def test_holding_during_a_conversation_does_not_open_the_menu(robot):
    robot.dial._source.press()
    hold_to_talk(robot, None)
    robot.dial._source.release()
    assert not robot._menu_wanted


def test_holding_stops_a_sentence_and_opens_the_menu(robot):
    waiting = threading.Event()
    robot.voice.speaker.play = lambda clip, gain, cancel, level=None: cancel.wait(5)
    robot.dial._source.press()

    def let_time_pass():
        while not robot._menu_wanted and not waiting.wait(0.02):
            robot.test.clock.advance(0.1)

    threading.Thread(target=let_time_pass, daemon=True).start()
    started = time.monotonic()
    robot.say("A long story")
    waiting.set()
    assert robot._menu_wanted and time.monotonic() - started < 3


# --- Text on the eyes ---

LONG = "Take the enormous pizza out of the oven"
WORST = {
    "wifi_setup": [{"ssid": "Yamper Setup"}, {"ssid": "X" * 32, "password": "W" * 20}],
    "wifi_error": [{}, {"text": "wrong password"}, {"text": "WiFi not found"}],
    "words": [{"left": "W8", "right": "M4"}, {"left": "yamper.", "right": "ssoggy.com"}],
    "menu": [{"left": item, "at": 0, "count": 6} for item in menu.ITEMS]
    + [{"left": "Wake word", "right": name} for _, name in menu.WAKE_WORDS],
    "alarm": [{"label": LONG}, {"label": ""}, {"label": "Donaudampfschifffahrt"}],
    "timer": [{"seconds": 90000}, {"seconds": 5}],
    "level": [{"percent": 100}],
    "power_off": [{"seconds": 30}],
    "clock": [{"text": "23:59"}],
}


@pytest.mark.parametrize("state", sorted(SCREENS))
def test_text_on_the_eyes_can_be_read(state, monkeypatch):
    """At least 2.5 mm high, at most two short lines, and nothing falls off the edge."""
    from yamper import face as module

    written = []
    real = module._text

    def text(draw, words, y, size):
        written.append(words)
        real(draw, words, y, size)

    monkeypatch.setattr(module, "_text", text)
    drawn = []
    original = module.ImageDraw.ImageDraw.text

    def watch(self, xy, words, font=None, **options):
        drawn.append((words, font))
        original(self, xy, words, font=font, **options)

    monkeypatch.setattr(module.ImageDraw.ImageDraw, "text", watch)
    for data in WORST.get(state, [{"percent": 100}]):
        for age in (0.1, 5.0):
            written.clear()
            drawn.clear()
            face = Face(seed=1)
            face.set_state(state, 0.0, **data)
            face.frame(0.0)
            face.frame(age)
            assert len(drawn) <= 2 * 2 * 2  # two eyes, two lines, two frames
            for words, font in drawn:
                left, top, right, bottom = font.getbbox("H")
                assert (bottom - top) * 10.86 / 64 >= 2.5, words
                assert font.getlength(words) <= WIDEST, words


def test_long_labels_become_two_short_lines():
    assert short_lines("Pasta!") == ["Pasta!"]
    lines = short_lines(LONG)
    assert len(lines) == 2 and lines[1].endswith("…")
    assert all(_font(MIN_TEXT).getlength(line) <= WIDEST for line in lines)
    assert CX == 64
