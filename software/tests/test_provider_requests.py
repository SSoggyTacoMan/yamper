"""The real OpenAI client against a small server that behaves like the AI services."""

import base64
import http.server
import json
import threading

import numpy as np
import pytest
from yamper import config, dsp, errors, persona, providers

TONE = np.full(2400, 900, dtype=np.int16)


class Service(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def _answer(self, body, kind="application/json", status=200, **headers):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        for name, value in headers.items():
            self.send_header(name.replace("_", "-"), value)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self.server.seen.append(
            ("GET", self.path, None, {name.lower(): value for name, value in self.headers.items()})
        )
        self._answer(b"{}")

    def do_POST(self):
        raw = self.rfile.read(int(self.headers["Content-Length"]))
        is_json = "json" in self.headers["Content-Type"]
        body = json.loads(raw) if is_json else raw
        self.server.seen.append(
            ("POST", self.path, body, {name.lower(): value for name, value in self.headers.items()})
        )
        if self.server.problem:
            status, headers = self.server.problem
            self._answer(b'{"error": {"message": "no"}}', status=status, **headers)
        elif self.path.endswith("/chat/completions"):
            pieces = [{"choices": [{"index": 0, "delta": {"content": p}}]} for p in ("Hi ", "you.")]
            events = [f"data: {json.dumps({'id': 'x', 'object': 'c', **p})}\n\n" for p in pieces]
            self._answer(("".join(events) + "data: [DONE]\n\n").encode(), "text/event-stream")
        elif self.path.endswith("/audio/transcriptions"):
            self._answer(json.dumps({"text": self.server.heard}).encode())
        else:
            sound = (
                TONE.tobytes() if body["response_format"] == "pcm" else dsp.encode_wav(TONE, 24000)
            )
            self._answer(sound, "audio/pcm")


@pytest.fixture
def service(monkeypatch):
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Service)
    server.seen, server.problem, server.heard = [], None, "What is a comet?"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    address = f"http://127.0.0.1:{server.server_address[1]}/v1"
    for name, (key, _) in providers.ENDPOINTS.items():
        monkeypatch.setitem(providers.ENDPOINTS, name, (key, address))
        monkeypatch.setattr(config, key, "")
    monkeypatch.setattr(config, "RETRY_ATTEMPTS", 1)
    # Never the real Google during a test.
    monkeypatch.setattr(providers.CloudAI, "_transcribe_google", lambda *_: "google heard this")
    monkeypatch.setattr(providers.GoogleSpeech, "warm", lambda _self: None)
    yield server
    server.shutdown()
    server.server_close()


def choose(monkeypatch, provider, key="sk-test-key"):
    monkeypatch.setattr(config, providers.ENDPOINTS[provider][0], key)
    for service in ("LLM", "STT", "TTS"):
        if service == "LLM" or provider != "hackclub":
            monkeypatch.setattr(config, f"{service}_PROVIDER", provider)
    monkeypatch.setattr(config, "CHAT_MODEL", config.DEFAULT_CHAT_MODELS[provider])
    return providers.CloudAI(sleep=lambda _s: None)


@pytest.mark.parametrize(
    ("provider", "limit"),
    [
        ("openrouter", "max_tokens"),
        ("hackclub", "max_tokens"),
        ("openai", "max_completion_tokens"),
    ],
)
def test_chat_is_streamed_with_the_right_limit(service, monkeypatch, provider, limit):
    ai = choose(monkeypatch, provider)
    assert list(ai.stream([{"role": "user", "content": "hello"}])) == ["Hi ", "you."]
    _, path, body, headers = service.seen[-1]
    assert path == "/v1/chat/completions" and body["stream"] is True
    assert body[limit] == providers.MAX_REPLY_TOKENS
    assert len({"max_tokens", "max_completion_tokens"} & set(body)) == 1
    assert headers["authorization"] == "Bearer sk-test-key"


def test_openrouter_speech_in_both_directions(service, monkeypatch):
    ai = choose(monkeypatch, "openrouter")
    wav = dsp.encode_wav(TONE, 16000)
    assert ai.transcribe(wav) == "What is a comet?"
    body = service.seen[-1][2]
    assert base64.b64decode(body["input_audio"]["data"]) == wav
    clip = ai.speak("Hello!", feeling="laughing")
    assert clip.samples.tolist() == TONE.tolist() and clip.rate == 24000
    body = service.seen[-1][2]
    assert body["model"] == "elevenlabs/eleven-v4-turbo" and body["voice"] == "jessica"
    assert body["input"] == "[laughs] Hello!"


def test_every_feeling_of_the_model_is_acted_or_left_out(service, monkeypatch):
    ai = choose(monkeypatch, "openrouter")
    assert set(providers.FEELINGS) <= set(persona.EMOTIONS)
    ai.speak("Hello!", feeling="neutral")
    assert service.seen[-1][2]["input"] == "Hello!"


def test_elevenlabs_refuses_a_speed_so_yamper_changes_it_itself(service, monkeypatch):
    ai = choose(monkeypatch, "openrouter")
    tempo = []
    decode = providers.decode
    monkeypatch.setattr(
        providers,
        "decode",
        lambda audio, **o: tempo.append(o.pop("tempo", 1.0)) or decode(audio, **o),
    )
    ai.speak("Hello!", rate=1.2)
    assert "speed" not in service.seen[-1][2] and tempo == [1.2]


