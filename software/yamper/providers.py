"""The online services: speech to text, the language model, and text to speech.

Each service has a selected provider and fallbacks. A provider that keeps failing is
left alone for a while (see ``errors.COOLDOWN``), so a broken key or an outage costs
one failed call and not one for every sentence.
"""

from __future__ import annotations

import base64
import io
import json
import re
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from typing import Any, Protocol, TypeVar

from . import config, errors, responses
from .apps import ToolCall
from .chatgpt import ChatGPT
from .dsp import Clip, decode
from .errors import ServiceError, classify
from .google_speech import GoogleSpeech
from .openrouter import Account

T = TypeVar("T")

ENDPOINTS: dict[str, tuple[str, str | None]] = {
    "openrouter": ("OPENROUTER_API_KEY", None),  # the address is in config.OPENROUTER_URL
    "hackclub": ("HACKCLUB_API_KEY", "https://ai.hackclub.com/proxy/v1"),
    "openai": ("OPENAI_API_KEY", None),
}
# Thinking counts too, so this is far more than what is said. The prompt keeps answers short.
MAX_REPLY_TOKENS, MAX_DEEP_TOKENS = 2000, 6000
# Someone is waiting for the first word. Models think at "medium" when nobody says anything.
QUICK, DEEP = "low", "medium"
SEARCH_SECONDS, RESEARCH_SECONDS, DEEP_SECONDS = 25.0, 90.0, 60.0
# The client's own 5 seconds are over before someone finished their question.
KEEP_OPEN_SECONDS = 60.0
ESPEAK = "espeak-ng"
GTTS_ACCENTS = ("com", "co.uk", "com.au", "ca", "co.in", "ie", "co.za")
# The feelings of the eyes, in words that ElevenLabs acts out and does not read aloud.
FEELINGS = {
    **{name: name for name in ("happy", "excited", "curious", "confused", "surprised", "sad")},
    **{name: name for name in ("sleepy", "proud", "determined")},
    **{"love": "warmly", "grumpy": "annoyed", "silly": "playfully", "laughing": "laughs"},
    **{"wink": "mischievously", "shy": "nervous"},
}
VOICE_STYLE = "Speak like a sharp, warm friend: natural, relaxed, a hint of a smile, never salesy."
# Whisper models invent these for noise without speech.
_INVENTED = re.compile(r"(thanks|thank you) for watching|subscribe|subtitles by|^\W*$", re.I)


class AI(Protocol):
    """What a conversation needs; tests and the simulator have their own versions."""

    def transcribe(self, wav: bytes) -> str: ...
    def stream(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        *,
        deep: bool = False,
    ) -> Iterator[str | ToolCall]: ...
    def speak(self, text: str, voice: str = "", rate: float = 1.0, feeling: str = "") -> Clip: ...
    def prewarm(self) -> None: ...
    def has_chat_key(self) -> bool: ...
    def has_key(self) -> bool: ...
    def unblock(self) -> None: ...
    def can_search(self) -> bool: ...
    def can_think(self) -> bool: ...
    def search(
        self, question: str, instructions: str, *, deep: bool = False
    ) -> tuple[str, list[list[str]]]: ...

    account: Account
    gpt: ChatGPT
    plan_full: bool  # ChatGPT said that the limit is reached
    refused: bool  # the login of the chosen model does not work any more
    brain: Callable[[], str]
    limit: Callable[[], float]
    gpt_model: Callable[[], str]
    thinking: Callable[[], str]


