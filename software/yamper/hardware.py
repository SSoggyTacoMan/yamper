"""Small hardware interfaces with real and fake implementations.

The rest of Yamper talks only to these interfaces (Display, ButtonInput, Led,
Microphone, Speaker), so the same pipeline runs on a Pi, a laptop simulation,
and in pytest without touching GPIO, I2C, sounddevice, or the network.
"""

from __future__ import annotations

import io
import os
import select
import subprocess
import sys
import tempfile
import time
import wave
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

from . import config


class Display(Protocol):
    def display(self, image: Any) -> None: ...
    def hide(self) -> None: ...
    def show(self) -> None: ...


class ButtonInput(Protocol):
    def is_pressed(self) -> bool: ...
    def wait_for_press(self, timeout: float | None = None) -> bool: ...
    def cleanup(self) -> None: ...


class Led(Protocol):
    def set(self, on: bool) -> None: ...
    def cleanup(self) -> None: ...


class Microphone(Protocol):
    def record_while_pressed(
        self, is_pressed_fn: Callable[[], bool], max_seconds: float | None = None
    ) -> bytes | None: ...
    def record_seconds(self, duration: float = 3.0) -> bytes | None: ...


@dataclass
class PlaybackResult:
    ok: bool
    decode_ms: float = 0.0
    play_ms: float = 0.0


class Speaker(Protocol):
    def play_wav_bytes(self, wav_bytes: bytes) -> bool: ...
    def play_mp3_bytes(self, mp3_bytes: bytes) -> bool: ...
    def play_audio(self, audio_bytes: bytes) -> bool: ...
    def play_audio_timed(self, audio_bytes: bytes) -> PlaybackResult: ...
    def play_tone(
        self, frequency: float = 440.0, duration: float = 2.0, volume: float = 0.5
    ) -> bool: ...


# ---------------------------------------------------------------------------
# Fake implementations (tests, simulation fallback, no hardware)
# ---------------------------------------------------------------------------


class FakeDisplay:
    def __init__(self, width: int | None = None, height: int | None = None):
        self.width = config.OLED_WIDTH if width is None else width
        self.height = config.OLED_HEIGHT if height is None else height
        self.images: list[Any] = []
        self.hidden = False
        self.shown = True
        self.display_calls = 0

    def display(self, img: Any) -> None:
        self.display_calls += 1
        try:
            self.images.append(img.copy())
        except Exception:
            self.images.append(img)

    @property
    def last_image(self) -> Any:
        return self.images[-1] if self.images else None

    def hide(self) -> None:
        self.hidden = True
        self.shown = False

    def show(self) -> None:
        self.shown = True
        self.hidden = False


class FakeButton:
    def __init__(self, pressed: bool = False):
        self.pressed = pressed
        self.wait_results: list[bool] = []
        self.wait_calls: list[float | None] = []
        self.cleaned = False

    def queue_press(self, result: bool = True) -> None:
        self.wait_results.append(result)

    def is_pressed(self) -> bool:
        return self.pressed

    def wait_for_press(self, timeout: float | None = None) -> bool:
        self.wait_calls.append(timeout)
        if self.wait_results:
            return self.wait_results.pop(0)
        return False

    def cleanup(self) -> None:
        self.cleaned = True


class FakeLed:
    def __init__(self, on: bool = False):
        self.on = bool(on)
        self.history: list[bool] = []
        self.cleaned = False

    @property
    def is_on(self) -> bool:
        return self.on

    def set(self, on: bool) -> None:
        self.on = bool(on)
        self.history.append(self.on)

    def cleanup(self) -> None:
        self.set(False)
        self.cleaned = True


class TerminalLed(FakeLed):
    """Simulation LED that prints only state changes."""

    def __init__(self, stream=None):
        super().__init__(on=False)
        self._stream = stream or sys.stderr
        self._printed: bool | None = None

    def set(self, on: bool) -> None:
        super().set(on)
        if self._printed != self.on:
            self._printed = self.on
            self._stream.write(f"[led] {'on' if self.on else 'off'}\n")
            self._stream.flush()


def make_silence_wav(
    duration: float = 0.1, rate: int | None = None, channels: int = 1
) -> bytes:
    rate = config.MIC_SAMPLE_RATE if rate is None else rate
    frames = int(rate * duration)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(b"\x00\x00" * frames * channels)
    return buf.getvalue()


