"""Small audio helpers: decoding, loudness, silence and voice detection.

numpy is imported inside the functions because importing it takes about a second on
a Pi Zero 2 W, and the eyes should be alive before that.
"""

from __future__ import annotations

import io
import subprocess
import wave
from collections import deque
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import numpy as np

FULL_SCALE = 32767
TARGET_RMS = 0.14 * FULL_SCALE  # about -17 dBFS, comfortable for speech
PEAK_LIMIT = 0.89 * FULL_SCALE  # 1 dB of headroom, so the MAX98357A never clips
MAX_GAIN = 8.0


@dataclass
class Clip:
    """Mono 16-bit samples."""

    samples: Any
    rate: int
    stand_in: bool = False  # made by a fallback voice, so not worth keeping

    @property
    def seconds(self) -> float:
        return len(self.samples) / self.rate


def decode(audio: bytes, *, tempo: float = 1.0, raw_rate: int = 0, timeout: float = 30.0) -> Clip:
    """Decode WAV directly, raw PCM when ``raw_rate`` is given, and the rest with ffmpeg.

    ffmpeg works on pipes, so speech is never written to the SD card.
    """
    import numpy as np

    if not audio:
        raise ValueError("empty audio")
    if raw_rate and audio[:4] != b"RIFF":
        clip = Clip(np.frombuffer(audio[: len(audio) // 2 * 2], dtype="<i2"), raw_rate)
    elif audio[:4] == b"RIFF":
        clip = _decode_wav(audio)
    else:
        return _run_ffmpeg(audio, [], tempo, timeout)
    if abs(tempo - 1.0) > 0.01:
        raw = ["-f", "s16le", "-ar", str(clip.rate), "-ac", "1"]
        return _run_ffmpeg(clip.samples.tobytes(), raw, tempo, timeout)
    if not len(clip.samples):
        raise ValueError("empty audio")
    return clip


def _decode_wav(audio: bytes) -> Clip:
    import numpy as np

    with wave.open(io.BytesIO(audio), "rb") as wav:
        rate, channels, width = wav.getframerate(), wav.getnchannels(), wav.getsampwidth()
        frames = wav.readframes(wav.getnframes())
    frames = frames[: len(frames) // (width * channels) * (width * channels)]
    samples: Any
    if width == 2:
        samples = np.frombuffer(frames, dtype="<i2")
    elif width == 4:
        samples = (np.frombuffer(frames, dtype="<i4") >> 16).astype(np.int16)
    else:
        raise ValueError(f"unsupported WAV sample width: {width}")
    if channels > 1:
        samples = samples.reshape(-1, channels).mean(axis=1).astype(np.int16)
    return Clip(samples, rate)


def _run_ffmpeg(audio: bytes, input_format: list[str], tempo: float, timeout: float) -> Clip:
    import numpy as np

    rate = 24000
    filters = ["-af", f"atempo={min(max(tempo, 0.5), 2.0):.2f}"] if abs(tempo - 1.0) > 0.01 else []
    try:
        result = subprocess.run(
            ["ffmpeg", "-v", "error", "-nostdin", *input_format, "-i", "pipe:0", *filters]
            + ["-f", "s16le", "-ar", str(rate), "-ac", "1", "pipe:1"],
            input=audio,
            capture_output=True,
            check=True,
            timeout=timeout,
        )
    except subprocess.CalledProcessError as exc:
        raise ValueError("ffmpeg could not read the audio") from exc
    if not result.stdout:
        raise ValueError("empty audio")
    return Clip(np.frombuffer(result.stdout, dtype="<i2"), rate)


def encode_wav(samples: Any, rate: int) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(samples.tobytes())
    return buffer.getvalue()


def normalise(clip: Clip) -> Clip:
    """Bring every voice and provider to the same loudness without clipping."""
    import numpy as np

    data = clip.samples.astype(np.float32)
    peak = float(np.abs(data).max(initial=0.0))
    if peak < 1.0:
        return clip
    active = data[np.abs(data) > peak * 0.05]
    rms = float(np.sqrt(np.mean(active**2)))
    gain = min(TARGET_RMS / rms, PEAK_LIMIT / peak, MAX_GAIN)
    return Clip((data * gain).astype(np.int16), clip.rate, clip.stand_in)


def volume_gain(percent: int) -> float:
    """Loudness is heard roughly logarithmically; squaring makes the steps feel even."""
    return (min(max(percent, 0), 100) / 100.0) ** 2


def level(chunk: Any) -> float:
    """RMS without the constant offset that the INMP441 adds."""
    import numpy as np

    if not len(chunk):
        return 0.0
    data = np.asarray(chunk, dtype=np.float32).reshape(-1)
    return float(np.sqrt(np.mean((data - data.mean()) ** 2)))


def trim_silence(samples: np.ndarray, rate: int, threshold: float) -> np.ndarray:
    """Cut quiet parts from both ends, keeping 0.2 seconds of room around the speech."""
    step = rate // 20
    loud = [i for i in range(0, len(samples), step) if level(samples[i : i + step]) > threshold]
    if not loud:
        return samples
    margin = rate // 5
    return samples[max(loud[0] - margin, 0) : loud[-1] + step + margin]


WAITING, SPEECH, DONE, SILENT = "waiting", "speech", "done", "silent"


class VoiceDetector:
    """Decide from the loudness of short chunks when someone starts and stops talking.

    The background level is the quietest chunk of the last two seconds: speech has
    pauses between syllables, a fan or a fridge has not. So steady noise is not
    mistaken for speech that never ends.
    """

    def __init__(
        self,
        *,
        threshold: float,
        silence_seconds: float,
        wait_seconds: float,
        chunk_seconds: float = 0.1,
    ):
        self.threshold = threshold
        self.state = WAITING
        self.speech_seconds = 0.0
        self._chunk = chunk_seconds
        self._silence_limit = silence_seconds
        self._wait_limit = wait_seconds
        self._elapsed = 0.0
        self._quiet = 0.0
        self._loud_in_a_row = 0
        self._recent: deque[float] = deque(maxlen=max(int(2.0 / chunk_seconds), 1))

    @property
    def heard_speech(self) -> bool:
        return self.state in (SPEECH, DONE)

    def feed(self, chunk: Any) -> str:
        if self.state in (DONE, SILENT):
            return self.state
        loudness = level(chunk)
        self._recent.append(loudness)
        self._elapsed += self._chunk
        background = min(self._recent)
        if self.state == WAITING:
            settled = len(self._recent) >= 5
            loud = loudness > self.threshold and (not settled or loudness > background * 2.5)
            self._loud_in_a_row = self._loud_in_a_row + 1 if loud else 0
            if self._loud_in_a_row >= 2:
                self.state = SPEECH
                self.speech_seconds = 2 * self._chunk
            elif self._elapsed >= self._wait_limit:
                self.state = SILENT
            return self.state

        if loudness > max(self.threshold * 0.6, background * 1.8):
            self.speech_seconds += self._chunk
            self._quiet = 0.0
        else:
            self._quiet += self._chunk
            if self._quiet >= self._silence_limit - 1e-6:
                self.state = DONE
        return self.state
