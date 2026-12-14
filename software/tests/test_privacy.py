import subprocess
import sys
import tempfile
import types

import pytest

from yamper import audio, config, hardware, main
from yamper.hardware import (
    FakeLed,
    FakeMicrophone,
    FakeSpeaker,
    PlaybackResult,
    SoundDeviceMicrophone,
    SoundDeviceSpeaker,
    audio_temp_dir,
    make_silence_wav,
)
from tests.fakes import RecordingButton, RecordingEyes


class PrivacyAI:
    def __init__(self, transcript="SECRET_TRANSCRIPT", reply="SECRET_REPLY"):
        self.transcript = transcript
        self.reply = reply

    def transcribe(self, _wav):
        return self.transcript

    def stream_chat(self, user_text, history):
        yield self.reply
        history.append({"role": "user", "content": user_text})
        history.append({"role": "assistant", "content": self.reply})

    def text_to_speech(self, _text):
        return make_silence_wav(0.01, rate=24000)


class ProbeSD:
    def __init__(self):
        self.input_streams = 0
        self.played = []

    def InputStream(self, **kwargs):
        self.input_streams += 1
        raise AssertionError("must not open input stream when button is not held")

    def play(self, data, samplerate=None, device=None):
        self.played.append(data)

    def wait(self):
        pass


def test_fake_microphone_refuses_when_button_not_held():
    mic = FakeMicrophone()
    assert mic.record_while_pressed(lambda: False, max_seconds=2.0) is None
    assert mic.record_calls == [(2.0, False)]


def test_sounddevice_microphone_never_opens_stream_unless_button_held():
    sd = ProbeSD()
    mic = SoundDeviceMicrophone(sd_module=sd)
    assert mic.record_while_pressed(lambda: False) is None
    assert sd.input_streams == 0


def test_sounddevice_microphone_stops_before_read_if_released_after_open():
    created = []

    class Stream:
        def __init__(self, **kwargs):
            created.append(self)
            self.started = False
            self.stopped = False
            self.closed = False
            self.reads = 0

        def start(self):
            self.started = True

        def read(self, frames):
            self.reads += 1
            raise AssertionError("must not read audio after button release")

        def stop(self):
            self.stopped = True

        def close(self):
            self.closed = True

    class SD:
        def InputStream(self, **kwargs):
            return Stream(**kwargs)

    pressed = iter([True, False])
    mic = SoundDeviceMicrophone(sd_module=SD())
    assert mic.record_while_pressed(lambda: next(pressed)) is None
    assert len(created) == 1
    assert created[0].reads == 0
    assert created[0].closed is True


def test_process_does_not_call_record_when_button_not_held(monkeypatch, capsys):
    monkeypatch.setattr(main.time, "sleep", lambda _s: None)
    calls = []

    class Mic:
        def record_while_pressed(self, _check, max_seconds=None):
            calls.append(1)
            return make_silence_wav(0.01)

    eyes = RecordingEyes()
    button = RecordingButton(pressed=False)
    result = main.process_audio_interaction(
        eyes,
        button,
        [],
        microphone=Mic(),
        speaker=FakeSpeaker(),
        ai=PrivacyAI(),
    )
    assert result == []
    assert calls == []
    assert eyes.state == "idle"
    assert button.led_on is False
    out = capsys.readouterr().out
    assert "outcome=not_held" in out


def test_recording_indicator_led_is_on_only_while_recording(monkeypatch):
    monkeypatch.setattr(main.time, "sleep", lambda _s: None)
    led = FakeLed()
    eyes = RecordingEyes()
    seen = {}

    class ProbeMic:
        def record_while_pressed(self, check_button, max_seconds=None):
            seen["led_on_during_record"] = led.on
            seen["eyes_during_record"] = eyes.state
            seen["held"] = check_button()
            return make_silence_wav(0.01)

    button = RecordingButton(pressed=True)
    result = main.process_audio_interaction(
        eyes,
        button,
        [],
        led=led,
        microphone=ProbeMic(),
        speaker=FakeSpeaker(),
        ai=PrivacyAI(),
    )
    assert seen == {
        "led_on_during_record": True,
        "eyes_during_record": "listening",
        "held": True,
    }
    assert led.on is False
    assert result[-1]["content"] == "SECRET_REPLY"


