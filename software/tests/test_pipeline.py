import pytest

from yamper import audio, config, main, wifi, wifi_portal, wifi_setup
from yamper.hardware import (
    FakeButton,
    FakeDisplay,
    FakeLed,
    FakeMicrophone,
    FakeSpeaker,
    make_terminal_displays,
)
from tests.fakes import RecordingEyes


class SequenceButton(FakeButton):
    def __init__(self, sequence):
        super().__init__()
        self.sequence = list(sequence)

    def is_pressed(self):
        if self.sequence:
            return self.sequence.pop(0)
        return False


class OneShotSimButton:
    def __init__(self):
        self.closed = False
        self.pressed = False
        self.calls = 0
        self.cleanup_called = False

    def wait_for_press(self, timeout=None):
        self.calls += 1
        if self.calls == 1:
            self.pressed = True
            return True
        self.pressed = False
        self.closed = True
        return False

    def is_pressed(self):
        return self.pressed

    def cleanup(self):
        self.cleanup_called = True


def test_check_api_keys_fails_fast_with_clear_message(monkeypatch, capsys):
    sleeps = []
    monkeypatch.setattr(main.time, "sleep", lambda seconds: sleeps.append(seconds))
    real_load_config = config.load_config
    monkeypatch.setattr(
        config,
        "load_config",
        lambda: real_load_config(
            {
                "LLM_PROVIDER": "openai",
                "AUDIO_PROVIDER": "free",
                "OPENAI_API_KEY": "sk-your-key-here",
            }
        ),
    )
    eyes = RecordingEyes()
    with pytest.raises(SystemExit) as exc:
        main.check_api_keys(eyes)
    assert exc.value.code == 78
    out = capsys.readouterr().out
    assert "OPENAI_API_KEY" in out
    assert "placeholder" in out
    assert eyes.state == "error"
    assert eyes.stopped is True
    assert 5 in sleeps


def test_check_api_keys_passes_with_valid_openrouter_key(monkeypatch):
    real_load_config = config.load_config
    monkeypatch.setattr(
        config,
        "load_config",
        lambda: real_load_config(
            {
                "LLM_PROVIDER": "openrouter",
                "AUDIO_PROVIDER": "free",
                "OPENROUTER_API_KEY": "valid-key",
            }
        ),
    )
    eyes = RecordingEyes()
    main.check_api_keys(eyes)  # does not raise / exit


def test_check_force_setup_long_vs_short_press(monkeypatch):
    sleeps = []
    monkeypatch.setattr(main.time, "sleep", lambda seconds: sleeps.append(seconds))
    times = iter([0.0, 1.0])
    monkeypatch.setattr(main.time, "time", lambda: next(times))
    short = SequenceButton([True, True, False])
    assert main.check_force_setup(short) is False

    times = iter([0.0, config.WIFI_SETUP_FORCE_HOLD_SECONDS + 1.0])
    monkeypatch.setattr(main.time, "time", lambda: next(times))
    long = SequenceButton([True, True])
    assert main.check_force_setup(long) is True


def test_audio_wrappers_delegate_to_injected_fake_hardware(monkeypatch):
    mic = FakeMicrophone()
    speaker = FakeSpeaker()
    monkeypatch.setattr(audio, "_microphone", mic)
    monkeypatch.setattr(audio, "_speaker", speaker)

    wav = audio.record_while_pressed(lambda: True, max_seconds=1.0)
    assert wav == mic.wav_bytes
    assert audio.record_seconds(2.0) == mic.wav_bytes
    assert audio.play_wav_bytes(wav) is True
    assert audio.play_mp3_bytes(b"mp3") is True
    assert audio.play_audio(wav) is True
    assert audio.play_tone(440, 0.5, 0.2) is True
    assert len(speaker.wav_calls) == 1
    assert len(speaker.mp3_calls) == 1
    assert len(speaker.audio_calls) == 1
    assert len(speaker.tone_calls) == 1


def test_wifi_mock_paths_do_not_touch_network(monkeypatch):
    sleeps = []
    monkeypatch.setattr(wifi, "is_mock", lambda: True)
    monkeypatch.setattr(wifi.time, "sleep", lambda seconds: sleeps.append(seconds))
    monkeypatch.setattr(wifi, "_mock_connected", False)

    assert wifi.get_ip_address() == "127.0.0.1"
    assert wifi.get_setup_ip() == "127.0.0.1"
    assert "Fake_WiFi_1" in wifi.scan_networks()
    assert wifi.start_hotspot() is True
    assert wifi.stop_hotspot() is True
    assert wifi.internet_ok() is False  # not connected yet
    assert wifi.connect_to_wifi("Fake_WiFi_1", "password123") is True
    assert wifi.internet_ok() is True
    assert wifi.connect_to_wifi("Fake_WiFi_2", "anything") is False
    wifi.set_setup_status("testing")
    assert wifi.get_setup_status() == "testing"


