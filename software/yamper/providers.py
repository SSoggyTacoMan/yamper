"""The online services: speech to text, the language model, and text to speech.

Each service has a selected provider and fallbacks. A provider that keeps failing is
left alone for a while (see ``errors.COOLDOWN``), so a broken key or an outage costs
one failed call and not one for every sentence.
"""

from __future__ import annotations

import base64
import io
import re
import shutil
import subprocess
import threading
import time
from collections.abc import Callable, Iterator
from typing import Any, Protocol, TypeVar

from . import config, errors
from .dsp import Clip, decode
from .errors import ServiceError, classify

T = TypeVar("T")

ENDPOINTS: dict[str, tuple[str, str | None]] = {
    "openrouter": ("OPENROUTER_API_KEY", "https://openrouter.ai/api/v1"),
    "hackclub": ("HACKCLUB_API_KEY", "https://ai.hackclub.com/proxy/v1"),
    "openai": ("OPENAI_API_KEY", None),
}
MAX_REPLY_TOKENS = 400
ESPEAK = "espeak-ng"
GTTS_ACCENTS = ("com", "co.uk", "com.au", "ca", "co.in", "ie", "co.za")
VOICE_STYLE = "Speak like a cheerful, warm little robot puppy. Friendly, light and clear."
# Whisper models invent these for noise without speech.
_INVENTED = re.compile(r"(thanks|thank you) for watching|subscribe|subtitles by|^\W*$", re.I)


class AI(Protocol):
    """What a conversation needs; tests and the simulator have their own versions."""

    def transcribe(self, wav: bytes) -> str: ...
    def stream(self, messages: list[dict[str, str]]) -> Iterator[str]: ...
    def speak(self, text: str, voice: str = "", rate: float = 1.0) -> Clip: ...
    def prewarm(self) -> None: ...
    def has_chat_key(self) -> bool: ...


def has_key(provider: str) -> bool:
    if provider in ("free", "espeak", "mock"):
        return True
    return not config.is_placeholder_secret(getattr(config, ENDPOINTS[provider][0]))