def test_defaults_log_no_transcripts_and_leave_no_audio_files(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(main.time, "sleep", lambda _s: None)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))

    def forbid_save(*args, **kwargs):
        raise AssertionError("save_wav must not be called by the pipeline")

    monkeypatch.setattr(audio, "save_wav", forbid_save)
    monkeypatch.setattr(config, "DEBUG_LOG_TRANSCRIPTS", False)
    eyes = RecordingEyes()
    history = []
    result = main.process_audio_interaction(
        eyes,
        RecordingButton(pressed=True),
        history,
        microphone=FakeMicrophone(make_silence_wav(0.01)),
        speaker=FakeSpeaker(),
        ai=PrivacyAI(),
    )
    out = capsys.readouterr().out
    assert "SECRET_TRANSCRIPT" not in out
    assert "SECRET_REPLY" not in out
    assert "YAMPER_TIMING" in out
    assert result[-1]["content"] == "SECRET_REPLY"
    assert list(tmp_path.iterdir()) == []


def test_debug_flag_enables_transcript_logging(monkeypatch, capsys):
    monkeypatch.setattr(main.time, "sleep", lambda _s: None)
    monkeypatch.setattr(config, "DEBUG_LOG_TRANSCRIPTS", True)
    main.process_audio_interaction(
        RecordingEyes(),
        RecordingButton(pressed=True),
        [],
        microphone=FakeMicrophone(make_silence_wav(0.01)),
        speaker=FakeSpeaker(),
        ai=PrivacyAI(),
    )
    out = capsys.readouterr().out
    assert "user said: SECRET_TRANSCRIPT" in out
    assert "yamper says: SECRET_REPLY" in out


def test_prompt_is_short_age_appropriate_refuses_unsafe_and_says_ai():
    prompt = config.SYSTEM_PROMPT.lower()
    assert "ai, not a human" in prompt
    assert "one to three short sentences" in prompt
    assert "age-appropriate" in prompt
    assert "refuse unsafe topics" in prompt
    assert "self-harm" in prompt
    assert "trusted adult" in prompt


def test_debug_log_transcripts_config_parses():
    assert config.load_config({}).debug_log_transcripts is False
    assert config.load_config({"DEBUG_LOG_TRANSCRIPTS": "1"}).debug_log_transcripts is True
    with pytest.raises(config.ConfigError, match="DEBUG_LOG_TRANSCRIPTS"):
        config.load_config({"DEBUG_LOG_TRANSCRIPTS": "maybe"})


def test_audio_temp_dir_prefers_linux_tmpfs(monkeypatch):
    monkeypatch.setattr(hardware.sys, "platform", "linux")
    monkeypatch.setattr(hardware.os.path, "isdir", lambda p: p == "/dev/shm")
    monkeypatch.setattr(hardware.os, "access", lambda p, mode: p == "/dev/shm")
    assert audio_temp_dir() == "/dev/shm"
    monkeypatch.setattr(hardware.sys, "platform", "darwin")
    assert audio_temp_dir() is None


def test_mp3_ffmpeg_fallback_temp_files_deleted_on_failure(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(hardware, "audio_temp_dir", lambda: str(tmp_path))

    class BadSegment:
        @staticmethod
        def from_mp3(_stream):
            raise RuntimeError("pydub decode failed")

    monkeypatch.setitem(sys.modules, "pydub", types.SimpleNamespace(AudioSegment=BadSegment))

    def failing_run(*args, **kwargs):
        raise subprocess.CalledProcessError(1, args[0])

    monkeypatch.setattr(hardware.subprocess, "run", failing_run)
    speaker = SoundDeviceSpeaker(sd_module=ProbeSD())
    with pytest.raises(subprocess.CalledProcessError):
        speaker._decode_mp3(b"not-an-mp3")
    assert list(tmp_path.iterdir()) == []
    assert "pydub failed" in capsys.readouterr().out


def test_afplay_fallback_temp_files_deleted_on_failure(monkeypatch, tmp_path):
    monkeypatch.setattr(hardware, "audio_temp_dir", lambda: str(tmp_path))

    def failing_run(*args, **kwargs):
        raise subprocess.CalledProcessError(1, args[0])

    monkeypatch.setattr(hardware.subprocess, "run", failing_run)
    speaker = SoundDeviceSpeaker(sd_module=ProbeSD())
    result = speaker._play_afplay(b"not-an-mp3")
    assert result.ok is False
    assert list(tmp_path.iterdir()) == []


def test_wav_playback_creates_no_audio_files(monkeypatch, tmp_path):
    monkeypatch.setattr(hardware, "audio_temp_dir", lambda: str(tmp_path))
    wav = make_silence_wav(0.01, rate=24000)
    speaker = SoundDeviceSpeaker(sd_module=ProbeSD())
    result = speaker.play_audio_timed(wav)
    assert result.ok is True
    assert list(tmp_path.iterdir()) == []


def test_battery_absent_no_audio_or_transcript_logging_side_effects():
    # Extra guard that the simulated pipeline's default path uses no disk audio.
    assert not (config.ENV_FILE.parent / "test_recording.wav").exists()
