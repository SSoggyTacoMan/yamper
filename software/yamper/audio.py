"""Audio pipeline: AI providers plus thin wrappers over hardware interfaces."""

import io
import re
import time
import wave

import numpy as np

from . import config
from .hardware import PlaybackResult, create_microphone, create_speaker
from .resilience import with_retry

try:
    import sounddevice as sd  # noqa: F401
    has_sd = True
except Exception:
    has_sd = False

try:
    from openai import OpenAI
    has_openai = True
except ImportError:
    has_openai = False
    print("openai package missing")

_microphone = None
_speaker = None


def set_hardware(microphone=None, speaker=None):
    """Override the default microphone/speaker adapters (used by simulation)."""
    global _microphone, _speaker
    if microphone is not None:
        _microphone = microphone
    if speaker is not None:
        _speaker = speaker


def get_microphone():
    global _microphone
    if _microphone is None:
        _microphone = create_microphone("real")
    return _microphone


def get_speaker():
    global _speaker
    if _speaker is None:
        _speaker = create_speaker("real")
    return _speaker


def record_while_pressed(is_pressed_fn, max_seconds=None):
    return get_microphone().record_while_pressed(is_pressed_fn, max_seconds)


def record_seconds(duration=3.0):
    return get_microphone().record_seconds(duration)


def save_wav(wav_bytes, path):
    try:
        with open(path, "wb") as f:
            f.write(wav_bytes)
    except Exception as e:
        print("failed to save wav:", e)


def play_wav_bytes(wav_bytes):
    return get_speaker().play_wav_bytes(wav_bytes)


def play_mp3_bytes(mp3_bytes):
    return get_speaker().play_mp3_bytes(mp3_bytes)


def play_audio(audio_bytes):
    return get_speaker().play_audio(audio_bytes)


def play_audio_timed(audio_bytes):
    speaker = get_speaker()
    if hasattr(speaker, "play_audio_timed"):
        return speaker.play_audio_timed(audio_bytes)
    start = time.perf_counter()
    ok = speaker.play_audio(audio_bytes)
    return PlaybackResult(ok=ok, decode_ms=0.0, play_ms=(time.perf_counter() - start) * 1000.0)


def play_tone(frequency=440.0, duration=2.0, volume=0.5):
    return get_speaker().play_tone(frequency, duration, volume)


def _valid_key(value):
    return bool(value) and not config.is_placeholder_secret(value)


def _get_client():
    if not has_openai:
        return None
    if config.LLM_PROVIDER == "openrouter" and _valid_key(config.OPENROUTER_API_KEY):
        return OpenAI(
            api_key=config.OPENROUTER_API_KEY,
            base_url="https://openrouter.ai/api/v1",
            timeout=config.LLM_TIMEOUT,
        )
    if config.LLM_PROVIDER == "hackclub" and _valid_key(config.HACKCLUB_API_KEY):
        return OpenAI(
            api_key=config.HACKCLUB_API_KEY,
            base_url="https://ai.hackclub.com/proxy/v1",
            timeout=config.LLM_TIMEOUT,
        )
    if config.LLM_PROVIDER == "openai" and _valid_key(config.OPENAI_API_KEY):
        return OpenAI(api_key=config.OPENAI_API_KEY, timeout=config.LLM_TIMEOUT)

    # Fallback for local/dev use when the selected provider key is absent.
    if _valid_key(config.OPENROUTER_API_KEY):
        return OpenAI(
            api_key=config.OPENROUTER_API_KEY,
            base_url="https://openrouter.ai/api/v1",
            timeout=config.LLM_TIMEOUT,
        )
    if _valid_key(config.HACKCLUB_API_KEY):
        return OpenAI(
            api_key=config.HACKCLUB_API_KEY,
            base_url="https://ai.hackclub.com/proxy/v1",
            timeout=config.LLM_TIMEOUT,
        )
    if _valid_key(config.OPENAI_API_KEY):
        return OpenAI(api_key=config.OPENAI_API_KEY, timeout=config.LLM_TIMEOUT)
    return None


def _get_audio_client(timeout=None):
    if not has_openai or not _valid_key(config.OPENAI_API_KEY):
        return None
    return OpenAI(
        api_key=config.OPENAI_API_KEY,
        timeout=config.STT_TIMEOUT if timeout is None else timeout,
    )


def _is_google_auth_error(exc):
    text = str(exc)
    return "Forbidden" in text or "Unauthorized" in text


