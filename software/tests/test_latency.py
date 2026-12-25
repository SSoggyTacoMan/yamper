import threading
import time

from yamper import audio, config, main
from yamper.eyes import Eyes
from yamper.hardware import (
    FakeDisplay,
    FakeMicrophone,
    FakeSpeaker,
    make_silence_wav,
)

from tests.fakes import RecordingButton, RecordingEyes


class ScriptedAI:
    def __init__(self, deltas, tts_fn=None):
        self.deltas = deltas
        self.tts_fn = tts_fn or (lambda _text: b"RIFF-audio")
        self.sentences = []
        self.streamed = []

    def transcribe(self, _wav):
        return "hello"

    def stream_chat(self, user_text, history):
        for delta in self.deltas:
            self.streamed.append(delta)
            yield delta
        history.append({"role": "user", "content": user_text})
        history.append({"role": "assistant", "content": "".join(self.deltas)})

    def text_to_speech(self, text):
        self.sentences.append(text)
        return self.tts_fn(text)


def test_sentence_splitter_emits_sentences_incrementally():
    splitter = audio.SentenceSplitter()
    assert splitter.feed("Hello wor") == []
    assert splitter.feed("ld. How are") == ["Hello world."]
    assert splitter.feed(" you? More") == ["How are you?"]
    assert splitter.flush() == ["More"]
    assert splitter.flush() == []


def test_stream_chat_yields_deltas_with_retry_timeout_and_history(monkeypatch):
    sleeps = []
    monkeypatch.setattr(time, "sleep", lambda s: sleeps.append(s))
    monkeypatch.setattr(config, "LLM_PROVIDER", "openai")
    monkeypatch.setattr(config, "OPENAI_API_KEY", "real-test-key")
    monkeypatch.setattr(config, "LLM_TIMEOUT", 13.0)
    monkeypatch.setattr(config, "RETRY_ATTEMPTS", 2)
    monkeypatch.setattr(config, "RETRY_BACKOFF", 0.25)
    monkeypatch.setattr(config, "MAX_HISTORY", 10)
    monkeypatch.setattr(config, "MAX_HISTORY_CHARS", 10000)
    monkeypatch.setattr(config, "MAX_HISTORY_TOKENS", 10000)

    calls = []

    def create(**kwargs):
        calls.append(kwargs)
        if len(calls) == 1:
            raise TimeoutError("retry me")

        def chunks():
            for piece in ("Hel", "lo. ", "Bye."):
                yield type(
                    "Chunk",
                    (),
                    {
                        "choices": [
                            type("Choice", (), {"delta": type("Delta", (), {"content": piece})()})()
                        ]
                    },
                )()

        return chunks()

    fake_client = type(
        "Client",
        (),
        {
            "chat": type(
                "Chat",
                (),
                {"completions": type("Completions", (), {"create": staticmethod(create)})()},
            )()
        },
    )()
    monkeypatch.setattr(audio, "_get_client", lambda: fake_client)
    history = []
    assert "".join(audio.stream_chat("hi", history)) == "Hello. Bye."
    assert history[-1] == {"role": "assistant", "content": "Hello. Bye."}
    assert len(calls) == 2
    assert calls[0]["stream"] is True
    assert calls[0]["timeout"] == 13.0
    assert sleeps == [0.25]


def test_pipeline_timing_one_line_with_decode_and_play_totals(monkeypatch, capsys):
    monkeypatch.setattr(main.time, "sleep", lambda _s: None)
    eyes = RecordingEyes()
    button = RecordingButton(pressed=True)
    speaker = FakeSpeaker(decode_ms=1.5, play_ms=2.5)
    ai = ScriptedAI(["First sentence. Second sentence."])
    history = []

    result = main.process_audio_interaction(
        eyes,
        button,
        history,
        microphone=FakeMicrophone(make_silence_wav(0.02)),
        speaker=speaker,
        ai=ai,
    )

    out = capsys.readouterr().out
    timing_lines = [line for line in out.splitlines() if line.startswith("YAMPER_TIMING ")]
    assert len(timing_lines) == 1
    fields = dict(part.split("=", 1) for part in timing_lines[0].split()[1:])
    for key in ("record_ms", "stt_ms", "llm_ms", "tts_ms", "decode_ms", "play_ms", "total_ms"):
        assert key in fields
        assert float(fields[key]) >= 0.0
    assert fields["outcome"] == "ok"
    assert fields["segments"] == "2"
    assert fields["decode_ms"] == "3.0"
    assert fields["play_ms"] == "5.0"
    assert ai.sentences == ["First sentence.", "Second sentence."]
    assert result[-1]["content"] == "First sentence. Second sentence."


