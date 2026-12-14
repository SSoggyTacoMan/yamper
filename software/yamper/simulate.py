"""Mock AI services for laptop simulation (no API key or network needed)."""

from __future__ import annotations

import io
import wave

import numpy as np

from . import config


def _tone_wav(text: str) -> bytes:
    rate = config.TTS_SAMPLE_RATE
    duration = min(max(len(text) * 0.02, 0.15), 1.0)
    t = np.linspace(0, duration, int(rate * duration), endpoint=False)
    samples = (0.1 * 32767 * np.sin(2 * np.pi * 440 * t)).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(samples.tobytes())
    return buf.getvalue()


class MockAI:
    """Deterministic fake STT/LLM/TTS used by ``--simulate``."""

    def transcribe(self, wav_bytes: bytes) -> str:
        return "Hello Yamper"

    def chat(self, user_text: str, history=None):
        if history is None:
            history = []
        reply = f"Simulated reply to: {user_text}"
        history = list(history)
        history.append({"role": "user", "content": user_text})
        history.append({"role": "assistant", "content": reply})
        from .audio import trim_history

        return reply, trim_history(history)

    def stream_chat(self, user_text: str, history=None):
        if history is None:
            history = []
        reply = f"Simulated reply to: {user_text}"
        if reply:
            yield reply
        history.append({"role": "user", "content": user_text})
        history.append({"role": "assistant", "content": reply})
        from .audio import trim_history

        history[:] = trim_history(history)

    def text_to_speech(self, text: str) -> bytes:
        return _tone_wav(text)
