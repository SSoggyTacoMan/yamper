"""Mistakes that were found by trying to break Yamper. None of this ran on a real Pi."""

import io
import json
import os
import re
import socket
import threading
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import pytest
from dotenv import dotenv_values
from yamper import battery, config, errors, resources, state
from yamper.clock import VirtualClock
from yamper.face import blank
from yamper.hardware import OledDisplay
from yamper.memory import Memory, from_speaker, learnable_fact
from yamper.mood import Mood
from yamper.providers import CloudAI
from yamper.reply_text import ReplyReader, sounds_like
from yamper.simulate import fixture_audio
from yamper.skills import parse_clock
from yamper.state import JsonFile
from yamper.stats import Stats
from yamper.timers import Timers

from tests.fakes import hold_to_talk, make_robot

SPEECH = fixture_audio()
NAN, INFINITE = float("nan"), float("inf")


@pytest.fixture
def robot():
    robot = make_robot()
    yield robot
    robot.light.close()


# --- Files and settings ---


@pytest.mark.parametrize(
    ("kind", "data"),
    [
        (Stats, {"totals": [1]}),
        (Stats, {"battery": 5}),
        (Stats, {"battery": [[], [1, 2, "x"], [NAN, 1, 0]]}),
        (Memory, {"facts": 5, "topics": 5}),
        (Memory, {"first_met": INFINITE}),
        (Timers, {"timers": 5}),
        (Timers, {"timers": [{"id": 1, "kind": "alarm", "due": INFINITE}]}),
        (Mood, {"energy": NAN, "happiness": INFINITE, "updated": NAN}),
    ],
)
def test_damaged_state_files_do_not_stop_yamper(kind, data, tmp_path):
    store = JsonFile(tmp_path / "file.json")
    store.path.write_text(json.dumps(data))
    loaded = kind(store=store, clock=VirtualClock())
    if isinstance(loaded, Stats):
        loaded.note_battery(50, False)
        assert len(loaded.summary()["battery"]) == 1
    elif isinstance(loaded, Memory):
        assert loaded.facts == loaded.topics == []
        json.dumps(loaded.export(), allow_nan=False)
    elif isinstance(loaded, Timers):
        assert loaded.pending == []
    else:
        loaded.tick(hour=12)
        assert 0 <= loaded.energy <= 1 and 0 <= loaded.happiness <= 1


def test_every_line_of_the_example_works_when_uncommented():
    example = (Path(__file__).resolve().parents[1] / ".env.example").read_text()
    lines = re.findall(r"^# ?([A-Z_]+=.*)$", example, re.MULTILINE)
    assert len(lines) > 30
    for line in lines:
        # systemd reads the file as well and does not know comments behind a value.
        assert "#" not in line and "(" not in line
        config.load_config(dict(dotenv_values(stream=io.StringIO(line))))


@pytest.mark.parametrize("value", ["nan", "inf"])
def test_numbers_must_be_real_numbers(value):
    with pytest.raises(config.ConfigError, match="must be a number"):
        config.load_config({"BATTERY_CRITICAL_PERCENT": value})


def test_leftovers_in_the_speech_cache_are_cleaned():
    folder = state.state_dir() / "cache" / "speech"
    folder.mkdir(parents=True)
    leftover, speech = folder / ".abc.wav.x1y2z3w4", folder / "abc.wav"
    for file in (leftover, speech):
        file.write_bytes(b"x")
        os.utime(file, (1, 1))
    resources.clean_temporary_files()
    assert not leftover.exists() and speech.exists()


# --- Memory ---


@pytest.mark.parametrize(
    "sentence",
    [
        "do i like pizza",
        "what if i hate school",
        "my sister thinks i like trains",
        "i never said i like fish",
    ],
)
def test_only_learns_what_someone_says_about_themselves(sentence):
    assert learnable_fact(sentence) is None


@pytest.mark.parametrize(
    ("sentence", "fact"),
    [
        ("Hey Yamper, I love trains!", "I love trains"),
        ("It is sunny. I like the sun.", "I like the sun"),
        ("I think my favourite colour is blue", "my favourite colour is blue"),
    ],
)
def test_still_learns_from_ordinary_sentences(sentence, fact):
    assert learnable_fact(sentence) == fact


def test_a_changed_opinion_replaces_the_old_one():
    memory = Memory(clock=VirtualClock())
    memory.remember("I like spinach")
    memory.remember("I like trains")
    memory.remember("I don't like spinach")
    assert memory.facts == ["I like trains", "I don't like spinach"]