def test_first_sentence_tts_starts_before_reply_stream_finishes(monkeypatch, capsys):
    monkeypatch.setattr(main.time, "sleep", lambda _s: None)
    first_tts = threading.Event()

    def tts(text):
        if text == "First sentence.":
            first_tts.set()
        return b"RIFF-audio"

    class SlowStreamAI(ScriptedAI):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.tts_during_stream = False

        def stream_chat(self, user_text, history):
            yield "First sentence."
            self.tts_during_stream = first_tts.wait(timeout=0.5)
            yield " Second sentence."
            history.append({"role": "user", "content": user_text})
            history.append({"role": "assistant", "content": "First sentence. Second sentence."})

    ai = SlowStreamAI(["First sentence.", " Second sentence."], tts_fn=tts)
    speaker = FakeSpeaker()
    result = main.process_audio_interaction(
        RecordingEyes(),
        RecordingButton(pressed=True),
        [],
        microphone=FakeMicrophone(make_silence_wav(0.02)),
        speaker=speaker,
        ai=ai,
    )
    assert ai.tts_during_stream is True
    assert result[-1]["content"] == "First sentence. Second sentence."
    assert ai.sentences == ["First sentence.", "Second sentence."]


def test_playback_starts_while_next_sentence_is_synthesized(monkeypatch, capsys):
    monkeypatch.setattr(main.time, "sleep", lambda _s: None)
    first_played = threading.Event()
    tts_overlap_ok = []

    class OverlapSpeaker(FakeSpeaker):
        def play_audio_timed(self, audio_bytes):
            if audio_bytes == b"audio-1":
                first_played.set()
            return super().play_audio_timed(audio_bytes)

    def tts(text):
        if text == "One.":
            return b"audio-1"
        # Playback of sentence 1 must be able to happen while sentence 2 TTS runs.
        tts_overlap_ok.append(first_played.wait(timeout=1.0))
        return b"audio-2"

    ai = ScriptedAI(["One. Two."], tts_fn=tts)
    speaker = OverlapSpeaker()
    main.process_audio_interaction(
        RecordingEyes(),
        RecordingButton(pressed=True),
        [],
        microphone=FakeMicrophone(make_silence_wav(0.02)),
        speaker=speaker,
        ai=ai,
    )
    assert tts_overlap_ok == [True]
    assert speaker.audio_calls == [b"audio-1", b"audio-2"]


def test_openai_tts_requests_wav_and_wav_path_skips_pydub_and_subprocess(monkeypatch):
    # OpenAI TTS path requests WAV (WAV decode is direct PCM, no pydub/ffmpeg).
    monkeypatch.setattr(config, "TTS_PROVIDER", "openai")
    monkeypatch.setattr(config, "OPENAI_API_KEY", "real-test-key")
    captured = {}

    class Speech:
        def create(self, **kwargs):
            captured.update(kwargs)
            return type("Response", (), {"content": make_silence_wav(0.01)})()

    fake_client = type("Client", (), {"audio": type("Audio", (), {"speech": Speech()})()})()
    monkeypatch.setattr(audio, "_get_audio_client", lambda timeout=None: fake_client)
    wav = audio.text_to_speech("hello")
    assert captured["response_format"] == "wav"
    assert wav.startswith(b"RIFF")

    from yamper.hardware import SoundDeviceSpeaker

    class FakeSD:
        def __init__(self):
            self.played = []
            self.waited = 0

        def play(self, data, samplerate=None, device=None):
            self.played.append((data, samplerate, device))

        def wait(self):
            self.waited += 1

    def forbid_subprocess(*args, **kwargs):
        raise AssertionError("WAV playback must not invoke pydub/ffmpeg/afplay")

    monkeypatch.setattr("yamper.hardware.subprocess.run", forbid_subprocess)
    fake_sd = FakeSD()
    speaker = SoundDeviceSpeaker(sd_module=fake_sd)
    result = speaker.play_audio_timed(wav)
    assert result.ok is True
    assert result.decode_ms >= 0.0 and result.play_ms >= 0.0
    assert len(fake_sd.played) == 1 and fake_sd.waited == 1


def test_thinking_eyes_animation_runs_on_own_thread():
    left = FakeDisplay()
    right = FakeDisplay()
    eyes = Eyes(left, right)
    eyes.start()
    try:
        eyes.set_state("thinking")
        deadline = time.time() + 2.0
        while left.display_calls < 2 and time.time() < deadline:
            time.sleep(0.02)
    finally:
        eyes.stop()
    assert eyes.state == "thinking"
    assert left.display_calls >= 2
    assert right.display_calls >= 2


def test_clients_do_not_stack_sdk_retries_on_top_of_ours(monkeypatch):
    for key in ("OPENAI_API_KEY", "OPENROUTER_API_KEY", "HACKCLUB_API_KEY"):
        monkeypatch.setattr(config, key, f"real-{key}")
    hosts = {}
    for provider in ("openrouter", "hackclub", "openai"):
        monkeypatch.setattr(config, "LLM_PROVIDER", provider)
        client = audio._get_client()
        assert client.max_retries == 0
        hosts[provider] = client.base_url.host
    assert hosts == {
        "openrouter": "openrouter.ai",
        "hackclub": "ai.hackclub.com",
        "openai": "api.openai.com",
    }
    assert audio._get_audio_client().max_retries == 0


def test_openai_gets_the_token_limit_name_it_accepts(monkeypatch):
    monkeypatch.setattr(config, "LLM_PROVIDER", "openai")
    assert audio._reply_limit() == {"max_completion_tokens": 200}
    monkeypatch.setattr(config, "LLM_PROVIDER", "hackclub")
    assert audio._reply_limit() == {"max_tokens": 200}
