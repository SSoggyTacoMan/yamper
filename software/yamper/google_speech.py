"""Google's free speech recognition, without the wait.

The SpeechRecognition library first runs a separate program that turns the recording into
FLAC, which took up to ten seconds on a Mac, and opens a new connection for every question.
Google also takes the recording as it is, so it goes out at once over a connection that was
opened while the owner was still talking. This way it is encrypted too.
"""

from __future__ import annotations

import http.client
import json
import ssl
import time
import urllib.parse

from . import config, errors
from .dsp import decode
from .errors import ServiceError

HOST = "www.google.com"
FRESH_SECONDS = 60.0  # after this, a router may have dropped the connection without a word
REFUSED = (400, 401, 403)


class SpeechError(RuntimeError):
    def __init__(self, status: int):
        super().__init__(status)
        self.status_code = status


class GoogleSpeech:
    def __init__(self) -> None:
        self._open: list[tuple[http.client.HTTPConnection, float]] = []
        self._secure: ssl.SSLContext | None = None
        self._refused = ""  # a key that Google does not accept, so it is tried only once

    def _connect(self) -> http.client.HTTPConnection:
        self._secure = self._secure or ssl.create_default_context()
        connection = http.client.HTTPSConnection(
            HOST, timeout=config.STT_TIMEOUT, context=self._secure
        )
        connection.connect()
        return connection

    def _take(self) -> http.client.HTTPConnection | None:
        """An open connection that nobody else uses: an interrupted question may still run."""
        while self._open:
            connection, used = self._open.pop()
            if time.monotonic() - used < FRESH_SECONDS:
                return connection
            connection.close()
        return None

    def _give_back(self, connection: http.client.HTTPConnection) -> None:
        self._open.append((connection, time.monotonic()))

    def warm(self) -> None:
        """Get ready while the owner is still talking."""
        _shared_key()  # loading the library takes a moment on a Pi
        self._give_back(self._take() or self._connect())

    def recognise(self, wav: bytes) -> str:
        clip = decode(wav)
        own = "" if config.is_placeholder_secret(config.GOOGLE_API_KEY) else config.GOOGLE_API_KEY
        if own and own != self._refused:
            try:
                return _best(self._ask(own, clip.samples.tobytes(), clip.rate))
            except SpeechError as error:
                if error.status_code not in REFUSED:
                    raise
                print("Google API key refused, using the shared one from now on")
                self._refused = own
        return _best(self._ask(_shared_key(), clip.samples.tobytes(), clip.rate))

    def _ask(self, key: str, sound: bytes, rate: int) -> str:
        query = {"client": "chromium", "lang": "en-US", "pFilter": 0, "key": key}
        path = f"/speech-api/v2/recognize?{urllib.parse.urlencode(query)}"
        waiting = self._take()
        while True:
            connection = waiting or self._connect()
            try:
                connection.request("POST", path, sound, {"Content-Type": f"audio/l16; rate={rate}"})
                response = connection.getresponse()
                text = response.read().decode("utf-8")
            except (ConnectionError, http.client.HTTPException):
                connection.close()
                if waiting is None:
                    raise
                waiting = None  # Google had closed it already; a new one works
                continue
            except BaseException:
                connection.close()
                raise
            if response.will_close:
                connection.close()
            else:
                self._give_back(connection)
            if response.status != 200:
                raise SpeechError(response.status)
            return text


def _shared_key() -> str:
    """The key that the library brings along for everybody."""
    from speech_recognition.recognizers import google

    return str(google.create_request_builder(endpoint="").key)


def _best(answer: str) -> str:
    """The first line is empty, and the next one has what was heard, best guess first."""
    for line in answer.splitlines():
        for result in json.loads(line).get("result", []) if line.strip() else ():
            for guess in result.get("alternative", []):
                if guess.get("transcript"):
                    return str(guess["transcript"])
    raise ServiceError(errors.NO_SPEECH, "google")
