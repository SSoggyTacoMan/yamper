import threading
import time

import pytest
from yamper import config, errors
from yamper.hardware import FakeMicrophone, FakeSpeaker
from yamper.simulate import MockAI, fixture_audio

from tests.fakes import hold_to_talk, make_robot

SPEECH = fixture_audio(seconds=1.5)


@pytest.fixture
def robot():
    robot = make_robot(
        scripts=[{"transcript": "why is the sky blue", "reply": "Because of light."}]
    )
    yield robot
    robot.light.close()


def test_hold_to_talk_answers_and_listens_again(robot):
    microphone = hold_to_talk(robot, SPEECH)
    assert robot.ai.spoken == ["Because of light."]
    assert microphone.opened == 2  # the question and one silent follow-up
    assert len(robot.ai.transcribed) == 1  # silence is never sent anywhere
    states = robot.eyes.states
    assert states[:3] == ["listening", "thinking", "speaking"]
    assert robot.conversation.history[-1]["content"] == "Because of light."


def test_recording_light_is_on_exactly_while_the_microphone_is_open():
    robot = make_robot(scripts=[{"transcript": "hi there", "reply": "Hello you."}])
    seen = []
    original = FakeMicrophone.record

    class Watching(FakeMicrophone):
        def record(self, keep_going, max_seconds):
            seen.append(robot.light.pattern)
            result = original(self, keep_going, max_seconds)
            seen.append(robot.light.pattern)
            return result

    clock, button = robot.test.clock, robot.button

    def on_chunk(number):
        clock.advance(0.1)
        if number > 12:
            button.release()

    robot.conversation.microphone = Watching(SPEECH, on_chunk=on_chunk)
    button.press()
    button.wait_for_press(0)
    robot.on_press()
    assert seen and set(seen) == {"recording"}
    assert robot.light.pattern == "off"
    robot.light.close()


def test_follow_up_needs_no_button_and_stops_at_the_limit(monkeypatch):
    monkeypatch.setattr(config, "MAX_FOLLOW_UPS", 2)
    turns = [
        {"transcript": f"question number {n} please", "reply": f"Answer {n}."} for n in range(9)
    ]
    robot = make_robot(scripts=turns)
    hold_to_talk(robot, *[SPEECH] * 9)
    assert robot.ai.spoken == ["Answer 0.", "Answer 1.", "Answer 2."]
    # The model sees the earlier turns.
    assert [m["role"] for m in robot.ai.messages[-1]] == [
        "system", "user", "assistant", "user", "assistant", "user",
    ]  # fmt: skip
    robot.light.close()


def test_a_stop_ends_the_conversation_instead_of_waiting_for_another_question(robot):
    say, robot.ai.speak = robot.ai.speak, None

    def speak(*args, **options):
        robot.stop()  # someone turns Yamper off while it answers
        return say(*args, **options)

    robot.ai.speak = speak
    assert hold_to_talk(robot, *[SPEECH] * 5).opened == 1
    assert len(robot.ai.spoken) == 1


def test_follow_up_off_and_goodbye_end_the_conversation(robot):
    robot.settings.set("follow_up_seconds", 0)
    assert hold_to_talk(robot, SPEECH).opened == 1

    robot.settings.set("follow_up_seconds", 8)
    robot.ai.scripts = [{"transcript": "bye"}]
    assert hold_to_talk(robot, SPEECH).opened == 1


def test_own_voice_in_the_follow_up_is_ignored():
    robot = make_robot(
        scripts=[
            {"transcript": "tell me about cats", "reply": "Cats are soft little hunters."},
            {"transcript": "cats are soft little hunters", "reply": "Never said."},
        ]
    )
    hold_to_talk(robot, SPEECH, SPEECH)
    assert robot.ai.spoken == ["Cats are soft little hunters."]
    robot.light.close()


def test_tap_listens_until_silence(robot):
    clock, button = robot.test.clock, robot.button
    robot.conversation.microphone = FakeMicrophone(
        fixture_audio(seconds=2.0), on_chunk=lambda _n: (clock.advance(0.1), button.release())
    )
    button.press()
    button.wait_for_press(0)
    robot.on_press()
    assert robot.ai.spoken == ["Because of light."]


def test_hold_mode_ignores_a_tap_and_silence_is_explained(robot):
    robot.settings.set("talk_mode", "hold")
    hold_to_talk(robot, SPEECH, seconds=0)
    assert robot.ai.transcribed == []
    hold_to_talk(robot, None)
    assert robot.ai.transcribed == []
    assert robot.ai.spoken == [errors.SPOKEN[errors.NO_SPEECH]]


def test_local_skill_needs_no_language_model():
    robot = make_robot(scripts=[{"transcript": "What time is it?"}])
    hold_to_talk(robot, SPEECH)
    assert robot.ai.messages == []
    assert robot.ai.spoken == ["It's 11 AM."]
    assert "clock" in robot.eyes.states
    robot.light.close()


def test_question_back_is_answered_without_the_button():
    robot = make_robot(scripts=[{"transcript": "turn off"}, {"transcript": "yes"}])
    robot.settings.set("follow_up_seconds", 0)
    hold_to_talk(robot, SPEECH, SPEECH)
    assert robot.test.power.calls == ["shutdown"]
    robot.light.close()


@pytest.mark.parametrize("kind", sorted(set(errors.SPOKEN) - {errors.NO_SPEECH}))
def test_every_failure_is_spoken_once_and_leaves_yamper_usable(kind):
    robot = make_robot(scripts=[{"transcript": "why is the sky blue", "error": kind}])
    hold_to_talk(robot, SPEECH)
    assert robot.ai.spoken == [errors.SPOKEN[kind]]
    assert errors.EYES.get(kind, "error") in robot.eyes.states
    assert robot.stats.summary()["last_error"]["kind"] == kind
    assert robot.conversation.history == []
    robot.ai.scripts = [{"transcript": "are you there now", "reply": "Yes, I am."}]
    hold_to_talk(robot, SPEECH)
    assert robot.ai.spoken[-1] == "Yes, I am."
    robot.light.close()