def test_the_low_cost_voice_has_its_own_model_and_no_feelings(service, monkeypatch):
    ai = choose(monkeypatch, "openrouter")
    ai.speak("Hello!", voice="af_heart", rate=1.2, feeling="sad")
    body = service.seen[-1][2]
    assert body["model"] == "hexgrad/kokoro-82m" and body["voice"] == "af_heart"
    assert body["speed"] == 1.2 and body["input"] == "Hello!"


def test_openai_speech_in_both_directions(service, monkeypatch):
    ai = choose(monkeypatch, "openai")
    assert ai.transcribe(dsp.encode_wav(TONE, 16000)) == "What is a comet?"
    assert b'filename="speech.wav"' in service.seen[-1][2]
    assert ai.speak("Hello!", voice="coral").samples.tolist() == TONE.tolist()
    body = service.seen[-1][2]
    assert body["voice"] == "coral" and "instructions" in body and "speed" not in body


def test_words_invented_from_silence_are_not_speech(service, monkeypatch):
    ai = choose(monkeypatch, "openrouter")
    service.heard = "Thank you for watching!"
    with pytest.raises(errors.ServiceError) as caught:
        ai._transcribe("openrouter", b"")
    assert caught.value.kind == errors.NO_SPEECH


@pytest.mark.parametrize(
    ("status", "headers", "kind"),
    [
        (401, {}, errors.AUTH),
        (429, {"Retry_After": "7"}, errors.RATE_LIMIT),
        (503, {}, errors.UNAVAILABLE),
        (400, {}, errors.BAD_REQUEST),
    ],
)
def test_answers_of_a_service_in_trouble(service, monkeypatch, capsys, status, headers, kind):
    ai = choose(monkeypatch, "hackclub", key="sk-very-secret")
    service.problem = (status, headers)
    with pytest.raises(errors.ServiceError) as caught:
        list(ai.stream([{"role": "user", "content": "my private question"}]))
    assert caught.value.kind == kind
    out = capsys.readouterr().out
    assert "private" not in out and "sk-very-secret" not in out


def test_a_broken_voice_falls_back_to_the_free_one(service, monkeypatch):
    ai = choose(monkeypatch, "openai")
    service.problem = (404, {})  # what the speech endpoint will say after it has been removed
    original = ai._speak
    monkeypatch.setattr(
        ai,
        "_speak",
        lambda provider, *rest: (
            dsp.Clip(TONE, 24000) if provider == "free" else original(provider, *rest)
        ),
    )
    clip = ai.speak("Hello!")
    assert clip.stand_in is True


def test_prewarm_opens_a_connection_and_never_fails(service, monkeypatch):
    ai = choose(monkeypatch, "hackclub")
    ai.prewarm()
    assert service.seen[-1][0] == "GET"
    service.shutdown()
    monkeypatch.setitem(providers.ENDPOINTS, "openai", ("OPENAI_API_KEY", "http://127.0.0.1:1/v1"))
    choose(monkeypatch, "openai").prewarm()


def test_prewarm_gets_every_step_ready_and_keeps_it_ready(service, monkeypatch):
    ready = []
    monkeypatch.setattr(providers.GoogleSpeech, "warm", lambda self: ready.append(self))
    ai = choose(monkeypatch, "openrouter")
    monkeypatch.setattr(config, "STT_PROVIDER", "free")
    ai.prewarm()
    assert ready == [ai.google]
    assert [method for method, *_ in service.seen] == ["GET", "GET"]  # to think, and to speak
    # Longer than the 5 seconds of the client itself: a question can take longer than that.
    pool = ai._client("openrouter", 5.0)._client._transport._pool
    assert pool._keepalive_expiry == providers.KEEP_OPEN_SECONDS


def test_google_voice_and_offline_voice(monkeypatch):
    spoken = {}

    class FakeGtts:
        def __init__(self, text, **options):
            spoken.update(options, text=text)

        def write_to_fp(self, file):
            file.write(dsp.encode_wav(TONE, 24000))

    monkeypatch.setattr("gtts.gTTS", FakeGtts)
    monkeypatch.setattr(config, "TTS_PROVIDER", "free")
    assert providers.CloudAI().speak("Hi").samples.tolist() == TONE.tolist()
    assert spoken["tld"] == "com" and spoken["text"] == "Hi"

    monkeypatch.setattr(providers.shutil, "which", lambda _name: None)
    with pytest.raises(errors.ServiceError) as caught:
        providers.CloudAI.speak_offline("Hi", 1.0)
    assert caught.value.kind == errors.OFFLINE
    monkeypatch.setattr(providers.shutil, "which", lambda name: f"/usr/bin/{name}")
    calls = []

    def run(command, **options):
        calls.append((command, options["input"]))
        return type("Result", (), {"stdout": dsp.encode_wav(TONE, 22050)})()

    monkeypatch.setattr(providers.subprocess, "run", run)
    assert providers.CloudAI.speak_offline("Hi", 1.0).rate == 22050
    assert calls[0][1] == b"Hi" and "Hi" not in calls[0][0]  # not visible in the process list