def _transcribe_free(wav_bytes):
    try:
        import speech_recognition as sr
    except ImportError:
        print("free transcribe failed: speech_recognition module not found")
        return None

    try:
        recognizer = sr.Recognizer()
        recognizer.operation_timeout = config.STT_TIMEOUT
        with sr.AudioFile(io.BytesIO(wav_bytes)) as source:
            audio = recognizer.record(source)
        key = config.GOOGLE_API_KEY if _valid_key(config.GOOGLE_API_KEY) else None

        def recognize_once(key_arg):
            def operation():
                return recognizer.recognize_google(audio, key=key_arg)  # type: ignore

            def should_retry(exc):
                if isinstance(exc, sr.UnknownValueError):
                    return False
                if key_arg and _is_google_auth_error(exc):
                    return False
                return True

            return with_retry(
                operation,
                attempts=config.RETRY_ATTEMPTS,
                backoff=config.RETRY_BACKOFF,
                should_retry=should_retry,
            )

        try:
            return recognize_once(key)
        except sr.UnknownValueError:
            print(
                "free transcribe failed: No speech detected in audio "
                "(audio might be too short or quiet)"
            )
            return None
        except Exception as e:
            if key and _is_google_auth_error(e):
                print("Google API key rejected, falling back to default free endpoint...")
                try:
                    return recognize_once(None)
                except sr.UnknownValueError:
                    print(
                        "free transcribe failed: No speech detected in audio "
                        "(audio might be too short or quiet)"
                    )
                    return None
                except Exception as fallback_exc:
                    print(
                        "free transcribe failed:",
                        type(fallback_exc).__name__,
                        str(fallback_exc),
                    )
                    return None
            print("free transcribe failed:", type(e).__name__, str(e))
            return None
    except Exception as e:
        print("free transcribe failed:", type(e).__name__, str(e))
        return None


def _transcribe_openai(wav_bytes):
    client = _get_audio_client(timeout=config.STT_TIMEOUT)
    if not client:
        return None

    def operation():
        buf = io.BytesIO(wav_bytes)
        buf.name = "audio.wav"
        res = client.audio.transcriptions.create(
            model=config.WHISPER_MODEL,
            file=buf,
            timeout=config.STT_TIMEOUT,
        )
        text = (res.text or "").strip()
        if not text:
            raise ValueError("empty transcription")
        return text

    try:
        return with_retry(
            operation,
            attempts=config.RETRY_ATTEMPTS,
            backoff=config.RETRY_BACKOFF,
        )
    except Exception as e:
        print("transcribe failed:", e)
        return None


def transcribe(wav_bytes):
    if config.STT_PROVIDER == "mock":
        return "Hello Yamper"
    if config.STT_PROVIDER == "free":
        result = _transcribe_free(wav_bytes)
        if result:
            return result
        if has_openai and _valid_key(config.OPENAI_API_KEY):
            print("free transcription failed, falling back to OpenAI...")
            return _transcribe_openai(wav_bytes)
        return None

    result = _transcribe_openai(wav_bytes)
    if result:
        return result
    print("OpenAI transcription failed, falling back to free STT...")
    return _transcribe_free(wav_bytes)