def test_wifi_setup_flow_retries_and_sets_wifi_error_state(monkeypatch):
    eyes = RecordingEyes()
    sleeps = []
    monkeypatch.setattr("time.sleep", lambda seconds: sleeps.append(seconds))
    monkeypatch.setattr(wifi, "set_setup_status", lambda status: None)
    monkeypatch.setattr(wifi, "scan_networks", lambda: ["HomeNet"])
    monkeypatch.setattr(wifi, "start_hotspot", lambda: True)
    monkeypatch.setattr(wifi, "stop_hotspot", lambda: True)
    monkeypatch.setattr(wifi, "connect_to_wifi", lambda ssid, pw: ssid == "HomeNet" and pw == "password123")

    portal_answers = iter([("", ""), ("HomeNet", "password123")])
    monkeypatch.setattr(
        wifi_portal, "run_portal", lambda *a, **k: next(portal_answers)
    )

    monkeypatch.setattr(config, "WIFI_CONNECT_TIMEOUT", 0)
    assert wifi_setup.run_setup_mode(eyes) is True
    assert "wifi_setup" in eyes.states
    assert "wifi_error" in eyes.states


def test_simulate_in_process_runs_pipeline_without_hardware(monkeypatch, capsys):
    sleeps = []
    monkeypatch.setattr(main.time, "sleep", lambda seconds: sleeps.append(seconds))
    monkeypatch.setattr(main, "_install_signal_handlers", lambda stop: None)
    monkeypatch.setattr(main, "make_terminal_displays", lambda: make_terminal_displays(_Sink()))
    monkeypatch.setattr(main, "KeyboardButton", OneShotSimButton)
    monkeypatch.setattr(main, "create_microphone", lambda mode: FakeMicrophone())
    monkeypatch.setattr(main, "create_speaker", lambda mode: FakeSpeaker())
    monkeypatch.setattr(main, "TerminalLed", lambda: FakeLed())

    main.main(["--simulate"])

    out = capsys.readouterr().out
    assert "simulate ready." in out
    assert "Simulated reply to: Hello Yamper" not in out  # no transcript logging by default
    assert "done, back to idle" in out
    assert "bye!" in out


def test_simulate_long_press_does_not_call_system_shutdown(monkeypatch, capsys):
    monkeypatch.setattr(main.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(main, "_install_signal_handlers", lambda stop: None)
    monkeypatch.setattr(main, "make_terminal_displays", lambda: make_terminal_displays(_Sink()))
    monkeypatch.setattr(main, "KeyboardButton", OneShotSimButton)
    monkeypatch.setattr(main, "create_microphone", lambda mode: FakeMicrophone())
    monkeypatch.setattr(main, "create_speaker", lambda mode: FakeSpeaker())
    monkeypatch.setattr(main, "TerminalLed", lambda: FakeLed())
    monkeypatch.setattr(main, "process_audio_interaction", lambda *a, **k: "SHUTDOWN")

    def forbid_run(*args, **kwargs):
        raise AssertionError("simulate must never invoke sudo shutdown")

    monkeypatch.setattr(main.power, "shutdown_now", forbid_run)
    main.main(["--simulate"])
    out = capsys.readouterr().out
    assert "simulated shutdown requested" in out


def test_cli_rejects_fake_audio_without_simulate(monkeypatch):
    with pytest.raises(SystemExit) as exc:
        main.main(["--fake-audio"])
    assert exc.value.code == 2


def test_simulate_real_ai_uses_configured_providers(monkeypatch):
    seen = {}
    monkeypatch.setattr(main.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(main, "_install_signal_handlers", lambda stop: None)
    monkeypatch.setattr(main, "make_terminal_displays", lambda: make_terminal_displays(_Sink()))
    monkeypatch.setattr(main, "KeyboardButton", OneShotSimButton)
    monkeypatch.setattr(main, "TerminalLed", lambda: FakeLed())
    monkeypatch.setattr(main, "check_api_keys", lambda eyes: seen.setdefault("checked", True))
    monkeypatch.setattr(
        main, "process_audio_interaction", lambda *a, **k: seen.update(k) or "SHUTDOWN"
    )
    main.main(["--simulate", "--fake-audio", "--real-ai"])
    assert seen["checked"] is True
    assert seen["ai"] is None

    with pytest.raises(SystemExit) as exc:
        main.main(["--real-ai"])
    assert exc.value.code == 2


def test_simulate_no_wifi_hang_uses_distinct_eyes_states():
    # The wifi_error frame exists and is distinct from generic error eye state.
    from yamper import eyes

    assert "wifi_error" in eyes.frames_map
    assert eyes.frame_wifi_error(0).tobytes() != eyes.frame_error(0).tobytes()


class _Sink:
    def write(self, text):
        return len(text)

    def flush(self):
        pass
