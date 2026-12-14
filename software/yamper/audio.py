import io
import os
import subprocess
import sys
import tempfile
import wave

import numpy as np

from . import config
from .resilience import with_retry

try:
    import sounddevice as sd
    has_sd = True
except Exception as e:
    has_sd = False
    print("sounddevice not available:", e)

try:
    from openai import OpenAI
    has_openai = True
except ImportError:
    has_openai = False
    print("openai package missing")


def _valid_key(value):
    return bool(value) and not config.is_placeholder_secret(value)


def record_while_pressed(is_pressed_fn, max_seconds=None):
    if max_seconds is None:
        max_seconds = float(config.MAX_RECORD_SECONDS)

    if not has_sd:
        print("can't record, no sounddevice")
        return None

    rate = config.MIC_SAMPLE_RATE
    channels = config.MIC_CHANNELS
    chunk_frames = int(rate * 0.1)
    frames = []
    total_frames = 0
    max_frames = int(rate * max_seconds)

    print("started recording...")
    stream = None
    try:
        stream = sd.InputStream(
            samplerate=rate,
            channels=channels,
            dtype=config.MIC_DTYPE,
            blocksize=chunk_frames,
            device=config.MIC_DEVICE_INDEX,
        )
        stream.start()

        while total_frames < max_frames:
            data, _ = stream.read(chunk_frames)
            frames.append(data.copy())
            total_frames += len(data)
            if not is_pressed_fn():
                break

        stream.stop()
        stream.close()
        stream = None
    except Exception as e:
        print("recording failed:", e)
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass
        return None

    if not frames:
        print("no audio captured")
        return None

    audio_data = np.concatenate(frames)
    print(f"done recording: {len(audio_data) / rate:.1f}s")

    # save to wav buffer
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(audio_data.tobytes())
    buf.seek(0)
    return buf.read()


def record_seconds(duration=3.0):
    if not has_sd:
        return None
    rate = config.MIC_SAMPLE_RATE
    print(f"recording for {duration}s...")
    try:
        data = sd.rec(
            int(rate * duration),
            samplerate=rate,
            channels=config.MIC_CHANNELS,
            dtype=config.MIC_DTYPE,
            device=config.MIC_DEVICE_INDEX,
        )
        sd.wait()

        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(config.MIC_CHANNELS)
            wf.setsampwidth(2)
            wf.setframerate(rate)
            wf.writeframes(data.tobytes())
        buf.seek(0)
        return buf.read()
    except Exception as e:
        print("fixed record failed:", e)
        return None


def save_wav(wav_bytes, path):
    try:
        with open(path, "wb") as f:
            f.write(wav_bytes)
    except Exception as e:
        print("failed to save wav:", e)


def play_wav_bytes(wav_bytes):
    if not has_sd:
        return False
    try:
        buf = io.BytesIO(wav_bytes)
        with wave.open(buf, "rb") as wf:
            rate = wf.getframerate()
            channels = wf.getnchannels()
            frames = wf.readframes(wf.getnframes())
            dtype = "int16" if wf.getsampwidth() == 2 else "int32"

        data = np.frombuffer(frames, dtype=dtype)
        if channels > 1:
            data = data.reshape(-1, channels)

        sd.play(data, samplerate=rate, device=config.SPEAKER_DEVICE_INDEX)
        sd.wait()
        return True
    except Exception as e:
        print("wav play failed:", e)
        return False


def play_mp3_bytes(mp3_bytes):
    if not has_sd:
        return False

    if sys.platform == "darwin":
        tmp_mp3_name = None
        try:
            with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tmp_mp3:
                tmp_mp3.write(mp3_bytes)
                tmp_mp3_name = tmp_mp3.name
            subprocess.run(
                ["afplay", tmp_mp3_name],
                check=True,
                timeout=config.PLAYBACK_TIMEOUT,
            )
            return True
        except Exception:
            pass
        finally:
            if tmp_mp3_name and os.path.exists(tmp_mp3_name):
                os.unlink(tmp_mp3_name)

    try:
        from pydub import AudioSegment
        seg = AudioSegment.from_mp3(io.BytesIO(mp3_bytes))
        seg = seg.set_channels(1).set_frame_rate(config.TTS_SAMPLE_RATE)
        raw = np.array(seg.get_array_of_samples(), dtype=np.int16)
        sd.play(raw, samplerate=config.TTS_SAMPLE_RATE, device=config.SPEAKER_DEVICE_INDEX)
        sd.wait()
        return True
    except ImportError:
        pass
    except Exception as e:
        print("pydub failed:", e)

    print("falling back to OS player / ffmpeg for mp3")
    tmp_mp3_name = None
    tmp_wav_name = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tmp_mp3:
            tmp_mp3.write(mp3_bytes)
            tmp_mp3_name = tmp_mp3.name

        tmp_wav_name = tmp_mp3_name.replace(".mp3", ".wav")
        subprocess.run(
            [
                "ffmpeg", "-y", "-i", tmp_mp3_name,
                "-ar", str(config.TTS_SAMPLE_RATE), "-ac", "1", "-f", "wav", tmp_wav_name,
            ],
            capture_output=True,
            check=True,
            timeout=config.PLAYBACK_TIMEOUT,
        )

        with open(tmp_wav_name, "rb") as f:
            wav_data = f.read()
        return play_wav_bytes(wav_data)
    except Exception as e:
        print("ffmpeg fallback failed:", e)
        return False
    finally:
        if tmp_mp3_name and os.path.exists(tmp_mp3_name):
            os.unlink(tmp_mp3_name)
        if tmp_wav_name and os.path.exists(tmp_wav_name):
            os.unlink(tmp_wav_name)


def play_tone(frequency=440.0, duration=2.0, volume=0.5):
    if not has_sd:
        return False
    rate = config.TTS_SAMPLE_RATE
    try:
        t = np.linspace(0, duration, int(rate * duration), endpoint=False)
        tone = (volume * 32767 * np.sin(2 * np.pi * frequency * t)).astype(np.int16)
        sd.play(tone, samplerate=rate, device=config.SPEAKER_DEVICE_INDEX)
        sd.wait()
        return True
    except Exception as e:
        print("tone play failed:", e)
        return False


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


def chat(user_text, history=None):
    if history is None:
        history = []
    if config.LLM_PROVIDER == "mock":
        reply = f"Mock reply: {user_text}"
        history.append({"role": "user", "content": user_text})
        history.append({"role": "assistant", "content": reply})
        if len(history) > config.MAX_HISTORY * 2:
            history = history[-(config.MAX_HISTORY * 2):]
        return reply, history

    client = _get_client()
    if not client:
        return None, history

    msgs = [{"role": "system", "content": config.SYSTEM_PROMPT}] + history + [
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
        if len(history) > config.MAX_HISTORY * 2:
            history = history[-(config.MAX_HISTORY * 2):]
        return reply, history
    except Exception as e:
        print("chat failed:", e)
        return None, history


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
