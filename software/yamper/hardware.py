"""Small hardware interfaces with real and fake implementations.

The rest of Yamper talks only to these interfaces (Display, ButtonInput, Led,
Microphone, Speaker), so the same robot runs on a Pi, in the simulator and in
pytest without touching GPIO, I2C, sound devices or the network.
"""

from __future__ import annotations

import os
import struct
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol

from . import config
from .dsp import Clip, encode_wav, level

CHUNK_SECONDS = 0.1


class MicrophoneError(RuntimeError):
    """The microphone could not be opened or read."""


class Display(Protocol):
    @property
    def connected(self) -> bool: ...

    def display(self, image: Any) -> None: ...
    def set_brightness(self, percent: int) -> None: ...
    def set_power(self, on: bool) -> None: ...


class ButtonInput(Protocol):
    def is_pressed(self) -> bool: ...
    def wait_for_press(self, timeout: float | None = None) -> bool: ...
    def cleanup(self) -> None: ...


class DialInput(Protocol):
    def turned(self) -> int:
        """Clicks since the last question; to the right is positive."""
        ...

    def is_pressed(self) -> bool: ...
    def cleanup(self) -> None: ...


class Led(Protocol):
    def set(self, on: bool) -> None: ...
    def cleanup(self) -> None: ...


class Microphone(Protocol):
    def record(
        self, keep_going: Callable[[Any | None], bool], max_seconds: float
    ) -> bytes | None: ...
    def listen(self, keep_going: Callable[[Any | None], bool]) -> None: ...


class Speaker(Protocol):
    def play(
        self,
        clip: Clip,
        gain: Callable[[], float],
        cancel: threading.Event,
        on_level: Callable[[float], None] | None = None,
    ) -> bool: ...
    def release(self) -> None: ...


# ---------------------------------------------------------------------------
# Fake implementations (tests and simulation)
# ---------------------------------------------------------------------------


class FakeDisplay:
    def __init__(self, connected: bool = True):
        self.connected = connected
        self.images: list[Any] = []
        self.brightness = 100
        self.powered = True

    def display(self, image: Any) -> None:
        self.images.append(image.copy())
        del self.images[:-50]

    @property
    def last_image(self) -> Any:
        return self.images[-1] if self.images else None

    def set_brightness(self, percent: int) -> None:
        self.brightness = percent

    def set_power(self, on: bool) -> None:
        self.powered = on


class FakeButton:
    """A button that is pressed by calling ``press`` and ``release``."""

    def __init__(self, pressed: bool = False):
        self.pressed = pressed
        self.cleaned = False
        self._new_press = pressed

    def press(self) -> None:
        if not self.pressed:
            self.pressed = self._new_press = True

    def release(self) -> None:
        self.pressed = False

    def tap(self) -> None:
        """Pressed and released before anyone looked."""
        self._new_press = True
        self.pressed = False

    def is_pressed(self) -> bool:
        return self.pressed

    def wait_for_press(self, timeout: float | None = None) -> bool:
        new_press, self._new_press = self._new_press, False
        return new_press

    def cleanup(self) -> None:
        self.cleaned = True


class FakeDial:
    """A dial that is moved by calling ``turn``, ``press`` and ``release``."""

    def __init__(self) -> None:
        self.clicks = 0
        self.pressed = False

    def turn(self, clicks: int) -> None:
        self.clicks += clicks

    def press(self) -> None:
        self.pressed = True

    def release(self) -> None:
        self.pressed = False

    def turned(self) -> int:
        clicks, self.clicks = self.clicks, 0
        return clicks

    def is_pressed(self) -> bool:
        return self.pressed

    def cleanup(self) -> None:
        self.release()


class FakeLed:
    def __init__(self) -> None:
        self.on = False
        self.history: list[bool] = []
        self.cleaned = False

    def set(self, on: bool) -> None:
        if on != self.on:
            self.history.append(on)
        self.on = on

    def cleanup(self) -> None:
        self.set(False)
        self.cleaned = True


