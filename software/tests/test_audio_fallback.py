import io
import sys
import time
import types

import pytest

from yamper import audio, config


class FakeUnknownValueError(Exception):
    pass


class FakeAudioFile:
    def __init__(self, source):
        self.source = source

    def __enter__(self):
        return self.source

    def __exit__(self, *args):
        return False


class FakeRecognizer:
    instances = []

    def __init__(self):
        self.operation_timeout = None
        self.calls = []
        self.behavior = []
        self.record_data = None
        FakeRecognizer.instances.append(self)

    def record(self, source):
        self.record_data = source.read()
        return "audio-data"

    def recognize_google(self, audio_data, key=None):
        self.calls.append(key)
        if self.behavior:
            outcome = self.behavior.pop(0)
            if isinstance(outcome, BaseException):
                raise outcome
            return outcome
        return "recognized"


@pytest.fixture
def fake_sr(monkeypatch):
    FakeRecognizer.instances = []
    module = types.SimpleNamespace(
        Recognizer=FakeRecognizer,
        AudioFile=FakeAudioFile,
        UnknownValueError=FakeUnknownValueError,
    )
    monkeypatch.setitem(sys.modules, "speech_recognition", module)
    return module


@pytest.fixture
def fake_gtts(monkeypatch):
    calls = []
    state = {"failures": 0}

    class FakeGTTs:
        def __init__(self, text, lang="en", timeout=None):
            calls.append(("init", text, lang, timeout))
            if state["failures"] > 0:
                state["failures"] -= 1
                raise RuntimeError("temporary tts failure")
            self.text = text

        def write_to_fp(self, fp):
            calls.append(("write", self.text))
            fp.write(b"MP3DATA")

    monkeypatch.setitem(sys.modules, "gtts", types.SimpleNamespace(gTTS=FakeGTTs))
    return calls, state


@pytest.fixture
def recorded_sleep(monkeypatch):
    sleeps = []
    monkeypatch.setattr(time, "sleep", lambda seconds: sleeps.append(seconds))
    return sleeps


def test_free_stt_success_sets_timeout_and_uses_google_key(monkeypatch, fake_sr, recorded_sleep):
    monkeypatch.setattr(config, "GOOGLE_API_KEY", "valid-google-key")
    monkeypatch.setattr(config, "STT_TIMEOUT", 8.0)
    monkeypatch.setattr(config, "RETRY_ATTEMPTS", 2)

    assert audio._transcribe_free(b"RIFF-wav") == "recognized"
    rec = FakeRecognizer.instances[-1]
    assert rec.operation_timeout == 8.0
    assert rec.record_data == b"RIFF-wav"
    assert rec.calls == ["valid-google-key"]


def test_free_stt_ignores_placeholder_google_key(monkeypatch, fake_sr, recorded_sleep):
    monkeypatch.setattr(config, "GOOGLE_API_KEY", "AIza-your-key-here")
    assert audio._transcribe_free(b"wav") == "recognized"
    assert FakeRecognizer.instances[-1].calls == [None]


def test_free_stt_google_key_rejected_falls_back_to_default_endpoint(
    monkeypatch, fake_sr, recorded_sleep
):
    monkeypatch.setattr(config, "GOOGLE_API_KEY", "valid-google-key")
    monkeypatch.setattr(config, "RETRY_ATTEMPTS", 2)
    monkeypatch.setattr(config, "RETRY_BACKOFF", 0.25)
    monkeypatch.setattr(config, "STT_TIMEOUT", 5.0)

    original_init = FakeRecognizer.__init__

    def init_with_behavior(self):
        original_init(self)
        self.behavior = [RuntimeError("Forbidden"), "fallback text"]

    monkeypatch.setattr(FakeRecognizer, "__init__", init_with_behavior)
    assert audio._transcribe_free(b"wav") == "fallback text"
    rec = FakeRecognizer.instances[-1]
    assert rec.calls == ["valid-google-key", None]
    assert recorded_sleep == []  # auth rejection goes straight to fallback, no retry


