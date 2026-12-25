import subprocess

import pytest
from yamper import audio, config, main, wifi, wifi_setup
from yamper.hardware import PlaybackResult

from tests.fakes import FailingClient, RecordingButton, RecordingEyes

WAV = b"RIFF-fake-wav"


@pytest.fixture
def recorded_sleeps(monkeypatch):
    sleeps = []
    monkeypatch.setattr(main.time, "sleep", lambda seconds: sleeps.append(seconds))
    return sleeps


def _run_interaction(
    monkeypatch,
    recordings,
    *,
    record_result=WAV,
    transcript="hello",
    chat_result=("hi back", None),
    tts_result=b"mp3",
    play_result=True,
):
    calls = {"record": 0, "transcribe": 0, "chat": 0, "tts": 0, "play": 0}

    def record(_check):
        calls["record"] += 1
        return record_result

    def transcribe(_wav):
        calls["transcribe"] += 1
        return transcript

    def chat(text, history):
        calls["chat"] += 1
        if chat_result[0] is None:
            return None, history
        reply = chat_result[0]
        history = history + [
            {"role": "user", "content": text},
            {"role": "assistant", "content": reply},
        ]
        return reply, history

    def tts(_text):
        calls["tts"] += 1
        return tts_result

    def play_timed(_data):
        calls["play"] += 1
        return PlaybackResult(ok=play_result, decode_ms=1.0, play_ms=2.0)

    monkeypatch.setattr(main.audio, "record_while_pressed", record)
    monkeypatch.setattr(main.audio, "transcribe", transcribe)
    monkeypatch.setattr(main.audio, "chat", chat)
    monkeypatch.setattr(main.audio, "text_to_speech", tts)
    monkeypatch.setattr(main.audio, "play_audio_timed", play_timed)
    return calls


@pytest.mark.parametrize(
    ("failure", "expected_message"),
    [
        ("mic", "audio capture failed :("),
        ("stt", "couldn't understand that"),
        ("llm", "llm failed"),
        ("tts", "tts failed"),
        ("playback", "playback failed"),
    ],
)
def test_every_failure_ends_in_same_reset_state(
    monkeypatch, recorded_sleeps, capsys, failure, expected_message
):
    eyes = RecordingEyes()
    button = RecordingButton(pressed=True)
    history = [{"role": "user", "content": "old"}]

    kwargs = {}
    if failure == "mic":
        kwargs["record_result"] = None
        button = RecordingButton(pressed_sequence=[True, True])
    elif failure == "stt":
        kwargs["transcript"] = None
    elif failure == "llm":
        kwargs["chat_result"] = (None, None)
    elif failure == "tts":
        kwargs["tts_result"] = None
    elif failure == "playback":
        kwargs["play_result"] = False

    _run_interaction(monkeypatch, {}, **kwargs)
    result = main.process_audio_interaction(eyes, button, history)

    assert isinstance(result, list)
    if failure in {"mic", "stt", "llm"}:
        assert result == history
    assert eyes.state == "idle"
    assert eyes.states[-2:] == ["error", "idle"]
    assert button.led_on is False
    assert button.led_history[0] is False
    assert 2.0 in recorded_sleeps
    assert expected_message in capsys.readouterr().out


def test_success_resets_to_idle_and_led_off(monkeypatch, recorded_sleeps):
    eyes = RecordingEyes()
    button = RecordingButton(pressed=True)
    history = []
    _run_interaction(monkeypatch, {})
    result = main.process_audio_interaction(eyes, button, history)
    assert result[-1]["content"] == "hi back"
    assert eyes.states == ["listening", "thinking", "speaking", "idle"]
    assert button.led_on is False


def test_long_press_returns_shutdown_without_error_path(monkeypatch, recorded_sleeps):
    eyes = RecordingEyes()
    button = RecordingButton()
    history = []
    calls = _run_interaction(monkeypatch, {})

    def record(check_button):
        # Simulate the button still held long enough to request shutdown.
        assert check_button() is False
        return WAV

    monkeypatch.setattr(main.audio, "record_while_pressed", record)
    times = iter([100.0, 100.0, 100.0 + config.SHUTDOWN_HOLD_SECONDS + 1.0])
    monkeypatch.setattr(main.time, "time", lambda: next(times))
    button.is_pressed = lambda: True

    result = main.process_audio_interaction(eyes, button, history)

    assert result == "SHUTDOWN"
    assert eyes.states == ["listening"]
    assert calls["transcribe"] == 0
    assert button.led_on is False