class FakeMicrophone:
    def __init__(self, wav_bytes: bytes | None | object = ...):
        if wav_bytes is ...:
            self.wav_bytes = make_silence_wav()
        else:
            self.wav_bytes = wav_bytes
        self.record_calls: list[tuple[float | None, bool]] = []
        self.record_seconds_calls: list[float] = []

    def record_while_pressed(
        self, is_pressed_fn: Callable[[], bool], max_seconds: float | None = None
    ) -> bytes | None:
        pressed = bool(is_pressed_fn())
        self.record_calls.append((max_seconds, pressed))
        if not pressed:
            return None
        return self.wav_bytes  # type: ignore[return-value]

    def record_seconds(self, duration: float = 3.0) -> bytes | None:
        self.record_seconds_calls.append(duration)
        return self.wav_bytes  # type: ignore[return-value]


class FakeSpeaker:
    def __init__(self, fail: bool = False, decode_ms: float = 0.0, play_ms: float = 0.0):
        self.fail = fail
        self.decode_ms = decode_ms
        self.play_ms = play_ms
        self.played: list[tuple[str, Any]] = []
        self.wav_calls: list[bytes] = []
        self.mp3_calls: list[bytes] = []
        self.tone_calls: list[tuple[float, float, float]] = []
        self.audio_calls: list[bytes] = []
        self.timed_audio_calls: list[tuple[bytes, PlaybackResult]] = []

    def _result(self) -> bool:
        return not self.fail

    def play_wav_bytes(self, wav_bytes: bytes) -> bool:
        self.wav_calls.append(wav_bytes)
        self.played.append(("wav", wav_bytes))
        return self._result()

    def play_mp3_bytes(self, mp3_bytes: bytes) -> bool:
        self.mp3_calls.append(mp3_bytes)
        self.played.append(("mp3", mp3_bytes))
        return self._result()

    def play_audio(self, audio_bytes: bytes) -> bool:
        self.audio_calls.append(audio_bytes)
        kind = "wav" if audio_bytes[:4] == b"RIFF" else "mp3"
        self.played.append((kind, audio_bytes))
        return self._result()

    def play_audio_timed(self, audio_bytes: bytes) -> PlaybackResult:
        ok = self.play_audio(audio_bytes)
        result = PlaybackResult(ok=ok, decode_ms=self.decode_ms, play_ms=self.play_ms)
        self.timed_audio_calls.append((audio_bytes, result))
        return result

    def play_tone(
        self, frequency: float = 440.0, duration: float = 2.0, volume: float = 0.5
    ) -> bool:
        call = (frequency, duration, volume)
        self.tone_calls.append(call)
        self.played.append(("tone", call))
        return self._result()


# ---------------------------------------------------------------------------
# Terminal eyes + keyboard simulation
# ---------------------------------------------------------------------------

_GLYPHS = {
    (False, False): " ",
    (True, False): "▀",
    (False, True): "▄",
    (True, True): "█",
}