def test_free_stt_retries_transient_error_once_with_backoff(
    monkeypatch, fake_sr, recorded_sleep
):
    monkeypatch.setattr(config, "GOOGLE_API_KEY", "")
    monkeypatch.setattr(config, "RETRY_ATTEMPTS", 2)
    monkeypatch.setattr(config, "RETRY_BACKOFF", 0.25)
    monkeypatch.setattr(config, "STT_TIMEOUT", 5.0)

    original_init = FakeRecognizer.__init__

    def init_with_behavior(self):
        original_init(self)
        self.behavior = [RuntimeError("temporary network"), "recovered"]

    monkeypatch.setattr(FakeRecognizer, "__init__", init_with_behavior)
    assert audio._transcribe_free(b"wav") == "recovered"
    rec = FakeRecognizer.instances[-1]
    assert rec.calls == [None, None]
    assert recorded_sleep == [0.25]


def test_free_stt_unknown_speech_does_not_retry(monkeypatch, fake_sr, recorded_sleep):
    monkeypatch.setattr(config, "GOOGLE_API_KEY", "")
    monkeypatch.setattr(config, "RETRY_ATTEMPTS", 2)
    monkeypatch.setattr(config, "RETRY_BACKOFF", 0.25)

    original_init = FakeRecognizer.__init__

    def init_with_behavior(self):
        original_init(self)
        self.behavior = [FakeUnknownValueError("no speech")]

    monkeypatch.setattr(FakeRecognizer, "__init__", init_with_behavior)
    assert audio._transcribe_free(b"wav") is None
    assert FakeRecognizer.instances[-1].calls == [None]
    assert recorded_sleep == []


def test_transcribe_free_falls_back_to_openai_when_key_available(monkeypatch):
    monkeypatch.setattr(config, "STT_PROVIDER", "free")
    monkeypatch.setattr(config, "OPENAI_API_KEY", "valid-openai-key")
    monkeypatch.setattr(audio, "has_openai", True)
    called = {"openai": 0}
    monkeypatch.setattr(audio, "_transcribe_free", lambda _wav: None)

    def fake_openai(_wav):
        called["openai"] += 1
        return "from openai"

    monkeypatch.setattr(audio, "_transcribe_openai", fake_openai)
    assert audio.transcribe(b"wav") == "from openai"
    assert called["openai"] == 1


def test_transcribe_free_without_openai_key_returns_none(monkeypatch):
    monkeypatch.setattr(config, "STT_PROVIDER", "free")
    monkeypatch.setattr(config, "OPENAI_API_KEY", "sk-your-key-here")
    monkeypatch.setattr(audio, "has_openai", True)
    monkeypatch.setattr(audio, "_transcribe_free", lambda _wav: None)
    monkeypatch.setattr(audio, "_transcribe_openai", lambda _wav: "should not run")
    assert audio.transcribe(b"wav") is None


def test_transcribe_openai_falls_back_to_free(monkeypatch):
    monkeypatch.setattr(config, "STT_PROVIDER", "openai")
    monkeypatch.setattr(audio, "_transcribe_openai", lambda _wav: None)
    monkeypatch.setattr(audio, "_transcribe_free", lambda _wav: "from free")
    assert audio.transcribe(b"wav") == "from free"


def test_free_tts_success_retries_once_with_backoff_and_timeout(
    monkeypatch, fake_gtts, recorded_sleep
):
    calls, state = fake_gtts
    state["failures"] = 1
    monkeypatch.setattr(config, "TTS_PROVIDER", "free")
    monkeypatch.setattr(config, "TTS_TIMEOUT", 6.0)
    monkeypatch.setattr(config, "RETRY_ATTEMPTS", 2)
    monkeypatch.setattr(config, "RETRY_BACKOFF", 0.25)

    assert audio.text_to_speech("hello") == b"MP3DATA"
    assert [c for c in calls if c[0] == "init"] == [
        ("init", "hello", "en", 6.0),
        ("init", "hello", "en", 6.0),
    ]
    assert recorded_sleep == [0.25]


def test_free_tts_failure_falls_back_to_openai_when_key_available(monkeypatch):
    monkeypatch.setattr(config, "TTS_PROVIDER", "free")
    monkeypatch.setattr(config, "OPENAI_API_KEY", "valid-openai-key")
    monkeypatch.setattr(audio, "has_openai", True)
    monkeypatch.setattr(audio, "_text_to_speech_free", lambda _text: None)
    monkeypatch.setattr(audio, "_text_to_speech_openai", lambda _text: b"OPENAI-MP3")
    assert audio.text_to_speech("hello") == b"OPENAI-MP3"