def estimate_tokens(text):
    """Cheap token estimate (about 4 characters per token)."""
    return max(1, (len(text) + 3) // 4)


def trim_history(history, max_turns=None, max_chars=None, max_tokens=None):
    """Trim conversation history by whole turns and by char/token budget.

    - max_turns: number of user/assistant pairs to keep (oldest dropped first).
    - max_chars: maximum total characters across retained message contents.
    - max_tokens: maximum estimated tokens across retained message contents.
    Oldest complete turns are dropped until all limits are satisfied.
    """
    if max_turns is None:
        max_turns = config.MAX_HISTORY
    if max_chars is None:
        max_chars = config.MAX_HISTORY_CHARS
    if max_tokens is None:
        max_tokens = config.MAX_HISTORY_TOKENS

    messages = list(history or [])
    if max_turns <= 0:
        return []
    max_messages = int(max_turns) * 2
    if len(messages) > max_messages:
        messages = messages[-max_messages:]

    def total_chars(msgs):
        return sum(len(str(m.get("content") or "")) for m in msgs)

    def total_tokens(msgs):
        return sum(
            estimate_tokens(str(m.get("content") or "")) if (m.get("content") or "") else 0
            for m in msgs
        )

    while messages and (
        total_chars(messages) > max_chars or total_tokens(messages) > max_tokens
    ):
        drop = 2 if len(messages) >= 2 else 1
        messages = messages[drop:]
    return messages


class SentenceSplitter:
    """Split streamed text deltas into sentences for early TTS starts."""

    def __init__(self):
        self.buffer = ""

    def feed(self, delta):
        self.buffer += delta or ""
        sentences = []
        while True:
            match = re.search(r"[.!?]+[\"') \]]*(?:\s+|\n+|$)", self.buffer)
            if not match:
                break
            end = match.end()
            sentence = self.buffer[:end].strip()
            self.buffer = self.buffer[end:].lstrip()
            if sentence:
                sentences.append(sentence)
        return sentences

    def flush(self):
        sentence = self.buffer.strip()
        self.buffer = ""
        return [sentence] if sentence else []


def _extract_stream_delta(chunk):
    if isinstance(chunk, dict):
        choices = chunk.get("choices") or []
        if not choices:
            return ""
        delta = choices[0].get("delta") or {}
        return delta.get("content") or ""
    choices = getattr(chunk, "choices", None) or []
    if not choices:
        return ""
    delta = getattr(choices[0], "delta", None)
    return (getattr(delta, "content", None) or "") if delta is not None else ""


def chat(user_text, history=None):
    if history is None:
        history = []
    if config.LLM_PROVIDER == "mock":
        reply = f"Mock reply: {user_text}"
        history.append({"role": "user", "content": user_text})
        history.append({"role": "assistant", "content": reply})
        return reply, trim_history(history)

    client = _get_client()
    if not client:
        return None, history

    trimmed_history = trim_history(history)
    msgs = [{"role": "system", "content": config.SYSTEM_PROMPT}] + trimmed_history + [
        {"role": "user", "content": user_text}
    ]

    def operation():
        res = client.chat.completions.create(
            model=config.CHAT_MODEL,
            messages=msgs,
            max_tokens=200,
            timeout=config.LLM_TIMEOUT,
        )  # type: ignore
        content = res.choices[0].message.content
        return content.strip() if content else ""

    try:
        reply = with_retry(
            operation,
            attempts=config.RETRY_ATTEMPTS,
            backoff=config.RETRY_BACKOFF,
        )
        history.append({"role": "user", "content": user_text})
        history.append({"role": "assistant", "content": reply})
        return reply, trim_history(history)
    except Exception as e:
        print("chat failed:", e)
        return None, history


def stream_chat(user_text, history=None):
    """Yield reply text deltas; mutate ``history`` in place when complete.

    Falls back to the non-streaming :func:`chat` when no client is available
    (which also keeps the old mocked pipeline hooks working in tests).
    """
    if history is None:
        history = []
    if config.LLM_PROVIDER == "mock":
        reply = f"Mock reply: {user_text}"
        history.append({"role": "user", "content": user_text})
        history.append({"role": "assistant", "content": reply})
        history[:] = trim_history(history)
        if reply:
            yield reply
        return

    client = _get_client()
    if not client:
        reply, new_history = chat(user_text, history)
        if reply:
            history[:] = new_history
            yield reply
        return

    trimmed_history = trim_history(history)
    msgs = [{"role": "system", "content": config.SYSTEM_PROMPT}] + trimmed_history + [
        {"role": "user", "content": user_text}
    ]
    full = ""
    attempts = max(1, int(config.RETRY_ATTEMPTS))
    for attempt in range(1, attempts + 1):
        yielded_any = False
        try:
            stream = client.chat.completions.create(
                model=config.CHAT_MODEL,
                messages=msgs,
                max_tokens=200,
                timeout=config.LLM_TIMEOUT,
                stream=True,
            )
            try:
                for chunk in stream:
                    delta = _extract_stream_delta(chunk)
                    if delta:
                        full += delta
                        yielded_any = True
                        yield delta
            finally:
                close = getattr(stream, "close", None)
                if callable(close):
                    close()
            break
        except Exception as exc:
            if yielded_any:
                print("chat stream failed:", exc)
                break
            if attempt >= attempts:
                print("chat failed:", exc)
                break
            time.sleep(config.RETRY_BACKOFF * (2 ** (attempt - 1)))

    if full:
        history.append({"role": "user", "content": user_text})
        history.append({"role": "assistant", "content": full})
        history[:] = trim_history(history)


def _mock_tts_wav(text):
    rate = config.TTS_SAMPLE_RATE
    duration = min(max(len(text) * 0.02, 0.1), 1.0)
    t = np.linspace(0, duration, int(rate * duration), endpoint=False)
    samples = (0.1 * 32767 * np.sin(2 * np.pi * 440 * t)).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(samples.tobytes())
    return buf.getvalue()


def _text_to_speech_free(text):
    try:
        from gtts import gTTS
    except ImportError:
        print("free tts failed: gtts module not found")
        return None

    def operation():
        tts = gTTS(text, lang="en", timeout=config.TTS_TIMEOUT)
        buf = io.BytesIO()
        tts.write_to_fp(buf)
        data = buf.getvalue()
        if not data:
            raise ValueError("empty speech response")
        return data

    try:
        return with_retry(
            operation,
            attempts=config.RETRY_ATTEMPTS,
            backoff=config.RETRY_BACKOFF,
        )
    except Exception as e:
        print("free tts failed:", e)
        return None


def _text_to_speech_openai(text):
    client = _get_audio_client(timeout=config.TTS_TIMEOUT)
    if not client:
        return None

    def operation():
        res = client.audio.speech.create(
            model=config.TTS_MODEL,
            voice=config.TTS_VOICE,
            input=text,
            response_format="wav",
            timeout=config.TTS_TIMEOUT,
        )
        data = res.content
        if not data:
            raise ValueError("empty speech response")
        return data

    try:
        return with_retry(
            operation,
            attempts=config.RETRY_ATTEMPTS,
            backoff=config.RETRY_BACKOFF,
        )
    except Exception as e:
        print("tts failed:", e)
        return None


def text_to_speech(text):
    if config.TTS_PROVIDER == "mock":
        return _mock_tts_wav(text)
    if config.TTS_PROVIDER == "free":
        data = _text_to_speech_free(text)
        if data:
            return data
        if has_openai and _valid_key(config.OPENAI_API_KEY):
            print("free TTS failed, falling back to OpenAI...")
            return _text_to_speech_openai(text)
        return None

    data = _text_to_speech_openai(text)
    if data:
        return data
    print("OpenAI TTS failed, falling back to free TTS...")
    return _text_to_speech_free(text)