class TerminalEyeRenderer:
    """Renders both eyes side by side in a terminal using half blocks."""

    def __init__(self, stream=None, width: int = 32, height: int = 16):
        self.stream = stream or sys.stdout
        self.width = width
        self.height = height
        self.images: dict[str, Any] = {}
        self.last_output: str | None = None

    def _render_one(self, image: Any) -> list[str]:
        from PIL import Image

        resized = image.convert("1").resize((self.width, self.height))
        pixels = resized.load()
        lines: list[str] = []
        for y in range(0, self.height, 2):
            chars = []
            for x in range(self.width):
                top = bool(pixels[x, y])
                bottom = bool(pixels[x, min(y + 1, self.height - 1)])
                chars.append(_GLYPHS[(top, bottom)])
            lines.append("".join(chars))
        return lines

    def update(self, side: str, image: Any) -> None:
        try:
            self.images[side] = image.copy()
        except Exception:
            self.images[side] = image
        left = self.images.get("left")
        right = self.images.get("right")
        left_lines = self._render_one(left) if left is not None else [" " * self.width] * (self.height // 2)
        right_lines = self._render_one(right) if right is not None else [" " * self.width] * (self.height // 2)
        combined = "\n".join(f"{l}  {r}" for l, r in zip(left_lines, right_lines))
        if combined == self.last_output:
            return
        self.last_output = combined
        self.stream.write("\033[2J\033[H" + combined + "\n")
        self.stream.flush()


class TerminalDisplay:
    def __init__(self, side: str, renderer: TerminalEyeRenderer | None = None):
        self.side = side
        self.renderer = renderer or TerminalEyeRenderer()

    def display(self, img: Any) -> None:
        self.renderer.update(self.side, img)

    def hide(self) -> None:
        pass

    def show(self) -> None:
        pass


def make_terminal_displays(stream=None) -> tuple[TerminalDisplay, TerminalDisplay]:
    renderer = TerminalEyeRenderer(stream=stream)
    return TerminalDisplay("left", renderer), TerminalDisplay("right", renderer)


class KeyboardButton:
    """Simulation button driven by a keyboard key (space/Enter).

    On a TTY (cbreak mode) a held key auto-repeats and stays pressed; a tap is
    held for SIMULATE_TAP_SECONDS. With piped stdin each Enter line is a tap,
    and ``hold`` simulates a long press (shutdown request). Pressing ``q`` or
    closing stdin stops the loop.
    """

    def __init__(self, stream=None, tap_seconds: float | None = None):
        self._input = sys.stdin
        self._stream = stream or sys.stdout
        self._tap_seconds = (
            config.SIMULATE_TAP_SECONDS if tap_seconds is None else tap_seconds
        )
        self._pressed = False
        self._pressed_at = 0.0
        self._last_key_at = 0.0
        self._pressed_until = 0.0
        self._fd_attrs = None
        self._is_tty = bool(
            hasattr(self._input, "isatty") and self._input.isatty()
        )
        self.closed = False
        if self._is_tty:
            try:
                import termios
                import tty

                fd = self._input.fileno()
                self._fd_attrs = termios.tcgetattr(fd)
                tty.setcbreak(fd)
            except Exception:
                self._fd_attrs = None
                self._is_tty = False

    def _restore_terminal(self) -> None:
        if self._fd_attrs is not None:
            try:
                import termios

                termios.tcsetattr(
                    self._input.fileno(), termios.TCSADRAIN, self._fd_attrs
                )
            except Exception:
                pass
            self._fd_attrs = None

    def _read_key_tty(self, wait: float) -> str | None:
        fd = self._input.fileno()
        ready, _, _ = select.select([fd], [], [], wait)
        if not ready:
            return None
        try:
            return os.read(fd, 1).decode("utf-8", errors="ignore")
        except OSError:
            return None

    def _start_press(self) -> None:
        now = time.monotonic()
        self._pressed = True
        self._pressed_at = now
        self._last_key_at = now
        self._pressed_until = now + self._tap_seconds

    def wait_for_press(self, timeout: float | None = None) -> bool:
        if self.closed:
            return False
        if self._is_tty:
            if not self._fd_attrs:
                return False
            key = self._read_key_tty(timeout)
            while key is not None:
                if key in {" ", "\n", "\r"}:
                    self._start_press()
                    return True
                if key in {"q", "Q", "\x03"}:
                    self.closed = True
                    return False
                if key:
                    break
                key = self._read_key_tty(0)
            return False

        try:
            ready, _, _ = select.select([self._input], [], [], timeout)
        except Exception:
            line = self._input.readline()
        else:
            if not ready:
                return False
            line = self._input.readline()
        if line == "":
            self.closed = True
            return False
        if line.strip().lower() == "hold":
            now = time.monotonic()
            self._pressed = True
            self._pressed_at = now
            self._last_key_at = now
            self._pressed_until = now + config.SHUTDOWN_HOLD_SECONDS + 0.5
            return True
        self._start_press()
        return True

    def is_pressed(self) -> bool:
        now = time.monotonic()
        if not self._pressed:
            return False
        if self._is_tty:
            while True:
                the_key = self._read_key_tty(0)
                if the_key is None:
                    break
                if the_key in {" ", "\n", "\r"}:
                    self._last_key_at = now
                elif the_key in {"q", "Q", "\x03"}:
                    self.closed = True
            if now - self._pressed_at >= self._tap_seconds:
                if now - self._last_key_at >= 0.35:
                    self._pressed = False
        elif now >= self._pressed_until:
            self._pressed = False
        return self._pressed

    def cleanup(self) -> None:
        self._restore_terminal()


# ---------------------------------------------------------------------------
# Real hardware implementations (lazy imports; Pi-only)
# ---------------------------------------------------------------------------


class LumaDisplay:
    def __init__(self, address: int):
        from luma.core.interface.serial import i2c
        from luma.oled.device import ssd1306

        self.address = address
        self.device = ssd1306(
            i2c(port=config.I2C_PORT, address=address),
            width=config.OLED_WIDTH,
            height=config.OLED_HEIGHT,
        )

    def display(self, image: Any) -> None:
        self.device.display(image)

    def hide(self) -> None:
        self.device.hide()

    def show(self) -> None:
        self.device.show()


def create_display(address: int, *, force_fake: bool = False) -> Display:
    if force_fake:
        return FakeDisplay()
    try:
        return LumaDisplay(address)
    except Exception as exc:
        print(f"display unavailable at {address:#x}, using fake display: {exc}")
        return FakeDisplay()


class GpioButton:
    """Active-low button, polled because RPi.GPIO edge detection fails on kernels 6.6+."""

    POLL_SECONDS = 0.01
    DEBOUNCE_SECONDS = 0.02

    def __init__(self, pin: int | None = None, gpio: Any = None):
        if gpio is None:
            import RPi.GPIO as GPIO  # type: ignore
            gpio = GPIO
        self._gpio = gpio
        self._pin = config.BUTTON_PIN if pin is None else pin
        self._gpio.setwarnings(False)
        self._gpio.setmode(self._gpio.BCM)
        self._gpio.setup(self._pin, self._gpio.IN, pull_up_down=self._gpio.PUD_UP)
        self._released = True

    def wait_for_press(self, timeout: float | None = None) -> bool:
        """Wait for a new press; a button still held from before does not count."""
        deadline = None if timeout is None else time.monotonic() + timeout
        while True:
            if self.is_pressed():
                if self._released:
                    time.sleep(self.DEBOUNCE_SECONDS)
                    if self.is_pressed():
                        self._released = False
                        return True
            if deadline is not None and time.monotonic() >= deadline:
                return False
            time.sleep(self.POLL_SECONDS)

    def is_pressed(self) -> bool:
        pressed = self._gpio.input(self._pin) == self._gpio.LOW
        if not pressed:
            self._released = True
        return pressed

    def cleanup(self) -> None:
        try:
            self._gpio.cleanup(self._pin)
        except Exception:
            pass


class GpioLed:
    def __init__(self, pin: int | None = None, gpio: Any = None):
        if gpio is None:
            import RPi.GPIO as GPIO  # type: ignore
            gpio = GPIO
        self._gpio = gpio
        self._pin = config.BUTTON_LED_PIN if pin is None else pin
        self._gpio.setwarnings(False)
        self._gpio.setmode(self._gpio.BCM)
        self._gpio.setup(self._pin, self._gpio.OUT)
        self.set(False)

    def set(self, on: bool) -> None:
        self._gpio.output(
            self._pin, self._gpio.HIGH if on else self._gpio.LOW
        )

    def cleanup(self) -> None:
        try:
            self.set(False)
            self._gpio.cleanup(self._pin)
        except Exception:
            pass


class SoundDeviceMicrophone:
    def __init__(self, sd_module: Any = None):
        if sd_module is None:
            import sounddevice as sd
            sd_module = sd
        self._sd = sd_module

    def record_while_pressed(
        self, is_pressed_fn: Callable[[], bool], max_seconds: float | None = None
    ) -> bytes | None:
        import numpy as np

        if max_seconds is None:
            max_seconds = float(config.MAX_RECORD_SECONDS)

        rate = config.MIC_SAMPLE_RATE
        channels = config.MIC_CHANNELS
        chunk_frames = int(rate * 0.1)
        frames = []
        total_frames = 0
        max_frames = int(rate * max_seconds)

        if not is_pressed_fn():
            print("button not held, not recording")
            return None

        print("started recording...")
        stream = None
        try:
            stream = self._sd.InputStream(
                samplerate=rate,
                channels=channels,
                dtype=config.MIC_DTYPE,
                blocksize=chunk_frames,
                device=config.MIC_DEVICE_INDEX,
            )
            stream.start()
            if not is_pressed_fn():
                stream.stop()
                stream.close()
                stream = None
                print("button released, no recording")
                return None

            while total_frames < max_frames:
                if not is_pressed_fn():
                    break
                data, _ = stream.read(chunk_frames)
                if not is_pressed_fn():
                    break
                frames.append(data.copy())
                total_frames += len(data)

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

        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(channels)
            wf.setsampwidth(2)
            wf.setframerate(rate)
            wf.writeframes(audio_data.tobytes())
        buf.seek(0)
        return buf.read()

    def record_seconds(self, duration: float = 3.0) -> bytes | None:
        rate = config.MIC_SAMPLE_RATE
        print(f"recording for {duration}s...")
        try:
            data = self._sd.rec(
                int(rate * duration),
                samplerate=rate,
                channels=config.MIC_CHANNELS,
                dtype=config.MIC_DTYPE,
                device=config.MIC_DEVICE_INDEX,
            )
            self._sd.wait()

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


def audio_temp_dir() -> str | None:
    """Use Linux tmpfs /dev/shm for any temporary audio files when available."""
    if (
        sys.platform.startswith("linux")
        and os.path.isdir("/dev/shm")
        and os.access("/dev/shm", os.W_OK)
    ):
        return "/dev/shm"
    return None


class SoundDeviceSpeaker:
    def __init__(self, sd_module: Any = None):
        if sd_module is None:
            import sounddevice as sd
            sd_module = sd
        self._sd = sd_module

    def _decode_wav(self, wav_bytes: bytes):
        import numpy as np

        buf = io.BytesIO(wav_bytes)
        with wave.open(buf, "rb") as wf:
            rate = wf.getframerate()
            channels = wf.getnchannels()
            frames = wf.readframes(wf.getnframes())
            dtype = "int16" if wf.getsampwidth() == 2 else "int32"
        data = np.frombuffer(frames, dtype=dtype)
        if channels > 1:
            data = data.reshape(-1, channels)
        if len(data) == 0:
            raise ValueError("empty wav audio")
        return data, rate

    def _play_pcm(self, data, rate: int) -> None:
        self._sd.play(data, samplerate=rate, device=config.SPEAKER_DEVICE_INDEX)
        self._sd.wait()

    def _decode_mp3(self, mp3_bytes: bytes):
        import numpy as np

        try:
            from pydub import AudioSegment

            seg = AudioSegment.from_mp3(io.BytesIO(mp3_bytes))
            seg = seg.set_channels(1).set_frame_rate(config.TTS_SAMPLE_RATE)
            raw = np.array(seg.get_array_of_samples(), dtype=np.int16)
            if len(raw) == 0:
                raise ValueError("empty mp3 audio")
            return raw, config.TTS_SAMPLE_RATE
        except ImportError:
            pass
        except Exception as e:
            print("pydub failed:", e)

        print("falling back to OS player / ffmpeg for mp3")
        with tempfile.TemporaryDirectory(
            prefix="yamper-audio-", dir=audio_temp_dir()
        ) as tmpdir:
            mp3_path = os.path.join(tmpdir, "speech.mp3")
            wav_path = os.path.join(tmpdir, "speech.wav")
            with open(mp3_path, "wb") as f:
                f.write(mp3_bytes)
            subprocess.run(
                [
                    "ffmpeg", "-y", "-i", mp3_path,
                    "-ar", str(config.TTS_SAMPLE_RATE), "-ac", "1",
                    "-f", "wav", wav_path,
                ],
                capture_output=True,
                check=True,
                timeout=config.PLAYBACK_TIMEOUT,
            )
            with open(wav_path, "rb") as f:
                wav_data = f.read()
            return self._decode_wav(wav_data)

    def _timed_wav(self, wav_bytes: bytes) -> PlaybackResult:
        start = time.perf_counter()
        try:
            data, rate = self._decode_wav(wav_bytes)
        except Exception as e:
            print("wav play failed:", e)
            return PlaybackResult(False, (time.perf_counter() - start) * 1000.0, 0.0)
        decode_ms = (time.perf_counter() - start) * 1000.0
        play_start = time.perf_counter()
        try:
            self._play_pcm(data, rate)
        except Exception as e:
            print("wav play failed:", e)
            return PlaybackResult(
                False, decode_ms, (time.perf_counter() - play_start) * 1000.0
            )
        return PlaybackResult(
            True, decode_ms, (time.perf_counter() - play_start) * 1000.0
        )

    def _play_afplay(self, mp3_bytes: bytes) -> PlaybackResult:
        start = time.perf_counter()
        try:
            with tempfile.TemporaryDirectory(
                prefix="yamper-audio-", dir=audio_temp_dir()
            ) as tmpdir:
                mp3_path = os.path.join(tmpdir, "speech.mp3")
                with open(mp3_path, "wb") as f:
                    f.write(mp3_bytes)
                subprocess.run(
                    ["afplay", mp3_path],
                    check=True,
                    timeout=config.PLAYBACK_TIMEOUT,
                )
            # OS player decodes and plays in one process, so decode is not
            # separable here; report 0.0 decode and measured total as play.
            return PlaybackResult(True, 0.0, (time.perf_counter() - start) * 1000.0)
        except Exception:
            return PlaybackResult(False, 0.0, (time.perf_counter() - start) * 1000.0)

    def _timed_mp3(self, mp3_bytes: bytes) -> PlaybackResult:
        start = time.perf_counter()
        try:
            data, rate = self._decode_mp3(mp3_bytes)
        except Exception as e:
            print("ffmpeg fallback failed:", e)
            if sys.platform == "darwin":
                return self._play_afplay(mp3_bytes)
            return PlaybackResult(False, (time.perf_counter() - start) * 1000.0, 0.0)
        decode_ms = (time.perf_counter() - start) * 1000.0
        play_start = time.perf_counter()
        try:
            self._play_pcm(data, rate)
        except Exception as e:
            print("mp3 play failed:", e)
            return PlaybackResult(
                False, decode_ms, (time.perf_counter() - play_start) * 1000.0
            )
        return PlaybackResult(
            True, decode_ms, (time.perf_counter() - play_start) * 1000.0
        )

    def play_audio_timed(self, audio_bytes: bytes) -> PlaybackResult:
        if audio_bytes[:4] == b"RIFF":
            return self._timed_wav(audio_bytes)
        return self._timed_mp3(audio_bytes)

    def play_wav_bytes(self, wav_bytes: bytes) -> bool:
        return self.play_audio_timed(wav_bytes).ok

    def play_mp3_bytes(self, mp3_bytes: bytes) -> bool:
        return self.play_audio_timed(mp3_bytes).ok

    def play_audio(self, audio_bytes: bytes) -> bool:
        return self.play_audio_timed(audio_bytes).ok

    def play_tone(
        self, frequency: float = 440.0, duration: float = 2.0, volume: float = 0.5
    ) -> bool:
        import numpy as np

        rate = config.TTS_SAMPLE_RATE
        try:
            t = np.linspace(0, duration, int(rate * duration), endpoint=False)
            tone = (
                volume * 32767 * np.sin(2 * np.pi * frequency * t)
            ).astype(np.int16)
            self._sd.play(
                tone, samplerate=rate, device=config.SPEAKER_DEVICE_INDEX
            )
            self._sd.wait()
            return True
        except Exception as e:
            print("tone play failed:", e)
            return False


def create_microphone(mode: str = "real") -> Microphone:
    """Create a microphone for real (Pi/laptop), simulate, or fake mode."""
    if mode == "fake":
        return FakeMicrophone()
    try:
        return SoundDeviceMicrophone()
    except Exception as exc:
        print(f"microphone unavailable ({exc}); using fake microphone")
        if mode == "simulate":
            return FakeMicrophone()
        return FakeMicrophone(wav_bytes=None)


def create_speaker(mode: str = "real") -> Speaker:
    """Create a speaker for real (Pi/laptop), simulate, or fake mode."""
    if mode == "fake":
        return FakeSpeaker()
    try:
        return SoundDeviceSpeaker()
    except Exception as exc:
        print(f"speaker unavailable ({exc}); using fake speaker")
        if mode == "simulate":
            return FakeSpeaker()
        return FakeSpeaker(fail=True)