def test_long_press_shuts_down_even_when_microphone_is_broken(monkeypatch, recorded_sleeps):
    eyes = RecordingEyes()
    button = RecordingButton(pressed=True)
    calls = _run_interaction(monkeypatch, {}, record_result=None)
    clock = [100.0]

    def now():
        clock[0] += 1.0
        return clock[0]

    monkeypatch.setattr(main.time, "time", now)
    assert main.process_audio_interaction(eyes, button, []) == "SHUTDOWN"
    assert calls["transcribe"] == 0
    assert button.led_on is False


class _LoopButton:
    def __init__(self, presses):
        self.input = self
        self.led = RecordingButton()
        self.presses = presses

    def wait_for_press(self, timeout=None):
        return self.presses.pop(0)

    def cleanup(self):
        pass


def _run_robot(monkeypatch, *, results, online=True):
    """Drive the real main loop with one press per scripted interaction result."""
    eyes = RecordingEyes()
    eyes.start = lambda: None
    monitor = type(
        "Monitor", (), {"online": online, "start": lambda s: None, "stop": lambda s: None}
    )
    monkeypatch.setattr(main, "Eyes", lambda: eyes)
    monkeypatch.setattr(main, "Button", lambda: _LoopButton([True] * len(results)))
    monkeypatch.setattr(main, "_install_signal_handlers", lambda _stop: None)
    monkeypatch.setattr(main, "check_force_setup", lambda _button: False)
    monkeypatch.setattr(main, "handle_wifi_setup", lambda *_a: None)
    monkeypatch.setattr(main, "check_api_keys", lambda _eyes: None)
    monkeypatch.setattr(main, "handle_battery_check", lambda *_a, **_k: None)
    monkeypatch.setattr(wifi, "ConnectivityMonitor", monitor)
    monkeypatch.setattr(main, "process_audio_interaction", lambda *_a, **_k: results.pop(0))
    main.run_robot()
    return eyes


def test_failed_shutdown_keeps_robot_running(monkeypatch, recorded_sleeps, capsys):
    outcomes = [False, True]
    monkeypatch.setattr(main.power, "shutdown_now", lambda: outcomes.pop(0))
    eyes = _run_robot(monkeypatch, results=["SHUTDOWN", "SHUTDOWN"])
    assert outcomes == []
    assert "error" in eyes.states
    assert "shutdown not permitted" in capsys.readouterr().out


def test_losing_wifi_while_running_shows_wifi_error_eyes(monkeypatch, recorded_sleeps):
    monkeypatch.setattr(main.power, "shutdown_now", lambda: True)
    assert "wifi_error" in _run_robot(monkeypatch, results=["SHUTDOWN"], online=False).states
    assert "wifi_error" not in _run_robot(monkeypatch, results=["SHUTDOWN"]).states


def test_short_press_processes_normally_through_check_button(monkeypatch, recorded_sleeps):
    eyes = RecordingEyes()
    button = RecordingButton(pressed_sequence=[True, True, False])
    history = []
    calls = _run_interaction(monkeypatch, {})

    def record(check_button):
        assert check_button() is False
        return WAV

    monkeypatch.setattr(main.audio, "record_while_pressed", record)
    result = main.process_audio_interaction(eyes, button, history)
    assert result[-1]["content"] == "hi back"
    assert calls["transcribe"] == 1
    assert eyes.state == "idle"
    assert button.led_on is False