class FakeMicrophone:
    """Plays back prepared recordings, one per call, chunk by chunk.

    ``on_chunk`` runs before every chunk, so a test can release the button or move
    the clock halfway through a recording.
    """

    def __init__(self, *recordings: Any, on_chunk: Callable[[int], None] | None = None):
        self.recordings = list(recordings)
        self.on_chunk = on_chunk
        self.opened = 0
        self.fail = False
        self.overheard: list[Any] = []
        self.listening = 0

    def record(self, keep_going: Callable[[Any | None], bool], max_seconds: float) -> bytes | None:
        import numpy as np

        if not keep_going(None):
            return None
        self.opened += 1
        if self.fail:
            raise MicrophoneError("no microphone")
        source = self.recordings.pop(0) if self.recordings else None
        size = int(config.MIC_SAMPLE_RATE * CHUNK_SECONDS)
        chunks = []
        for number in range(int(max_seconds / CHUNK_SECONDS)):
            if self.on_chunk:
                self.on_chunk(number)
            chunk = np.zeros(size, dtype=np.int16)
            if source is not None:
                part = source[number * size : (number + 1) * size]
                chunk[: len(part)] = part
            if not keep_going(chunk):
                break
            chunks.append(chunk)
        return encode_wav(np.concatenate(chunks), config.MIC_SAMPLE_RATE) if chunks else None

    def listen(self, keep_going: Callable[[Any | None], bool]) -> None:
        """Silence, until a test puts sound in ``overheard``."""
        import numpy as np

        if self.fail:
            raise MicrophoneError("no microphone")
        self.listening += 1
        try:
            while keep_going(None):
                quiet = np.zeros(int(config.MIC_SAMPLE_RATE * CHUNK_SECONDS), dtype=np.int16)
                if not keep_going(self.overheard.pop(0) if self.overheard else quiet):
                    break
                time.sleep(0.005)
        finally:
            self.listening -= 1


class FakeSpeaker:
    """Remembers what was played. ``seconds`` is how long playing a clip takes."""

    def __init__(self, fail: bool = False, seconds: float = 0.0):
        self.fail = fail
        self.seconds = seconds
        self.played: list[Clip] = []
        self.gains: list[float] = []
        self.cancelled = 0

    def play(
        self,
        clip: Clip,
        gain: Callable[[], float],
        cancel: threading.Event,
        on_level: Callable[[float], None] | None = None,
    ) -> bool:
        if self.fail:
            return False
        self.played.append(clip)
        self.gains.append(gain())
        if cancel.wait(self.seconds):
            self.cancelled += 1
        return True

    def release(self) -> None:
        pass


# ---------------------------------------------------------------------------
# Real hardware
# ---------------------------------------------------------------------------


def pack_pages(image: Any) -> bytes:
    """Convert a 1-bit image to SH1106 memory: 8 pixels per byte, top pixel first.

    Luma does this pixel by pixel in Python, which would cost most of a core at the
    frame rate of the eyes. Pillow can do it in one go.
    """
    from PIL import Image

    columns = image.transpose(Image.Transpose.TRANSPOSE).tobytes("raw", "1;R")
    pages = image.height // 8
    return b"".join(columns[page::pages] for page in range(pages))


