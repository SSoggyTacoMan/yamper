import threading
import time
from pathlib import Path

import numpy as np
import pytest
from yamper import config, resources, wake
from yamper.dsp import decode
from yamper.hardware import FakeMicrophone, SoundDeviceMicrophone
from yamper.settings import Settings
from yamper.simulate import SimBattery, fixture_audio
from yamper.wake import Ears

from tests.fakes import make_robot
from tests.test_face_hardware import FakeSD, FakeStream

DATA = Path(__file__).with_name("data")
NAME = np.full(1600, 777, dtype=np.int16)  # the "wake word" in these tests


class FakeDetector:
    def __init__(self, phrase):
        self.phrase = phrase

    def heard(self, chunk):
        return chunk[0] == 777


def until(condition, seconds=3.0):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.005)
    return False


@pytest.fixture
def robot():
    battery = SimBattery(80, plugged=True)
    robot = make_robot(
        battery=battery, scripts=[{"transcript": "why is it cold", "reply": "Winter."}]
    )
    robot.ears = Ears(robot.conversation.microphone, load=FakeDetector)
    robot.test.battery = battery
    robot.tick()
    yield robot
    robot.ears.close()
    robot.light.close()


def test_wake_words_in_config_and_settings_are_the_same():
    assert frozenset(wake.CHOICES) == config.WAKE_WORDS
    assert Settings().wake_word == "off"


def test_ears_are_closed_unless_turned_on_and_charging(robot):
    robot._open_ears()
    assert not robot.ears.listening  # off by default

    robot.settings.set("wake_word", "hey jarvis")
    robot._open_ears()
    assert robot.ears.listening and robot.light.pattern == "waiting"

    robot.test.battery.plugged = False
    robot.tick()
    robot._open_ears()
    assert not robot.ears.listening and robot.light.pattern == "off"
    assert robot.conversation.microphone.listening == 0


@pytest.mark.parametrize("reason", ["offline", "hot"])
def test_ears_close_when_offline_or_hot(robot, reason):
    robot.settings.set("wake_word", "hey jarvis")
    robot._open_ears()
    assert robot.ears.listening
    if reason == "offline":
        robot.net.state = "offline"
    else:
        robot._hot = True
    robot._open_ears()
    assert not robot.ears.listening


def test_heat_is_measured(monkeypatch):
    monkeypatch.setattr(resources, "_temperature", lambda: resources.HOT + 1)
    assert resources.is_hot()
    monkeypatch.setattr(resources, "_temperature", lambda: None)
    assert not resources.is_hot()


def test_light_shows_an_open_microphone_even_without_light_effects(robot):
    robot.settings.set("led_effects", False)
    robot.settings.set("wake_word", "hey jarvis")
    robot._open_ears()
    assert robot.light.pattern == "waiting"
    assert until(lambda: robot.light._led.on)  # it blinks
    assert until(lambda: not robot.light._led.on)  # and is never steady


def test_calling_starts_a_conversation_without_the_button(robot):
    clock = robot.test.clock
    microphone = robot.conversation.microphone
    microphone.recordings = [fixture_audio(seconds=1.5)]
    microphone.on_chunk = lambda _number: clock.advance(0.1)
    opened_during_recording = []
    original = microphone.record

    def record(*arguments):
        opened_during_recording.append((microphone.listening, robot.light.pattern))
        return original(*arguments)

    microphone.record = record
    robot.settings.set("wake_word", "hey jarvis")
    robot.sleep()
    robot._open_ears()
    microphone.overheard.append(NAME)
    assert until(robot.ears._called.is_set)
    assert robot.ears.called() and not robot.ears.called()
    robot.on_call()
    assert robot.ai.spoken == ["Winter."]
    assert not robot.asleep
    # The question and the follow-up both had the microphone for themselves.
    assert opened_during_recording == [(0, "recording")] * 2
    assert robot.stats.summary()["totals"]["wake_words"] == 1


def test_light_blinks_before_the_microphone_opens(robot):
    microphone = robot.conversation.microphone
    seen = []
    listen = microphone.listen

    def watching(keep_going):
        seen.append(robot.light.pattern)
        return listen(keep_going)

    microphone.listen = watching
    opened = robot.ears.open

    def slow_open(phrase):
        opened(phrase)
        assert until(lambda: seen)  # the microphone is open before the caller goes on

    robot.ears.open = slow_open
    robot.settings.set("wake_word", "alexa")
    robot._open_ears()
    assert seen == ["waiting"]