@pytest.mark.parametrize(
    ("said", "repeated"),
    [
        ("you are my best friend", "I am your best friend"),
        ("I was born in May", "you were born in May"),
        ("the red ball is yours", "the red ball is mine"),
        ("I like you", "you like me"),
        ("I am seven and you have two eyes", "you are seven and I have two eyes"),
    ],
)
def test_facts_are_said_back_correctly(said, repeated):
    assert from_speaker(said) == repeated


def test_a_press_does_not_cancel_forgetting(robot):
    robot.settings.set("owner_name", "Sam")
    robot.skills.handle("forget everything")
    speak = robot.ai.speak

    def slow(text, voice="", rate=1.0):
        robot.button.tap()
        time.sleep(0.2)
        return speak(text, voice, rate)

    robot.ai.speak = slow
    robot.ai.scripts = [{"transcript": "yes"}]
    hold_to_talk(robot, SPEECH)
    assert robot.settings.owner_name == ""


# --- Voice ---


@pytest.mark.parametrize("size", [1, 5, 200])
def test_thoughts_of_the_model_are_not_spoken(size):
    text = "<think>The user wants. A joke.</think>[happy] Is 3 <5? Yes it is. Bye now, friend. 1 <"
    reader = ReplyReader()
    spoken = []
    for start in range(0, len(text), size):
        spoken += reader.feed(text[start : start + size])
    spoken += reader.finish()
    assert (
        " ".join(sentence for sentence, _ in spoken) == "Is 3 <5? Yes it is. Bye now, friend. 1 <"
    )
    assert spoken[0][1] == "happy"


def test_an_answer_without_words_is_explained(robot):
    robot.ai.scripts = [{"transcript": "why is it dark", "reply": "<think>Hmm, let me see"}]
    hold_to_talk(robot, SPEECH)
    assert robot.ai.spoken == [errors.SPOKEN[errors.EMPTY]]


def test_an_answer_with_the_words_of_the_question_is_not_an_echo():
    question = "Do you want me to forget everything about you?"
    assert not sounds_like("forget everything about me", question)
    assert sounds_like("you want me to forget everything", question)


def test_raw_sound_that_starts_like_an_mp3_is_not_one():
    samples = np.array([-1, -1, 500, 600] * 100, dtype="<i2")
    assert len(CloudAI._decoded(samples.tobytes(), raw_rate=24000).samples) == 400


# --- Timers, battery and eyes ---


def test_a_timer_rings_without_sound_effects(robot):
    lengths = []
    play = robot.voice.speaker.play

    def listen(clip, *args):
        lengths.append(clip.seconds)
        return play(clip, *args)

    robot.voice.speaker.play = listen
    robot.timers.add_countdown(5)
    robot.test.clock.advance(6)
    threading.Timer(1.0, robot.button.tap).start()
    robot.tick()
    assert len(lengths) >= 3


def test_alarm_after_the_clocks_change_is_on_time(monkeypatch):
    monkeypatch.setenv("TZ", "Europe/Amsterdam")
    evening = datetime.fromisoformat("2026-03-28T21:00:00+01:00")
    now = VirtualClock(start=evening.timestamp()).now()
    alarm = parse_clock("7:30 am", now)
    assert alarm.timestamp() == datetime.fromisoformat("2026-03-29T07:30:00+02:00").timestamp()


def test_battery_does_not_wait_for_a_server_that_keeps_the_line_open():
    server = socket.create_server(("127.0.0.1", 0))
    open_lines = []

    def serve():
        for reply in (b"single\nbattery: 42\n", b"battery_power_plugged: true\n"):
            connection, _ = server.accept()
            open_lines.append(connection)
            connection.recv(100)
            connection.sendall(reply)

    threading.Thread(target=serve, daemon=True).start()
    started = time.monotonic()
    reading = battery.PiSugarBattery("127.0.0.1", server.getsockname()[1], "").read()
    assert reading == battery.BatteryReading(42, True)
    assert time.monotonic() - started < 0.9
    for line in (*open_lines, server):
        line.close()


def test_a_display_that_fails_while_it_comes_back_is_tried_again():
    class Loose:
        def contrast(self, value):
            raise OSError("loose wire")

    display = OledDisplay(0x3C, factory=lambda _address: Loose())
    display._retry_at = 0.0
    display.display(blank())
    assert not display.connected