def speech_model(provider: str, voice: str) -> str:
    """The model that knows this voice. Only the low-cost one has names like "af_heart"."""
    if provider == "openrouter" and "_" in voice:
        return config.LOW_COST_TTS_MODEL
    return config.DEFAULT_TTS_MODELS.get(provider, "")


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
        account: Account | None = None,
        gpt: ChatGPT | None = None,
    ):
        self.account = account or Account()
        self.gpt = gpt or ChatGPT()
        self.google = GoogleSpeech()
        self.refused = self.plan_full = False
        self.gpt_model: Callable[[], str] = lambda: ""
        self.thinking: Callable[[], str] = lambda: "auto"
        self._no_effort: set[str] = set()  # models that do not want to hear how hard to think
        self.brain: Callable[[], str] = lambda: config.BRAIN
        self.limit: Callable[[], float] = lambda: config.MONTHLY_LIMIT
        self._monotonic = monotonic
        self._sleep = sleep
        self._on_error = on_error
        self._clients: dict[tuple[str, str], Any] = {}
        self._lock = threading.Lock()
        self._blocked: dict[tuple[str, str], tuple[float, ServiceError]] = {}

    # --- Choosing a provider ---

    def order(self, service: str) -> list[str]:
        if service == "llm":
            # Only ChatGPT, also when its limit is reached: what is next can cost money.
            if self.brain() == config.CHATGPT and config.LLM_PROVIDER != "mock":
                return [config.CHATGPT]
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
        return self.gpt.connected if self.brain() == config.CHATGPT else self.has_key()

    def has_key(self) -> bool:
        """Is there another brain than ChatGPT?"""
        return any(has_key(name) for name in (config.LLM_PROVIDER, *ENDPOINTS))

    def _costs_money(self, service: str) -> bool:
        return service != "llm" or bool(config.CHAT_MODEL) or self.brain() != "free"

    def _within_limit(self, service: str, names: list[str]) -> list[str]:
        """Without OpenRouter, when this month's money is used up."""
        if "openrouter" not in names or not self._costs_money(service):
            return names
        if not self.account.over(self.limit()):
            return names
        rest = [name for name in names if name != "openrouter"]
        if not rest or (service == "llm" and config.LLM_PROVIDER == "openrouter"):
            raise ServiceError(errors.LIMIT, service)
        return rest

    def _block(self, service: str, provider: str, error: ServiceError) -> None:
        seconds = max(errors.COOLDOWN.get(error.kind, 0.0), error.retry_after)
        if seconds:
            self._blocked[(service, provider)] = (self._monotonic() + seconds, error)

    def unblock(self) -> None:
        """Forget earlier failures, for example after the internet came back."""
        self.refused = self.plan_full = False
        self._blocked.clear()

    def _available(self, service: str) -> list[str]:
        """Skip blocked providers. When all are blocked, report why at once."""
        names = self.order(service)
        if not names:
            raise ServiceError(errors.NO_KEY, service)
        names = self._within_limit(service, names)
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
        if service == "llm" and provider in (config.LLM_PROVIDER, config.CHATGPT):
            self.refused = self.refused or error.kind == errors.AUTH
            self.plan_full = error.kind == errors.PLAN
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
        if provider == config.CHATGPT:
            key, base_url = self.gpt.token(), config.CHATGPT_URL
        else:
            key_name, base_url = ENDPOINTS[provider]
            if provider == "openrouter" and base_url is None:
                base_url = f"{config.OPENROUTER_URL}/api/v1"
            key = getattr(config, key_name)
        with self._lock:
            if provider == config.CHATGPT:  # a new key every hour
                for old in [k for k in self._clients if k[0] == provider and k[1] != key]:
                    del self._clients[old]
            if (provider, key) not in self._clients:
                from openai import DefaultHttpxClient, OpenAI

                # Limits lives in httpx or in httpx2, depending on the version of openai.
                limits = sys.modules[DefaultHttpxClient.__mro__[1].__module__].Limits
                # max_retries=0: _call retries. Stacking the SDK's own retries on top
                # would triple the wait when a provider is down.
                self._clients[(provider, key)] = OpenAI(
                    api_key=key,
                    base_url=base_url,
                    max_retries=0,
                    http_client=DefaultHttpxClient(
                        limits=limits(keepalive_expiry=KEEP_OPEN_SECONDS)
                    ),
                )
            return self._clients[(provider, key)].with_options(timeout=timeout)

    def prewarm(self) -> None:
        """Open the connections for the next question while the owner is still talking."""

        def open_one(service: str, provider: str) -> None:
            try:
                if service == "stt" and provider == "free":
                    self.google.warm()
                elif provider in ENDPOINTS or provider == config.CHATGPT:
                    self._client(provider, 5.0).get("/", cast_to=object)
            except Exception:
                pass  # any answer, even "not found", leaves an open connection

        # All at once. Two for the same provider are two connections, and that is right:
        # the first sentence is already spoken while the rest is still being written.
        work = [
            threading.Thread(target=open_one, args=(service, provider), daemon=True)
            for service in ("stt", "llm", "tts")
            for provider in self.order(service)[:1]
        ]
        for thread in work:
            thread.start()
        for thread in work:
            thread.join()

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
        return self.google.recognise(wav)

    # --- Language model ---

    def can_think(self) -> bool:
        """Is there a smarter model, or more thinking, for a hard question?

        Never with the free brain: a hard question must not start to cost money.
        """
        if self.brain() == config.CHATGPT:
            return self.gpt.connected
        return (
            self.order("llm")[:1] == ["openrouter"]
            and self.brain() != "free"
            and not config.CHAT_MODEL
            and not self.account.over(self.limit())
        )

    def stream(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        *,
        deep: bool = False,
    ) -> Iterator[str | ToolCall]:
        """Yield the reply in pieces. Falls back only while nothing was said yet.

        A ``ToolCall`` comes last, when the model wants to look something up first.
        """
        first: ServiceError | None = None
        for provider in self._available("llm"):
            for number in range(config.RETRY_ATTEMPTS):
                started = False
                try:
                    for piece in self._stream(provider, messages, tools, deep):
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

    def _model(self, provider: str, deep: bool = False) -> str:
        if provider == config.LLM_PROVIDER and config.CHAT_MODEL:
            return config.CHAT_MODEL
        if provider == "openrouter":
            brain = "smart" if deep and self.brain() != "free" else self.brain()
            return config.BRAINS.get(brain, config.BRAINS["free"])
        return config.DEFAULT_CHAT_MODELS[provider]

    def _effort(self, provider: str, effort: str) -> dict[str, Any]:
        """Only for the models that Yamper chose itself; others may not know it."""
        if provider != "openrouter" or config.CHAT_MODEL or self.brain() == "free":
            return {}
        return {"extra_body": {"reasoning": {"effort": effort}}}

    def _stream(
        self,
        provider: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None,
        deep: bool,
    ) -> Iterator[str | ToolCall]:
        effort, seconds = (DEEP, DEEP_SECONDS) if deep else (QUICK, config.LLM_TIMEOUT)
        if provider == "mock":
            yield f"[happy] You said: {messages[-1]['content']}"
            return
        if provider == config.CHATGPT:
            body = responses.request(messages, tools)
            yield from responses.read(self._ask_chatgpt(body, seconds, effort, quick=not deep))
            self.gpt.count()
            self.plan_full = False
            return
        # Current OpenAI models reject max_tokens; the other providers document it.
        limit = "max_completion_tokens" if provider == "openai" else "max_tokens"
        options: dict[str, Any] = {limit: MAX_DEEP_TOKENS if deep else MAX_REPLY_TOKENS}
        options |= self._effort(provider, effort)
        if tools:
            options["tools"] = tools
        stream = self._client(provider, seconds).chat.completions.create(
            model=self._model(provider, deep), messages=messages, stream=True, **options
        )
        calls: dict[int, list[str]] = {}
        try:
            for chunk in stream:
                choices = getattr(chunk, "choices", None)
                delta = choices[0].delta if choices else None
                piece = getattr(delta, "content", None)
                if piece:
                    yield piece
                for part in getattr(delta, "tool_calls", None) or []:
                    call = calls.setdefault(part.index, ["", "", ""])
                    call[0] = part.id or call[0]
                    if part.function:
                        call[1] += part.function.name or ""
                        call[2] += part.function.arguments or ""
        finally:
            stream.close()
        for number, name, arguments in calls.values():
            try:
                values = json.loads(arguments or "{}")
            except ValueError:
                values = {}
            yield ToolCall(number, name, values if isinstance(values, dict) else {})

    def _ask_chatgpt(
        self, body: dict[str, Any], timeout: float, wanted: str, *, quick: bool = False
    ) -> Any:
        """Start an answer. Logs in again once, and leaves out what the model does not know."""
        body = {**body, "model": self.gpt.model(self.gpt_model(), quick=quick)}
        renewed = False
        while True:
            effort = {} if body["model"] in self._no_effort else {"reasoning": {"effort": wanted}}
            try:
                return self._client(config.CHATGPT, timeout).responses.create(**body, **effort)
            except Exception as exc:
                status, about = getattr(exc, "status_code", None), getattr(exc, "param", None)
                if status == 400 and effort and str(about).startswith("reasoning"):
                    self._no_effort.add(body["model"])
                elif status == 401 and not renewed:
                    renewed = bool(self.gpt.token(fresh=True))
                else:
                    raise responses.translate(exc) from None

    # --- The web ---

    def can_search(self) -> bool:
        """With ChatGPT, or through OpenRouter when the brain may cost money."""
        if self.brain() == config.CHATGPT:
            return self.gpt.connected
        return (
            "openrouter" in self.order("llm")
            and self.brain() != "free"
            and not self.account.over(self.limit())
        )

    def search(
        self, question: str, instructions: str, *, deep: bool = False
    ) -> tuple[str, list[list[str]]]:
        """Ask the web. Returns the answer and its sources as (title, address)."""
        seconds = RESEARCH_SECONDS if deep else SEARCH_SECONDS
        effort = DEEP if deep and self.thinking() != "quick" else QUICK
        if self.brain() == config.CHATGPT:
            return self._search_chatgpt(question, instructions, seconds, deep, effort)
        parameters = {
            "engine": "parallel",
            "mode": "advanced" if deep else "fast",
            "max_uses": 6 if deep else 2,
            "max_results": 6 if deep else 5,
        }
        client = self._client("openrouter", seconds)
        try:
            answer = client.chat.completions.create(
                model=self._model("openrouter", deep and self.thinking() == "deep"),
                messages=[
                    {"role": "system", "content": instructions},
                    {"role": "user", "content": question},
                ],
                tools=[{"type": "openrouter:web_search", "parameters": parameters}],
                max_tokens=MAX_DEEP_TOKENS if deep else MAX_REPLY_TOKENS,
                **self._effort("openrouter", effort),
            )
        except Exception as exc:
            raise classify(exc, "search") from exc
        message = answer.choices[0].message
        text = (message.content or "").strip()
        if not text:
            raise ServiceError(errors.EMPTY, "search")
        sources: dict[str, str] = {}
        for note in getattr(message, "annotations", None) or []:
            cited = getattr(note, "url_citation", None)
            address = str(getattr(cited, "url", "") or "")
            if address.startswith("https://"):
                sources.setdefault(address[:500], str(getattr(cited, "title", "") or address)[:160])
        return text, [[title, address] for address, title in sources.items()]

    def _search_chatgpt(
        self, question: str, instructions: str, seconds: float, deep: bool, effort: str
    ) -> tuple[str, list[list[str]]]:
        asked = [
            {"role": "system", "content": instructions},
            {"role": "user", "content": question},
        ]
        body = responses.request(asked, None)
        body["tools"] = [{"type": "web_search", "search_context_size": "high" if deep else "low"}]
        sources: dict[str, str] = {}
        try:
            pieces = responses.read(self._ask_chatgpt(body, seconds, effort), sources)
            text = "".join(piece for piece in pieces if isinstance(piece, str)).strip()
        except Exception as exc:
            raise responses.translate(exc) from exc
        self.gpt.count()
        if not text:
            raise ServiceError(errors.EMPTY, "search")
        return text, [[title, address] for address, title in sources.items()]

    # --- Text to speech ---

    def speak(self, text: str, voice: str = "", rate: float = 1.0, feeling: str = "") -> Clip:
        def attempt(provider: str) -> Clip:
            clip = self._speak(provider, text, voice, rate, feeling)
            clip.stand_in = provider != config.TTS_PROVIDER
            return clip

        return self._call("tts", attempt)

    def _speak(self, provider: str, text: str, voice: str, rate: float, feeling: str = "") -> Clip:
        selected = provider == config.TTS_PROVIDER
        voice = voice if selected else ""
        if provider == "mock":
            from .sounds import render

            return render("listen")
        if provider == "espeak":
            return self.speak_offline(text, rate)
        if provider == "free":
            from gtts import gTTS

            buffer = io.BytesIO()
            accent = voice if voice in GTTS_ACCENTS else "com"
            gTTS(text, lang="en", tld=accent, timeout=config.TTS_TIMEOUT).write_to_fp(buffer)
            return self._decoded(buffer.getvalue(), tempo=rate)

        model = (config.TTS_MODEL if selected else "") or speech_model(provider, voice)
        options: dict[str, Any] = {}
        tempo = 1.0
        if model.startswith("elevenlabs/"):
            tempo = rate  # it refuses a speed, so that happens here
            if feeling in FEELINGS:
                text = f"[{FEELINGS[feeling]}] {text}"
        elif abs(rate - 1.0) > 0.01:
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
        return self._decoded(response.content, raw_rate=config.TTS_PCM_RATE, tempo=tempo)

    @staticmethod
    def _decoded(audio: bytes, **options: Any) -> Clip:
        if not audio:
            raise ServiceError(errors.EMPTY, "tts")
        # Some providers answer MP3 whatever was asked for.
        if audio[:3] == b"ID3" or (audio[0] == 0xFF and audio[1] & 0xE6 == 0xE2):
            options.pop("raw_rate", None)
        return decode(audio, timeout=config.PLAYBACK_TIMEOUT, **options)

    @staticmethod
    def speak_offline(text: str, rate: float = 1.0) -> Clip:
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