def changed_window(old: bytes, new: bytes, width: int) -> tuple[int, int, int, int] | None:
    """Return (first column, last column, first page, last page) of what changed."""
    if old == new:
        return None
    pages = [
        page
        for page in range(len(new) // width)
        if old[page * width : (page + 1) * width] != new[page * width : (page + 1) * width]
    ]
    first, last = width, -1
    for page in pages:
        before, after = old[page * width : (page + 1) * width], new[page * width :][:width]
        changed = [column for column in range(width) if before[column] != after[column]]
        first, last = min(first, changed[0]), max(last, changed[-1])
    return first, last, pages[0], pages[-1]


class OledDisplay:
    """An SH1106 that only sends what changed and comes back after a loose wire."""

    RETRY_SECONDS = 5.0
    _COLUMN_OFFSET = 2  # The 128 visible columns occupy 2..129 of 132 RAM columns.

    def __init__(self, address: int, factory: Callable[[int], Any] | None = None):
        self.address = address
        self._factory = factory or self._open_luma
        self._device: Any = None
        self._shown = b""
        self._retry_at = 0.0
        self._brightness = 100
        self._powered = True
        self._connect()

    @staticmethod
    def _open_luma(address: int) -> Any:
        from luma.core.interface.serial import i2c
        from luma.oled.device import sh1106

        return sh1106(
            i2c(port=config.I2C_PORT, address=address),
            width=config.OLED_WIDTH,
            height=config.OLED_HEIGHT,
        )

    @property
    def connected(self) -> bool:
        return self._device is not None

    def _connect(self) -> None:
        self._retry_at = time.monotonic() + self.RETRY_SECONDS
        try:
            self._device = self._factory(self.address)
            self._shown = b""
            self._apply_brightness()
            if not self._powered:
                self._device.hide()
            print(f"display {self.address:#x} ready")
        except Exception as exc:
            print(f"display {self.address:#x} not available: {exc}")
            self._device = None

    def _failed(self, exc: Exception) -> None:
        print(f"display {self.address:#x} stopped answering: {exc}")
        self._device = None
        self._retry_at = time.monotonic() + self.RETRY_SECONDS

    def display(self, image: Any) -> None:
        if self._device is None:
            if time.monotonic() < self._retry_at:
                return
            self._retry_at = time.monotonic() + self.RETRY_SECONDS
            try:
                self._device = self._factory(self.address)
            except Exception:
                return
            self._shown = b""
            try:
                self._apply_brightness()
                if not self._powered:
                    self._device.hide()
            except Exception as exc:
                self._failed(exc)
                return
            print(f"display {self.address:#x} is back")
        data = pack_pages(image)
        width = image.width
        if self._shown:
            window = changed_window(self._shown, data, width)
            if window is None:
                return
        else:
            window = (0, width - 1, 0, len(data) // width - 1)
        first, last, top, bottom = window
        column = first + self._COLUMN_OFFSET
        try:
            for page in range(top, bottom + 1):
                start, end = page * width + first, page * width + last + 1
                if self._shown[start:end] == data[start:end]:
                    continue
                self._device.command(0xB0 | page, column & 0x0F, 0x10 | (column >> 4))
                self._device.data(list(data[start:end]))
            self._shown = data
        except Exception as exc:
            self._failed(exc)

    def _apply_brightness(self) -> None:
        # Contrast is not linear: the lowest values still give a clearly visible picture.
        self._device.contrast(max(int((self._brightness / 100) ** 2 * 255), 1))

    def set_brightness(self, percent: int) -> None:
        if percent == self._brightness:
            return
        self._brightness = percent
        self._send(self._apply_brightness)

    def set_power(self, on: bool) -> None:
        if on == self._powered:
            return
        self._powered = on
        self._send(lambda: self._device.show() if on else self._device.hide())

    def _send(self, command: Callable[[], None]) -> None:
        if self._device is None:
            return
        try:
            command()
        except Exception as exc:
            self._failed(exc)


class GpioButton:
    """Active-low button, polled because RPi.GPIO edge detection fails on kernels 6.6+."""

    POLL_SECONDS = 0.01
    DEBOUNCE_SECONDS = 0.02

    def __init__(self, pin: int | None = None, gpio: Any = None):
        if gpio is None:
            import RPi.GPIO as GPIO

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
            if self.is_pressed() and self._released:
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


class KernelDial:
    """The dial, read from the two drivers that install.sh turns on in config.txt.

    The kernel counts the clicks with interrupts. That costs almost nothing and never misses
    a click, while watching the pins from Python would keep the processor busy.
    """

    _EVENT = struct.Struct("llHHi")  # time (two numbers), type, code, value
    _KEY, _TURN = 1, 2

    def __init__(self, inputs: Path = Path("/sys/class/input"), devices: Path = Path("/dev/input")):
        self._files: list[int] = []
        self._clicks = 0
        self._pressed = False
        for driver in ("rotary@", "button@"):
            for name in sorted(inputs.glob("event*/device/name")):
                if name.read_text().startswith(driver):
                    path = devices / name.parent.parent.name
                    self._files.append(os.open(path, os.O_RDONLY | os.O_NONBLOCK))
                    break
            else:
                self.cleanup()
                raise FileNotFoundError(f"no driver for the dial ({driver[:-1]})")

    def _read(self) -> None:
        for file in self._files:
            while True:
                try:
                    data = os.read(file, self._EVENT.size * 32)
                except BlockingIOError:
                    break
                except OSError:
                    return
                whole = len(data) - len(data) % self._EVENT.size
                for *_, kind, _code, value in self._EVENT.iter_unpack(data[:whole]):
                    if kind == self._TURN:
                        self._clicks += value
                    elif kind == self._KEY:
                        self._pressed = value != 0
                if not data:
                    break

    def turned(self) -> int:
        self._read()
        clicks, self._clicks = self._clicks, 0
        return clicks

    def is_pressed(self) -> bool:
        self._read()
        return self._pressed

    def cleanup(self) -> None:
        for file in self._files:
            os.close(file)
        self._files.clear()


class GpioLed:
    def __init__(self, pin: int | None = None, gpio: Any = None):
        if gpio is None:
            import RPi.GPIO as GPIO

            gpio = GPIO
        self._gpio = gpio
        self._pin = config.BUTTON_LED_PIN if pin is None else pin
        self._gpio.setwarnings(False)
        self._gpio.setmode(self._gpio.BCM)
        self._gpio.setup(self._pin, self._gpio.OUT)
        self.set(False)

    def set(self, on: bool) -> None:
        self._gpio.output(self._pin, self._gpio.HIGH if on else self._gpio.LOW)

    def cleanup(self) -> None:
        try:
            self.set(False)
            self._gpio.cleanup(self._pin)
        except Exception:
            pass


def _sounddevice(module: Any) -> Any:
    if module is None:
        import sounddevice

        module = sounddevice
    return module


class SoundDeviceMicrophone:
    def __init__(self, sd_module: Any = None):
        self._sd = sd_module

    def listen(self, keep_going: Callable[[Any | None], bool]) -> None:
        """Give every chunk to ``keep_going`` until it says no, and keep nothing.

        It is also asked with None: before the microphone opens and before every read.
        """
        if not keep_going(None):
            return
        rate, channels = config.MIC_SAMPLE_RATE, config.MIC_CHANNELS
        size = int(rate * CHUNK_SECONDS)
        stream = None
        try:
            stream = _sounddevice(self._sd).InputStream(
                samplerate=rate,
                channels=channels,
                dtype="int16",
                blocksize=size,
                device=config.MIC_DEVICE_INDEX,
            )
            stream.start()
            while keep_going(None):
                data, _overflowed = stream.read(size)
                if not keep_going(data.reshape(-1, channels)[:, 0].copy()):
                    break
        except Exception as exc:
            raise MicrophoneError(str(exc)) from exc
        finally:
            if stream is not None:
                try:
                    stream.stop()
                    stream.close()
                except Exception:
                    pass

    def record(self, keep_going: Callable[[Any | None], bool], max_seconds: float) -> bytes | None:
        """Record until ``keep_going`` says no; a refused chunk is thrown away."""
        import numpy as np

        chunks: list[Any] = []

        def collect(chunk: Any | None) -> bool:
            if len(chunks) * CHUNK_SECONDS >= max_seconds or not keep_going(chunk):
                return False
            if chunk is not None:
                chunks.append(chunk)
            return True

        self.listen(collect)
        return encode_wav(np.concatenate(chunks), config.MIC_SAMPLE_RATE) if chunks else None


class SoundDeviceSpeaker:
    BLOCK_SECONDS = 0.05  # how quickly volume changes and interruptions are heard

    def __init__(self, sd_module: Any = None):
        self._sd = sd_module
        self._stream: Any = None
        self._rate = 0

    def _open(self, rate: int) -> Any:
        if self._stream is None or self._rate != rate:
            self.release()
            self._stream = _sounddevice(self._sd).OutputStream(
                samplerate=rate,
                channels=1,
                dtype="int16",
                device=config.SPEAKER_DEVICE_INDEX,
            )
            self._rate = rate
        self._stream.start()
        return self._stream

    def play(
        self,
        clip: Clip,
        gain: Callable[[], float],
        cancel: threading.Event,
        on_level: Callable[[float], None] | None = None,
    ) -> bool:
        import numpy as np

        size = int(clip.rate * self.BLOCK_SECONDS)
        try:
            stream = self._open(clip.rate)
            for start in range(0, len(clip.samples), size):
                if cancel.is_set():
                    stream.abort()
                    return True
                block = clip.samples[start : start + size]
                if on_level:
                    on_level(level(block))
                stream.write((block * gain()).astype(np.int16).reshape(-1, 1))
            stream.stop()  # waits until everything was heard
            return True
        except Exception as exc:
            print("playback failed:", exc)
            self.release()
            return False
        finally:
            if on_level:
                on_level(0.0)

    def release(self) -> None:
        """Give the sound card back."""
        stream, self._stream = self._stream, None
        if stream is not None:
            try:
                stream.close()
            except Exception:
                pass


def open_display(address: int) -> Display:
    return OledDisplay(address)


def open_dial() -> DialInput:
    """The dial, or one that never moves: Yamper works without it too."""
    try:
        return KernelDial()
    except OSError as exc:
        print(f"WARNING: the dial does not work ({exc}); run software/install.sh and restart")
        return FakeDial()


def open_button() -> tuple[ButtonInput, Led, bool]:
    """Return the button, its light, and whether they are real."""
    try:
        return GpioButton(), GpioLed(), True
    except Exception as exc:
        print(f"WARNING: GPIO unavailable ({exc}); the button and LED will not work")
        return FakeButton(), FakeLed(), False
