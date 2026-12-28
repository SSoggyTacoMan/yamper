"""Google's speech recognition, against a small server that behaves like it."""

import http.client
import http.server
import json
import threading

import numpy as np
import pytest
from yamper import config, dsp, errors, google_speech, providers

SOUND = np.arange(800, dtype=np.int16)
WAV = dsp.encode_wav(SOUND, 16000)
HEARD = {"alternative": [{"transcript": "hello there", "confidence": 0.9}, {"transcript": "yo"}]}


class Google(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def do_POST(self):
        sound = self.rfile.read(int(self.headers["Content-Length"]))
        key = self.path.rpartition("key=")[2]
        self.server.seen.append((self.client_address, key, self.headers["Content-Type"], sound))
        status = 403 if key == "bad-key" else self.server.status
        lines = [{"result": []}, {"result": self.server.result, "result_index": 0}]
        body = "\n".join(map(json.dumps, lines)).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        self.close_connection = self.server.hang_up  # without saying so, as a real one can


@pytest.fixture
def google(monkeypatch):
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Google)
    server.seen, server.status, server.result, server.hang_up = [], 200, [HEARD], False
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def connect(self):
        connection = http.client.HTTPConnection(*server.server_address, timeout=5)
        connection.connect()
        return connection

    monkeypatch.setattr(google_speech.GoogleSpeech, "_connect", connect)
    monkeypatch.setattr(google_speech, "_shared_key", lambda: "shared")
    monkeypatch.setattr(config, "GOOGLE_API_KEY", "")
    yield server
    server.shutdown()
    server.server_close()


def connections(google):
    return len({address for address, *_ in google.seen})


def test_the_recording_goes_out_as_it_is_over_one_connection(google):
    speech = google_speech.GoogleSpeech()
    speech.warm()
    assert speech.recognise(WAV) == speech.recognise(WAV) == "hello there"
    _, key, kind, sound = google.seen[0]
    assert key == "shared" and kind == "audio/l16; rate=16000" and sound == SOUND.tobytes()
    assert connections(google) == 1


def test_a_refused_key_is_tried_only_once(google, monkeypatch):
    monkeypatch.setattr(config, "GOOGLE_API_KEY", "bad-key")
    speech = google_speech.GoogleSpeech()
    assert speech.recognise(WAV) == speech.recognise(WAV) == "hello there"
    assert [key for _, key, *_ in google.seen] == ["bad-key", "shared", "shared"]
    monkeypatch.setattr(config, "GOOGLE_API_KEY", "a-better-key")
    speech.recognise(WAV)
    assert google.seen[-1][1] == "a-better-key"


def test_a_connection_that_google_closed_is_replaced(google):
    google.hang_up = True
    speech = google_speech.GoogleSpeech()
    assert speech.recognise(WAV) == speech.recognise(WAV) == "hello there"
    assert len(google.seen) == connections(google) == 2


def test_an_old_connection_is_not_trusted(google, monkeypatch):
    speech = google_speech.GoogleSpeech()
    speech.recognise(WAV)
    monkeypatch.setattr(google_speech, "FRESH_SECONDS", 0.0)
    speech.recognise(WAV)
    assert connections(google) == 2


@pytest.mark.parametrize("result", [[], [{"alternative": []}], [{"final": True}]])
def test_nothing_heard_is_not_a_failure_of_google(google, result):
    google.result = result
    with pytest.raises(errors.ServiceError) as caught:
        google_speech.GoogleSpeech().recognise(WAV)
    assert caught.value.kind == errors.NO_SPEECH


def test_problems_get_their_usual_name(google, monkeypatch):
    monkeypatch.setattr(config, "STT_PROVIDER", "free")
    monkeypatch.setattr(config, "RETRY_ATTEMPTS", 1)
    monkeypatch.setattr(providers.CloudAI, "order", lambda *_: ["free"])
    google.status = 503
    with pytest.raises(errors.ServiceError) as caught:
        providers.CloudAI().transcribe(WAV)
    assert caught.value.kind == errors.UNAVAILABLE


def test_the_library_still_has_a_key_for_everybody():
    assert google_speech._shared_key().startswith("AIza")