def test_broken_microphone_is_explained():
    robot = make_robot()
    robot.conversation.microphone.fail = True
    robot.button.tap()
    robot.button.wait_for_press(0)
    robot.on_press()
    assert "microphone" in robot.ai.spoken[0]
    robot.light.close()


def test_broken_speaker_does_not_crash():
    robot = make_robot(
        scripts=[{"transcript": "why is it dark", "reply": "It is night."}],
        speaker=FakeSpeaker(fail=True),
    )
    hold_to_talk(robot, SPEECH)
    assert robot.stats.summary()["last_error"]["service"] == "speaker"
    robot.light.close()


def test_holding_ten_seconds_powers_off_even_without_a_microphone():
    for broken in (False, True):
        robot = make_robot()
        clock = robot.test.clock
        microphone = FakeMicrophone(on_chunk=lambda _n, clock=clock: clock.advance(0.1))
        microphone.fail = broken
        robot.conversation.microphone = microphone
        robot.button.press()
        robot.button.wait_for_press(0)
        robot.on_press()
        assert robot.test.power.calls == ["shutdown"]
        assert "power_off" in robot.eyes.states  # the countdown was visible
        assert robot.ai.transcribed == []
        robot.light.close()


class SlowAI(MockAI):
    """Waits in the language model until it is released."""

    def __init__(self, scripts):
        super().__init__(scripts)
        self.waiting = threading.Event()
        self.release = threading.Event()

    def stream(self, messages, tools=None, *, deep=False):
        self.waiting.set()
        self.release.wait(5)
        yield from super().stream(messages)


def _press_when(event, button, then=lambda: None):
    def work():
        assert event.wait(5)
        button.tap()
        then()

    threading.Thread(target=work, daemon=True).start()


def test_tap_while_thinking_stops_without_an_answer():
    ai = SlowAI([{"transcript": "tell me everything", "reply": "Too late."}])
    robot = make_robot(ai=ai)
    _press_when(ai.waiting, robot.button)
    started = time.monotonic()
    hold_to_talk(robot, SPEECH)
    ai.release.set()
    assert time.monotonic() - started < 3
    assert ai.spoken == []
    robot.light.close()


def test_press_while_speaking_cuts_the_sound():
    playing = threading.Event()

    class LongSpeaker(FakeSpeaker):
        def play(self, clip, gain, cancel, on_level=None):
            self.played.append(clip)
            playing.set()
            if cancel.wait(5):
                self.cancelled += 1
            return True

    speaker = LongSpeaker()
    robot = make_robot(
        scripts=[{"transcript": "tell me a lot", "reply": "One long sentence. Another long one."}],
        speaker=speaker,
    )
    _press_when(playing, robot.button)
    started = time.monotonic()
    hold_to_talk(robot, SPEECH)
    assert time.monotonic() - started < 3
    assert speaker.cancelled == 1
    robot.light.close()


def test_first_sentence_is_spoken_while_the_rest_is_still_written():
    first_spoken = threading.Event()

    class Streaming(MockAI):
        in_time = False

        def stream(self, messages, tools=None, *, deep=False):
            yield "[happy] The first sentence is ready. "
            self.in_time = first_spoken.wait(3)
            yield "And this is the second one."

        def speak(self, text, voice="", rate=1.0, feeling=""):
            first_spoken.set()
            return super().speak(text, voice, rate)

    ai = Streaming([{"transcript": "talk to me please"}])
    robot = make_robot(ai=ai)
    hold_to_talk(robot, SPEECH)
    assert ai.in_time
    assert ai.spoken == ["The first sentence is ready.", "And this is the second one."]
    robot.light.close()


def test_logs_have_timing_but_no_words(robot, capsys, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    hold_to_talk(robot, SPEECH)
    out = capsys.readouterr().out
    line = next(line for line in out.splitlines() if line.startswith("YAMPER_TIMING outcome=ok"))
    for name in ("record_ms", "stt_ms", "llm_ms", "tts_ms", "first_sound_ms", "total_ms"):
        assert f"{name}=" in line
    assert "sky" not in out and "light" not in out
    stored = "".join(path.read_text() for path in (tmp_path / "state").glob("*.json"))
    assert "Because of" not in stored
    assert not list((tmp_path / "state").rglob("*.wav"))

    monkeypatch.setattr(config, "DEBUG_LOG_TRANSCRIPTS", True)
    robot.ai.scripts = [{"transcript": "why is grass green", "reply": "It is chlorophyll."}]
    hold_to_talk(robot, SPEECH)
    assert "user said: why is grass green" in capsys.readouterr().out


def test_old_conversation_is_forgotten_after_a_while(robot):
    hold_to_talk(robot, SPEECH)
    robot.test.clock.advance(config.CONVERSATION_TIMEOUT + 1)
    robot.ai.scripts = [{"transcript": "what were we saying", "reply": "No idea."}]
    hold_to_talk(robot, SPEECH)
    assert len(robot.ai.messages[-1]) == 2  # system prompt and the new question


def test_muted_robot_still_answers_with_its_eyes(robot):
    robot.settings.set("muted", True)
    hold_to_talk(robot, SPEECH)
    assert robot.conversation.last_reply == "Because of light."
    assert robot.conversation.voice.speaker.played == []
    assert "muted" in robot.eyes.states