class CloudAI:
    def __init__(
        self,
        *,
        monotonic: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        on_error: Callable[[ServiceError], None] | None = None,
    ):
        self._monotonic = monotonic
        self._sleep = sleep
        self._on_error = on_error
        self._clients: dict[str, Any] = {}
        self._lock = threading.Lock()
        self._blocked: dict[tuple[str, str], tuple[float, ServiceError]] = {}

    # --- Choosing a provider ---

    def order(self, service: str) -> list[str]:
        if service == "llm":
            selected, others = config.LLM_PROVIDER, ["openrouter", "hackclub", "openai"]
        elif service == "stt":
            selected, others = config.STT_PROVIDER, ["free", "openrouter", "openai"]
        else:
            selected, others = config.TTS_PROVIDER, ["free", "openrouter", "openai", "espeak"]
        if selected == "mock":
            return ["mock"]
        names = [selected, *(name for name in others if name != selected)]
        return [name for name in names if has_key(name)]

    def has_chat_key(self) -> bool:
        return bool(self.order("llm"))

    def _block(self, service: str, provider: str, error: ServiceError) -> None:
        seconds = max(errors.COOLDOWN.get(error.kind, 0.0), error.retry_after)
        if seconds:
            self._blocked[(service, provider)] = (self._monotonic() + seconds, error)

    def unblock(self) -> None:
        """Forget earlier failures, for example after the internet came back."""
        self._blocked.clear()

    def _available(self, service: str) -> list[str]:
        """Skip blocked providers. When all are blocked, report why at once."""
        names = self.order(service)
        if not names:
            raise ServiceError(errors.NO_KEY, service)
        now = self._monotonic()
        blocked = {
            name: self._blocked[(service, name)][1]
            for name in names
            if self._blocked.get((service, name), (0.0, None))[0] > now
        }
        free = [name for name in names if name not in blocked]
        if not free:
            raise next(iter(blocked.values()))
        return free

    def _report(self, service: str, provider: str, exc: BaseException) -> ServiceError:
        error = classify(exc, "")
        error.service = f"{service}/{provider}"
        print(f"service problem: {error}")
        self._block(service, provider, error)
        if self._on_error:
            self._on_error(error)
        return error

    def _call(self, service: str, attempt: Callable[[str], T]) -> T:
        """Try providers in order, each one at most twice, and only when that can help."""
        first: ServiceError | None = None
        for provider in self._available(service):
            for number in range(config.RETRY_ATTEMPTS):
                try:
                    return attempt(provider)
                except Exception as exc:
                    error = self._report(service, provider, exc)
                    if first is None or first.kind == errors.NO_SPEECH:
                        first = error
                    if not error.retryable or number + 1 >= config.RETRY_ATTEMPTS:
                        break
                    self._sleep(config.RETRY_BACKOFF * 2**number)
        assert first is not None
        raise first

    # --- OpenAI-compatible clients ---

    def _client(self, provider: str, timeout: float) -> Any:
        with self._lock:
            if provider not in self._clients:
                from openai import OpenAI

                key_name, base_url = ENDPOINTS[provider]
                # max_retries=0: _call retries. Stacking the SDK's own retries on top
                # would triple the wait when a provider is down.
                self._clients[provider] = OpenAI(
                    api_key=getattr(config, key_name), base_url=base_url, max_retries=0
                )
            return self._clients[provider].with_options(timeout=timeout)

    def prewarm(self) -> None:
        """Open the connection to the language model while the owner is still talking."""
        for provider in self.order("llm")[:1]:
            if provider == "mock":
                return
            try:
                self._client(provider, 5.0).get("/", cast_to=object)
            except Exception:
                pass  # any answer, even "not found", leaves an open connection

    # --- Speech to text ---

    def transcribe(self, wav: bytes) -> str:
        return self._call("stt", lambda provider: self._transcribe(provider, wav))

    def _transcribe(self, provider: str, wav: bytes) -> str:
        if provider == "mock":
            return "Hello Yamper"
        if provider == "free":
            return self._transcribe_google(wav)
        selected = provider == config.STT_PROVIDER
        model = (config.STT_MODEL if selected else "") or config.DEFAULT_STT_MODELS[provider]
        client = self._client(provider, config.STT_TIMEOUT)
        if provider == "openrouter":
            audio = {"data": base64.b64encode(wav).decode("ascii"), "format": "wav"}
            body = {"model": model, "input_audio": audio, "language": "en"}
            result = client.post("/audio/transcriptions", body=body, cast_to=object)
            text = result.get("text") if isinstance(result, dict) else None
        else:
            file = io.BytesIO(wav)
            file.name = "speech.wav"
            text = client.audio.transcriptions.create(model=model, file=file).text
        text = (text or "").strip()
        if _INVENTED.search(text):
            raise ServiceError(errors.NO_SPEECH, provider)
        return text

    def _transcribe_google(self, wav: bytes) -> str:
        import speech_recognition as sr

        recognizer = sr.Recognizer()
        recognizer.operation_timeout = config.STT_TIMEOUT
        with sr.AudioFile(io.BytesIO(wav)) as source:
            audio = recognizer.record(source)
        key = None if config.is_placeholder_secret(config.GOOGLE_API_KEY) else config.GOOGLE_API_KEY
        try:
            try:
                return recognizer.recognize_google(audio, key=key)
            except sr.UnknownValueError:
                raise
            except Exception as exc:
                if key is None or classify(exc, "google").kind != errors.AUTH:
                    raise
                print("Google API key refused, using the shared one")
                return recognizer.recognize_google(audio, key=None)
        except sr.UnknownValueError:
            raise ServiceError(errors.NO_SPEECH, "google") from None

    # --- Language model ---

    def stream(self, messages: list[dict[str, str]]) -> Iterator[str]:
        """Yield the reply in pieces. Falls back only while nothing was said yet."""
        first: ServiceError | None = None
        for provider in self._available("llm"):
            for number in range(config.RETRY_ATTEMPTS):
                started = False
                try:
                    for piece in self._stream(provider, messages):
                        started = True
                        yield piece
                    if started:
                        return
                    raise ServiceError(errors.EMPTY, provider)
                except Exception as exc:
                    error = self._report("llm", provider, exc)
                    if started:
                        raise error from exc
                    first = first or error
                    if not error.retryable or number + 1 >= config.RETRY_ATTEMPTS:
                        break
                    self._sleep(config.RETRY_BACKOFF * 2**number)
        assert first is not None
        raise first

    def _stream(self, provider: str, messages: list[dict[str, str]]) -> Iterator[str]:
        if provider == "mock":
            yield f"[happy] You said: {messages[-1]['content']}"
            return
        model = (
            config.CHAT_MODEL
            if provider == config.LLM_PROVIDER
            else config.DEFAULT_CHAT_MODELS[provider]
        )
        # Current OpenAI models reject max_tokens; the other providers document it.
        limit = "max_completion_tokens" if provider == "openai" else "max_tokens"
        stream = self._client(provider, config.LLM_TIMEOUT).chat.completions.create(
            model=model, messages=messages, stream=True, **{limit: MAX_REPLY_TOKENS}
        )
        try:
            for chunk in stream:
                choices = getattr(chunk, "choices", None)
                piece = getattr(choices[0].delta, "content", None) if choices else None
                if piece:
                    yield piece
        finally:
            stream.close()

    # --- Text to speech ---

    def speak(self, text: str, voice: str = "", rate: float = 1.0) -> Clip:
        def attempt(provider: str) -> Clip:
            clip = self._speak(provider, text, voice, rate)
            clip.stand_in = provider != config.TTS_PROVIDER
            return clip

        return self._call("tts", attempt)

    def _speak(self, provider: str, text: str, voice: str, rate: float) -> Clip:
        selected = provider == config.TTS_PROVIDER
        voice = voice if selected else ""
        if provider == "mock":
            from .sounds import render

            return render("listen")
        if provider == "espeak":
            return self._speak_offline(text, rate)
        if provider == "free":
            from gtts import gTTS

            buffer = io.BytesIO()
            accent = voice if voice in GTTS_ACCENTS else "com"
            gTTS(text, lang="en", tld=accent, timeout=config.TTS_TIMEOUT).write_to_fp(buffer)
            return self._decoded(buffer.getvalue(), tempo=rate)

        model = (config.TTS_MODEL if selected else "") or config.DEFAULT_TTS_MODELS[provider]
        options: dict[str, Any] = {}
        if abs(rate - 1.0) > 0.01:
            options["speed"] = rate
        if model.startswith("gpt-4o"):
            options["instructions"] = VOICE_STYLE
        response = self._client(provider, config.TTS_TIMEOUT).audio.speech.create(
            model=model,
            voice=voice or config.DEFAULT_TTS_VOICES[provider],
            input=text,
            # Both formats need no decoder, which saves about half a second on the Pi.
            response_format="wav" if provider == "openai" else "pcm",
            **options,
        )
        return self._decoded(response.content, raw_rate=config.TTS_PCM_RATE)

    @staticmethod
    def _decoded(audio: bytes, **options: Any) -> Clip:
        if not audio:
            raise ServiceError(errors.EMPTY, "tts")
        # Some providers answer MP3 whatever was asked for.
        if audio[:3] == b"ID3" or (audio[0] == 0xFF and audio[1] & 0xE0 == 0xE0):
            options.pop("raw_rate", None)
        return decode(audio, timeout=config.PLAYBACK_TIMEOUT, **options)

    @staticmethod
    def _speak_offline(text: str, rate: float) -> Clip:
        """A robotic but always available voice, so Yamper can explain what is wrong."""
        if shutil.which(ESPEAK) is None:
            raise ServiceError(errors.OFFLINE, "espeak", "not installed")
        result = subprocess.run(
            [ESPEAK, "-v", "en-us", "-p", "75", "-s", str(int(165 * rate)), "--stdin", "--stdout"],
            input=text.encode("utf-8"),
            capture_output=True,
            check=True,
            timeout=config.TTS_TIMEOUT,
        )
        return decode(result.stdout)
