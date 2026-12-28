import io
import threading
import wave

import numpy as np
import pytest
from yamper import config, dsp, errors, providers, sounds
from yamper.dsp import (
    Clip,
    VoiceDetector,
    decode,
    encode_wav,
    level,
    normalise,
    trim_silence,
    volume_gain,
)
from yamper.hardware import FakeSpeaker
from yamper.settings import Settings
from yamper.state import JsonFile
from yamper.voice import Voice


def _wav(seconds=0.1, rate=16000, freq=440.0, amplitude=4000):
    t = np.arange(int(rate * seconds)) / rate
    samples = (np.sin(2 * np.pi * freq * t) * amplitude).astype(np.int16)
    return encode_wav(samples, rate), samples


def test_encode_and_decode_wav_and_raw_and_errors():
    wav, samples = _wav()
    clip = decode(wav)
    assert clip.rate == 16000
    assert clip.samples.tolist() == samples.tolist()
    raw = samples.astype("<i2").tobytes()
    assert decode(raw, raw_rate=16000).rate == 16000
    with pytest.raises(ValueError):
        decode(b"")
    with pytest.raises((ValueError, wave.Error)):
        decode(b"RIFFxxxx")


def test_decode_wav_stereo_and_widths():
    stereo = np.array([100, 300, 200, 400], dtype="<i2")
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(2)
        handle.setsampwidth(2)
        handle.setframerate(8000)
        handle.writeframes(stereo.tobytes())
    clip = decode(buffer.getvalue())
    assert clip.rate == 8000
    assert clip.samples.tolist() == [200, 300]
    buffer32 = io.BytesIO()
    with wave.open(buffer32, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(4)
        handle.setframerate(8000)
        handle.writeframes(np.array([1 << 20, -(1 << 20)], dtype="<i4").tobytes())
    assert decode(buffer32.getvalue()).samples.tolist()[0] > 0
    buffer8 = io.BytesIO()
    with wave.open(buffer8, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(1)
        handle.setframerate(8000)
        handle.writeframes(b"\x00\x00")
    with pytest.raises(ValueError):
        decode(buffer8.getvalue())


def test_normalise_volume_and_level():
    quiet = Clip(np.array([0, 0, 0], dtype=np.int16), 16000)
    assert normalise(quiet) is quiet
    loud = Clip(np.full(1000, 30000, dtype=np.int16), 16000)
    cleaned = normalise(loud)
    assert abs(cleaned.samples.astype(int)).max() <= int(dsp.PEAK_LIMIT)
    assert volume_gain(0) == 0
    assert volume_gain(100) == 1
    assert volume_gain(50) < volume_gain(75) < volume_gain(100)
    assert volume_gain(150) == 1
    assert level(np.array([], dtype=np.int16)) == 0
    dc = np.full(100, 5000, dtype=np.int16)
    assert level(dc) == 0  # constant input from the INMP441 is ignored
    assert level(np.array([0, 1000, -1000, 0], dtype=np.int16)) > 0


def test_trim_silence_and_detector_states():
    rate = 16000
    silence = np.zeros(rate, dtype=np.int16)
    tone = (np.sin(np.arange(rate) / rate * 2 * np.pi * 440) * 4000).astype(np.int16)
    trimmed = trim_silence(np.concatenate([silence, tone, silence]), rate, 400)
    assert len(trimmed) < 3 * rate
    assert len(trimmed) >= rate
    assert trim_silence(np.zeros(100, dtype=np.int16), rate, 400).tolist() == [0] * 100

    detector = VoiceDetector(
        threshold=400, silence_seconds=0.5, wait_seconds=0.5, chunk_seconds=0.1
    )
    quiet = np.zeros(int(rate * 0.1), dtype=np.int16)
    loud = np.tile(np.array([3000, -3000], dtype=np.int16), int(rate * 0.05))
    assert detector.feed(quiet) == "waiting"
    for _ in range(4):
        assert detector.feed(quiet) != "done"
    assert detector.feed(quiet) == "silent"
    assert not detector.heard_speech
    assert detector.feed(loud) == "silent"

    detector = VoiceDetector(threshold=400, silence_seconds=0.3, wait_seconds=1.0)
    assert detector.feed(loud) == "waiting"
    assert detector.feed(loud) == "speech"
    assert detector.heard_speech
    for _ in range(2):
        assert detector.feed(quiet) == "speech"
    assert detector.feed(quiet) == "done"
    assert detector.feed(quiet) == "done"


def test_sounds_render_every_effect_deterministically():
    for name in sounds.VOCABULARY:
        clip = sounds.render(name)
        assert isinstance(clip, Clip)
        assert clip.seconds > 0
        assert clip.samples.dtype == np.int16
        assert int(np.abs(clip.samples.astype(int)).max()) <= dsp.FULL_SCALE
        assert sounds.render(name) is clip
    with pytest.raises(KeyError):
        sounds.render("missing")


def test_sounds_start_softly_end_in_silence_and_do_not_keep_the_microphone_waiting():
    for name in sounds.VOCABULARY:
        samples = np.abs(sounds.render(name).samples.astype(int))
        assert samples[0] < 300 and samples[-1] < 300, name  # no click
        assert samples.max() > 3000, name
    assert sounds.render("listen").seconds <= 0.15
    assert sounds.render("volume").seconds <= 0.1  # for every step of the dial


class ScriptedVoiceAI:
    def __init__(self, clip=None):
        self.clip = clip or Clip(np.full(2400, 1000, dtype=np.int16), 24000)
        self.calls = []
        self.error = None

    def speak(self, text, voice="", rate=1.0, feeling=""):
        self.calls.append((text, voice, rate))
        if self.error:
            raise self.error
        return self.clip


def _voice(tmp_path, **changes):
    settings = Settings(
        store=JsonFile(tmp_path / "settings.json"),
        cfg=config.load_config({"LLM_PROVIDER": "mock", "AUDIO_PROVIDER": "free"}),
    )
    ai = ScriptedVoiceAI()
    speaker = FakeSpeaker()
    voice = Voice(ai, speaker, settings, cache_dir=tmp_path / "speech")
    return voice, ai, speaker, settings


def test_voice_caches_common_sentences_on_disk_and_in_memory(tmp_path):
    voice, ai, speaker, settings = _voice(tmp_path)
    clip = voice.synthesize("Hello!", common=True)
    assert len(ai.calls) == 1
    assert len(list((tmp_path / "speech").glob("*.wav"))) == 1
    assert voice.is_cached("Hello!")
    voice.synthesize("Hello!", common=True)
    assert len(ai.calls) == 1
    voice.drop_memory()
    voice.synthesize("Hello!", common=True)
    assert len(ai.calls) == 1
    voice.synthesize("Only in memory", common=False)
    assert not list((tmp_path / "speech").glob("*.wav"))[1:]
    voice.synthesize("Only in memory", common=False)
    assert len(ai.calls) == 2  # non-common speech is never stored
    voice.clear_cache()
    assert not list((tmp_path / "speech").glob("*.wav"))
    assert not voice.is_cached("Hello!")
    voice.synthesize("Hello!", common=True)
    assert len(ai.calls) == 3
    assert clip.samples.dtype == np.int16


def test_another_feeling_or_voice_is_another_recording(tmp_path):
    voice, ai, _, settings = _voice(tmp_path)
    voice.synthesize("Hello!", feeling="happy")
    voice.synthesize("Hello!", feeling="sad")
    voice.synthesize("Hello!", feeling="sad")
    assert len(ai.calls) == 2
    before = voice._key("Hello!")
    settings.set("tts_voice", "george")
    assert voice._key("Hello!") != before


def test_voice_corrupt_cache_file_is_rebuilt(tmp_path):
    voice, ai, _, _ = _voice(tmp_path)
    voice.synthesize("Hello!", common=True)
    for path in (tmp_path / "speech").glob("*.wav"):
        path.write_bytes(b"bad")
    voice.drop_memory()
    voice.synthesize("Hello!", common=True)
    assert len(ai.calls) == 2


def test_voice_say_play_mute_volume_and_effects(tmp_path):
    voice, ai, speaker, settings = _voice(tmp_path)
    assert voice.say("Hi", common=True) is True
    assert len(speaker.played) == 1
    assert speaker.gains[-1] == pytest.approx(0.49)
    settings.set("volume", 50)
    voice.say("Hi", common=True)
    assert speaker.gains[-1] == pytest.approx(0.25)
    settings.set("muted", True)
    assert voice.say("Hi", common=True) is True
    assert voice.play(sounds.render("listen")) is True
    assert len(speaker.played) == 2
    settings.set("muted", False)
    settings.set("sounds", False)
    assert voice.effect("boot") is True
    assert len(speaker.played) == 2
    settings.set("sounds", True)
    assert voice.effect("boot") is True
    settings.set("muted", True)
    assert voice.effect("boot") is True
    settings.set("muted", False)
    ai.error = errors.ServiceError(errors.TIMEOUT, "tts")
    assert voice.say("uncached text") is False
    speaker.fail = True
    assert voice.play(sounds.render("listen")) is False
    voice.release()


def test_voice_prepare_caches_fixed_lines(tmp_path):
    voice, ai, _, _ = _voice(
        tmp_path,
    )
    original = voice.synthesize

    def fast(line, common=False):
        return original(line, common=common)

    voice.synthesize = fast
    voice.prepare(["One", "Two"], pause=0)
    assert len(ai.calls) == 2
    voice.prepare(["One", "Two"], pause=0)
    assert len(ai.calls) == 2
    ai.error = errors.ServiceError(errors.OFFLINE, "tts")
    voice.prepare(["Three"], pause=0)
    assert len(ai.calls) == 3


def test_service_errors_and_classification():
    error = errors.ServiceError(errors.TIMEOUT, "llm", "TimeoutError 504", retry_after=2)
    assert error.spoken == errors.SPOKEN[errors.TIMEOUT]
    assert error.eyes == "error"
    assert not error.retryable  # a second wait of the same length helps nobody
    assert errors.ServiceError(errors.UNAVAILABLE, "llm").retryable
    assert "llm: timeout" in str(error)
    assert errors.ServiceError(errors.NO_KEY, "llm").eyes == "setup_needed"
    assert not errors.ServiceError(errors.AUTH, "llm").retryable

    class StatusError(Exception):
        def __init__(self, status, headers=None):
            self.status_code = status
            self.response = type("R", (), {"headers": headers or {}})()

    assert errors.classify(StatusError(401), "llm").kind == errors.AUTH
    assert errors.classify(StatusError(429, {"retry-after": "5"}), "llm").kind == errors.RATE_LIMIT
    assert errors.classify(StatusError(429, {"retry-after": "9"}), "llm").retry_after == 9
    assert errors.classify(StatusError(504), "llm").kind == errors.TIMEOUT
    assert errors.classify(StatusError(503), "llm").kind == errors.UNAVAILABLE
    assert errors.classify(StatusError(400), "llm").kind == errors.BAD_REQUEST
    assert errors.classify(TimeoutError("secret prompt text"), "llm").kind == errors.TIMEOUT
    offline = errors.classify(OSError("network unreachable"), "stt")
    assert offline.kind == errors.OFFLINE and "network unreachable" not in str(offline)
    assert errors.classify(ConflictError(), "llm").kind == errors.UNAVAILABLE
    existing = errors.ServiceError(errors.AUTH, "x")
    assert errors.classify(existing, "y") is existing


class ConflictError(Exception):
    pass


def test_cloud_ai_provider_order_availability_cooldown_and_keys(monkeypatch):
    monkeypatch.setattr(config, "LLM_PROVIDER", "openrouter")
    monkeypatch.setattr(config, "STT_PROVIDER", "free")
    monkeypatch.setattr(config, "TTS_PROVIDER", "free")
    for name in ("OPENROUTER_API_KEY", "HACKCLUB_API_KEY", "OPENAI_API_KEY"):
        monkeypatch.setattr(config, name, "")
    ai = providers.CloudAI(monotonic=lambda: 100.0, sleep=lambda s: None)
    assert ai.order("llm") == []
    assert not ai.has_chat_key()
    with pytest.raises(errors.ServiceError) as exc:
        ai._available("llm")
    assert exc.value.kind == errors.NO_KEY
    monkeypatch.setattr(config, "OPENROUTER_API_KEY", "sk-or-real")
    monkeypatch.setattr(config, "OPENAI_API_KEY", "sk-openai-real")
    assert ai.order("llm") == ["openrouter", "openai"]
    assert ai.order("tts")[:2] == ["free", "openrouter"]
    assert ai.order("stt")[:2] == ["free", "openrouter"]
    assert ai.has_chat_key()
    monkeypatch.setattr(config, "LLM_PROVIDER", "mock")
    assert ai.order("llm") == ["mock"]


def test_cloud_ai_too_many_requests_is_rate_limited_by_status(monkeypatch):
    monkeypatch.setattr(config, "LLM_PROVIDER", "openrouter")
    monkeypatch.setattr(config, "OPENROUTER_API_KEY", "sk-or-real")
    monkeypatch.setattr(config, "HACKCLUB_API_KEY", "")
    monkeypatch.setattr(config, "OPENAI_API_KEY", "")
    ai = providers.CloudAI(sleep=lambda s: None)
    attempts = []

    def failing(provider):
        attempts.append(provider)
        error = Exception("rate limited")
        error.status_code = 429
        raise error

    with pytest.raises(errors.ServiceError) as exc:
        ai._call("llm", failing)
    assert exc.value.kind == errors.RATE_LIMIT
    assert attempts == ["openrouter"]
    # The provider is now in cooldown and is not called again.
    with pytest.raises(errors.ServiceError):
        ai._call("llm", failing)
    assert attempts == ["openrouter"]
    ai.unblock()
    with pytest.raises(errors.ServiceError):
        ai._call("llm", failing)
    assert attempts == ["openrouter", "openrouter"]


def test_cloud_ai_retries_transient_error_then_falls_back(monkeypatch):
    monkeypatch.setattr(config, "LLM_PROVIDER", "openrouter")
    monkeypatch.setattr(config, "OPENROUTER_API_KEY", "sk-or-real")
    monkeypatch.setattr(config, "HACKCLUB_API_KEY", "sk-hc-real")
    monkeypatch.setattr(config, "OPENAI_API_KEY", "")
    monkeypatch.setattr(config, "RETRY_ATTEMPTS", 2)
    monkeypatch.setattr(config, "RETRY_BACKOFF", 0)
    slept = []
    ai = providers.CloudAI(sleep=slept.append)
    failures = []

    def attempt(provider):
        failures.append(provider)
        if provider == "openrouter":
            raise errors.ServiceError(errors.UNAVAILABLE, "llm")
        return "ok"

    assert ai._call("llm", attempt) == "ok"
    assert failures == ["openrouter", "openrouter", "hackclub"]


def test_cloud_ai_call_skips_non_retryable(monkeypatch):
    monkeypatch.setattr(config, "LLM_PROVIDER", "mock")
    ai = providers.CloudAI()
    calls = []

    def attempt(provider):
        calls.append(provider)
        raise errors.ServiceError(errors.BAD_REQUEST, "llm")

    with pytest.raises(errors.ServiceError):
        ai._call("llm", attempt)
    assert calls == ["mock"]


def test_cloud_ai_mock_provider_end_to_end(monkeypatch):
    monkeypatch.setattr(config, "LLM_PROVIDER", "mock")
    monkeypatch.setattr(config, "STT_PROVIDER", "mock")
    monkeypatch.setattr(config, "TTS_PROVIDER", "mock")
    ai = providers.CloudAI()
    assert ai.transcribe(b"wav") == "Hello Yamper"
    assert list(ai.stream([{"role": "user", "content": "hi"}])) == ["[happy] You said: hi"]
    clip = ai.speak("hello")
    assert clip.seconds > 0
    ai.prewarm()
    ai.unblock()


def test_cloud_ai_stream_falls_back_before_first_word_only(monkeypatch):
    monkeypatch.setattr(config, "LLM_PROVIDER", "openrouter")
    monkeypatch.setattr(config, "OPENROUTER_API_KEY", "sk-or-real")
    monkeypatch.setattr(config, "HACKCLUB_API_KEY", "sk-hc-real")
    monkeypatch.setattr(config, "RETRY_ATTEMPTS", 1)
    ai = providers.CloudAI()
    ai._available = lambda service: ["openrouter", "hackclub"]

    def broken(provider, messages, tools, deep):
        if provider == "openrouter":
            raise errors.ServiceError(errors.UNAVAILABLE, "llm")
        yield "hello"

    ai._stream = broken
    assert list(ai.stream([{"role": "user", "content": "x"}])) == ["hello"]

    def half_broken(provider, messages, tools, deep):
        yield "first"
        raise errors.ServiceError(errors.TIMEOUT, "llm")

    ai.unblock()
    ai._stream = half_broken
    stream = ai.stream([{"role": "user", "content": "x"}])
    assert next(stream) == "first"
    with pytest.raises(errors.ServiceError):
        next(stream)

    def empty(provider, messages, tools, deep):
        if False:
            yield ""

    ai.unblock()
    ai._stream = empty
    with pytest.raises(errors.ServiceError) as exc:
        list(ai.stream([{"role": "user", "content": "x"}]))
    assert exc.value.kind == errors.EMPTY


def test_voice_thread_safe_play_lock(tmp_path):
    voice, _, speaker, _ = _voice(tmp_path)
    speaker.seconds = 0.05
    results = []
    threads = [
        threading.Thread(target=lambda: results.append(voice.play(sounds.render("listen"))))
        for _ in range(2)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert results == [True, True]
    assert len(speaker.played) == 2