def test_free_tts_failure_without_key_returns_none(monkeypatch):
    monkeypatch.setattr(config, "TTS_PROVIDER", "free")
    monkeypatch.setattr(config, "OPENAI_API_KEY", "sk-your-key-here")
    monkeypatch.setattr(audio, "has_openai", True)
    monkeypatch.setattr(audio, "_text_to_speech_free", lambda _text: None)
    monkeypatch.setattr(audio, "_text_to_speech_openai", lambda _text: b"should not run")
    assert audio.text_to_speech("hello") is None


def test_openai_tts_failure_falls_back_to_free(monkeypatch):
    monkeypatch.setattr(config, "TTS_PROVIDER", "openai")
    monkeypatch.setattr(audio, "_text_to_speech_openai", lambda _text: None)
    monkeypatch.setattr(audio, "_text_to_speech_free", lambda _text: b"FREE-MP3")
    assert audio.text_to_speech("hello") == b"FREE-MP3"


def test_openai_tts_retries_once_with_backoff_and_timeout(monkeypatch, recorded_sleep):
    monkeypatch.setattr(time, "sleep", lambda s: recorded_sleep.append(s))
    monkeypatch.setattr(config, "TTS_TIMEOUT", 9.0)
    monkeypatch.setattr(config, "RETRY_ATTEMPTS", 2)
    monkeypatch.setattr(config, "RETRY_BACKOFF", 0.25)

    calls = []

    class Speech:
        def create(self, **kwargs):
            calls.append(kwargs)
            if len(calls) == 1:
                raise TimeoutError("slow")
            return types.SimpleNamespace(content=b"OPENAI-MP3")

    fake_client = types.SimpleNamespace(audio=types.SimpleNamespace(speech=Speech()))
    monkeypatch.setattr(audio, "_get_audio_client", lambda timeout=None: fake_client)

    assert audio._text_to_speech_openai("hi") == b"OPENAI-MP3"
    assert len(calls) == 2
    assert calls[0]["timeout"] == 9.0
    assert calls[0]["response_format"] == "wav"
    assert recorded_sleep == [0.25]


def test_get_client_uses_hackclub_proxy_and_timeout(monkeypatch):
    created = []

    class FakeOpenAI:
        def __init__(self, **kwargs):
            created.append(kwargs)

    monkeypatch.setattr(audio, "has_openai", True)
    monkeypatch.setattr(audio, "OpenAI", FakeOpenAI)
    monkeypatch.setattr(config, "LLM_PROVIDER", "hackclub")
    monkeypatch.setattr(config, "HACKCLUB_API_KEY", "valid-hc-key")
    monkeypatch.setattr(config, "LLM_TIMEOUT", 11.0)

    assert audio._get_client() is not None
    assert created[-1]["api_key"] == "valid-hc-key"
    assert created[-1]["base_url"] == "https://ai.hackclub.com/proxy/v1"
    assert created[-1]["timeout"] == 11.0


def test_get_client_skips_placeholder_keys(monkeypatch):
    created = []

    class FakeOpenAI:
        def __init__(self, **kwargs):
            created.append(kwargs)

    monkeypatch.setattr(audio, "has_openai", True)
    monkeypatch.setattr(audio, "OpenAI", FakeOpenAI)
    monkeypatch.setattr(config, "LLM_PROVIDER", "openrouter")
    monkeypatch.setattr(config, "OPENROUTER_API_KEY", "sk-or-your-key-here")
    monkeypatch.setattr(config, "HACKCLUB_API_KEY", "sk-hc-your-key-here")
    monkeypatch.setattr(config, "OPENAI_API_KEY", "sk-your-key-here")
    assert audio._get_client() is None
    assert created == []


def test_mock_providers_generate_audio_without_network(monkeypatch):
    monkeypatch.setattr(config, "STT_PROVIDER", "mock")
    monkeypatch.setattr(config, "TTS_PROVIDER", "mock")
    assert audio.transcribe(b"wav") == "Hello Yamper"
    wav = audio.text_to_speech("hello")
    assert wav.startswith(b"RIFF")