def test_false_alarm_ends_without_a_word(robot):
    robot.conversation.microphone.on_chunk = lambda _number: robot.test.clock.advance(0.1)
    robot.on_call()
    assert robot.ai.spoken == [] and robot.ai.transcribed == []


def test_own_voice_and_alarms_close_the_ears(robot):
    robot.settings.set("wake_word", "hey jarvis")
    robot._open_ears()
    during = []
    speak = robot.ai.speak

    def watching(*arguments, **options):
        during.append(robot.conversation.microphone.listening)
        return speak(*arguments, **options)

    robot.ai.speak = watching
    robot.say("Hello, my name is Jarvis")
    robot._open_ears()
    robot.timers.add_countdown(1)
    robot.test.clock.advance(2)
    threading.Timer(0.3, robot.button.tap).start()
    robot.tick()
    assert during == [0, 0]


def test_main_loop_answers_a_call(robot):
    robot.conversation.microphone.on_chunk = lambda _number: robot.test.clock.advance(0.1)
    robot.conversation.microphone.recordings = [fixture_audio(seconds=1.0)]
    robot.conversation.microphone.overheard.append(NAME)
    robot.settings.set("wake_word", "hey jarvis")
    robot.button.wait_for_press = lambda timeout=None: bool(time.sleep(0.01))

    def stop():
        until(lambda: robot.ai.spoken)
        robot.stop()

    threading.Thread(target=stop, daemon=True).start()
    robot.run()
    assert robot.ai.spoken == ["Winter."]


@pytest.mark.parametrize(
    ("error", "words"),
    [
        (ImportError("x"), "not installed"),
        (FileNotFoundError("x"), "custom model"),
        (ValueError("x"), "could not be loaded"),
    ],
)
def test_problems_are_explained_and_retried_later(error, words, capsys):
    now = [0.0]
    attempts = []

    def load(phrase):
        attempts.append(phrase)
        raise error

    ears = Ears(FakeMicrophone(), load=load, monotonic=lambda: now[0])
    for _ in range(3):
        ears.open("custom")
        assert until(lambda: not ears.listening)
    assert attempts == ["custom"] and words in ears.problem
    now[0] = wake.RETRY_SECONDS + 1
    ears.open("custom")
    assert until(lambda: len(attempts) == 2)
    ears.retry()
    assert ears.problem == ""


def test_broken_microphone_does_not_stop_the_robot():
    microphone = FakeMicrophone()
    microphone.fail = True
    ears = Ears(microphone, load=FakeDetector)
    ears.open("alexa")
    assert until(lambda: "microphone" in ears.problem)


def test_listening_keeps_no_sound():
    stream = FakeStream([np.full((1600, 1), n, dtype=np.int16) for n in (1, 2, 777, 4)])
    seen = []

    def keep_going(chunk):
        if chunk is not None:
            seen.append(int(chunk[0]))
        return chunk is None or chunk[0] != 777

    assert SoundDeviceMicrophone(FakeSD(stream)).listen(keep_going) is None
    assert seen == [1, 2, 777]
    assert stream.stopped and stream.closed


def test_custom_phrase_needs_a_model():
    pytest.importorskip("pymicro_wakeword")
    with pytest.raises(FileNotFoundError):
        wake.load_detector("custom")


@pytest.mark.parametrize("phrase", ["hey yamper", "hey jarvis"])
def test_real_models_hear_their_own_phrase_and_not_the_other(phrase):
    pytest.importorskip("sherpa_onnx" if phrase == wake.YAMPER else "pymicro_wakeword")
    heard = {}
    for name in ("hey_yamper", "hey_jarvis"):
        clip = decode((DATA / f"{name}.wav").read_bytes())
        quiet = np.zeros(12800, dtype=np.int16)
        sound = np.concatenate([quiet, clip.samples, quiet])
        detector = wake.load_detector(phrase)
        chunks = [sound[start : start + 1600] for start in range(0, len(sound), 1600)]
        heard[name] = any([detector.heard(chunk) for chunk in chunks])
    assert heard == {name: name == phrase.replace(" ", "_") for name in heard}


def test_every_built_in_phrase_loads():
    pytest.importorskip("pymicro_wakeword")
    for phrase in wake.PHRASES:
        assert wake.load_detector(phrase).heard(np.zeros(1600, dtype=np.int16)) is False