def test_chat_retries_once_with_backoff_and_explicit_timeout(monkeypatch):
    sleeps = []
    monkeypatch.setattr(main.time, "sleep", lambda seconds: sleeps.append(seconds))
    monkeypatch.setattr(config, "RETRY_ATTEMPTS", 2)
    monkeypatch.setattr(config, "RETRY_BACKOFF", 0.25)
    monkeypatch.setattr(config, "LLM_TIMEOUT", 12.0)
    monkeypatch.setattr(config, "LLM_PROVIDER", "openai")
    monkeypatch.setattr(config, "MAX_HISTORY", 10)

    create = FailingClient(
        failures=1,
        result=type(
            "Res",
            (),
            {
                "choices": [
                    type("Choice", (), {"message": type("Msg", (), {"content": " hello "})()})()
                ]
            },
        )(),
    )
    fake_client = type(
        "Client",
        (),
        {
            "chat": type(
                "Chat", (), {"completions": type("Completions", (), {"create": create._call})()}
            )()
        },
    )()
    monkeypatch.setattr(audio, "_get_client", lambda: fake_client)

    reply, history = audio.chat("hi", [])

    assert reply == "hello"
    assert len(create.calls) == 2
    assert sleeps == [0.25]
    assert create.kwargs[0]["timeout"] == 12.0
    assert history[-2:] == [
        {"role": "user", "content": "hi"},
        {"role": "assistant", "content": "hello"},
    ]


def test_transcribe_openai_retries_once_with_backoff_and_timeout(monkeypatch):
    sleeps = []
    monkeypatch.setattr(main.time, "sleep", lambda seconds: sleeps.append(seconds))
    monkeypatch.setattr(config, "RETRY_ATTEMPTS", 2)
    monkeypatch.setattr(config, "RETRY_BACKOFF", 0.25)
    monkeypatch.setattr(config, "STT_TIMEOUT", 7.0)
    monkeypatch.setattr(config, "OPENAI_API_KEY", "real-test-key")

    create = FailingClient(
        failures=1,
        result=type("Transcription", (), {"text": " hello world "})(),
    )
    fake_client = type(
        "Client",
        (),
        {
            "audio": type(
                "Audio", (), {"transcriptions": type("T", (), {"create": create._call})()}
            )()
        },
    )()
    monkeypatch.setattr(audio, "_get_audio_client", lambda timeout=None: fake_client)

    assert audio._transcribe_openai(WAV) == "hello world"
    assert len(create.calls) == 2
    assert sleeps == [0.25]
    assert create.kwargs[0]["timeout"] == 7.0


def test_internet_ok_has_timeout_retry_backoff_and_bounded_failure(monkeypatch):
    sleeps = []
    calls = []
    monkeypatch.setattr(wifi, "is_mock", lambda: False)
    monkeypatch.setattr(wifi.time, "sleep", lambda seconds: sleeps.append(seconds))
    monkeypatch.setattr(config, "RETRY_ATTEMPTS", 2)
    monkeypatch.setattr(config, "RETRY_BACKOFF", 0.25)
    monkeypatch.setattr(config, "WIFI_CHECK_TIMEOUT", 3.0)

    def fake_run(*args, **kwargs):
        calls.append((args, kwargs))
        raise subprocess.TimeoutExpired(cmd=args[0], timeout=kwargs.get("timeout"))

    monkeypatch.setattr(wifi.subprocess, "run", fake_run)

    assert wifi.internet_ok() is False
    assert len(calls) == 2
    assert sleeps == [0.25]
    assert all("timeout" in kwargs for _args, kwargs in calls)


def test_internet_ok_succeeds_first_try(monkeypatch):
    sleeps = []
    monkeypatch.setattr(wifi, "is_mock", lambda: False)
    monkeypatch.setattr(wifi.time, "sleep", lambda seconds: sleeps.append(seconds))
    monkeypatch.setattr(
        wifi.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a[0], 0)
    )
    assert wifi.internet_ok() is True
    assert sleeps == []


def test_no_wifi_shows_distinct_wifi_error_eyes_state(monkeypatch, recorded_sleeps):
    eyes = RecordingEyes()
    answers = iter([False, True])
    monkeypatch.setattr(wifi, "internet_ok", lambda: next(answers))
    monkeypatch.setattr(wifi_setup, "run_setup_mode", lambda _eyes, _running: True)

    main.handle_wifi_setup(eyes, False, lambda: True)

    assert eyes.states[0] == "wifi_error"
    assert "error" not in eyes.states
