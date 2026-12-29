import threading
import time

import numpy as np
import pytest
from PIL import Image
from yamper import config
from yamper.dsp import Clip
from yamper.eyes import DIM, OFF, ON, Eyes
from yamper.face import EMOTIONS, SCREENS, STATES, Face, blank
from yamper.hardware import (
    FakeButton,
    FakeDisplay,
    FakeLed,
    FakeMicrophone,
    FakeSpeaker,
    GpioButton,
    GpioLed,
    MicrophoneError,
    OledDisplay,
    SoundDeviceMicrophone,
    SoundDeviceSpeaker,
    changed_window,
    pack_pages,
)
from yamper.light import Light

SAMPLE = {
    "wifi_setup": {"ssid": "Yamper Setup"},
    "words": {"left": "K7", "right": "M4"},
    "menu": {"left": "Wake word", "right": "Hey Yamper"},
    "battery": {"percent": 64, "charging": False},
    "charging": {"percent": 64},
    "low_battery": {"percent": 12},
    "clock": {"text": "09:30"},
    "timer": {"seconds": 125},
    "alarm": {"label": "Wake up"},
    "level": {"percent": 70},
    "power_off": {"seconds": 12},
}


def test_face_draws_every_state_and_emotion():
    for state in list(STATES) + list(SCREENS):
        face = Face(seed=1)
        face.set_state(state, 0.0, **SAMPLE.get(state, {}))
        left, right = face.frame(0.1)
        assert left.size == (config.OLED_WIDTH, config.OLED_HEIGHT)
        assert right.size == left.size
        assert left.mode == "1"
        for now in (0.2, 0.8, 1.6):
            frame_left, frame_right = face.frame(now)
            assert frame_left.size == (config.OLED_WIDTH, config.OLED_HEIGHT)
        if state in STATES and state not in ("boot", "goodbye", "idle"):
            assert left.tobytes() or right.tobytes()
            assert frame_left.size == (config.OLED_WIDTH, config.OLED_HEIGHT)
        if state in SCREENS:
            assert left.tobytes() or right.tobytes()
    for emotion in EMOTIONS:
        face = Face(seed=2)
        face.set_state("speaking", 0.0)
        face.set_emotion(emotion)
        left, right = face.frame(0.5)
        assert left.tobytes()
    with pytest.raises(ValueError):
        Face().set_state("unknown", 0.0)


def test_face_is_deterministic_and_smooth():
    def render(seed):
        face = Face(seed=seed)
        face.set_state("idle", 0.0)
        return [image.tobytes() for frame in (0.0, 0.5, 1.0) for image in face.frame(frame)]

    assert render(5) == render(5)
    face = Face(seed=1)
    face.set_state("listening", 0.0)
    first = face._poses[0]
    for t in (0.05, 0.1, 0.2, 0.4):
        face.frame(t)
    assert (
        face._poses[0].height != first.height
        or face._poses[0].width != first.width
        or face._poses[0].y != first.y
    )
    assert blank().getpixel((0, 0)) == 0


def test_face_blink_idle_tricks_and_screens():
    face = Face(seed=1)
    face.set_state("idle", 0.0)
    for step in range(100):
        face.frame(step * 0.1)
    assert face._blink_start >= 0 or face._next_blink > 0
    face._next_blink = 0.0
    face._blink_start = -10.0
    face.frame(20.0)
    assert face._blink_start == 20.0
    face._next_trick = 0.0
    for step in range(10):
        face.frame(21.0 + step * 0.1)
    face.set_state("speaking", 22.0)
    face.frame(22.0)


def test_eyes_draws_both_displays_brightness_and_power():
    left, right = FakeDisplay(), FakeDisplay()
    eyes = Eyes(left, right)
    eyes.set_state("idle")
    eyes.draw()
    assert left.last_image is not None and right.last_image is not None
    assert left.last_image.size == (config.OLED_WIDTH, config.OLED_HEIGHT)
    eyes.set_brightness(60)
    assert (left.brightness, right.brightness) == (60, 60)
    eyes.set_power(DIM)
    assert (left.brightness, right.brightness) == (15, 15)
    assert left.powered and right.powered
    eyes.set_power(OFF)
    assert not left.powered and not right.powered
    eyes.set_power(ON)
    assert left.powered and right.powered
    eyes.set_state("speaking")
    eyes.set_emotion("love")
    eyes.set_resting("sleepy")
    eyes.set_level(1000.0)
    eyes.draw()
    eyes.stop()
    assert left.last_image.getbbox() is None  # blank after stop


def test_eyes_survive_a_broken_face(capsys):
    left, right = FakeDisplay(), FakeDisplay()
    eyes = Eyes(left, right)
    eyes.set_state("idle")

    def broken(now):
        raise RuntimeError("draw failed")

    eyes.face.frame = broken
    eyes.draw()
    eyes.draw()
    assert left.last_image is not None and right.last_image is not None
    assert left.last_image.getbbox() is not None
    assert capsys.readouterr().out.count("eye animation failed") == 1


def test_eyes_background_thread_runs_and_stops():
    left, right = FakeDisplay(), FakeDisplay()
    eyes = Eyes(left, right)
    eyes.set_state("idle")
    eyes.start()
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline and not right.images:  # drawn after the left one
        time.sleep(0.02)
    assert left.images and right.images
    assert eyes.fps > 0
    eyes.stop()
    assert left.last_image.getbbox() is None


def test_pack_pages_and_changed_window():
    image = Image.new("1", (16, 16), 0)
    image.putpixel((0, 0), 1)
    image.putpixel((15, 15), 1)
    packed = pack_pages(image)
    assert len(packed) == 32
    assert packed.count(0xFF) == 2 or sum(bin(byte).count("1") for byte in packed) == 2
    old = bytes([0] * 32)
    new = bytearray(old)
    new[1] = 1
    new[16 + 15] = 1
    assert changed_window(old, bytes(new), 16) == (1, 15, 0, 1)
    assert changed_window(old, bytes(old), 16) is None


class FakeLuma:
    def __init__(self):
        self.commands = []
        self.data_sent = []
        self.contrast_values = []
        self.visible = True

    def command(self, *args):
        self.commands.append(args)

    def data(self, values):
        self.data_sent.append(list(values))

    def contrast(self, value):
        self.contrast_values.append(value)

    def hide(self):
        self.visible = False

    def show(self):
        self.visible = True


def test_oled_display_sends_only_changed_window_and_reconnects(capsys):
    devices = []

    def factory(address):
        device = FakeLuma()
        devices.append(device)
        return device

    display = OledDisplay(0x3C, factory)
    assert display.connected
    image = Image.new("1", (config.OLED_WIDTH, config.OLED_HEIGHT), 0)
    image.putpixel((3, 2), 1)
    display.display(image)
    luma = devices[-1]
    assert luma.commands == [(0xB0 | page, 2, 0x10) for page in range(8)]
    assert all(len(row) == 128 for row in luma.data_sent)
    assert luma.data_sent[0][3] == 4
    count = len(luma.data_sent)
    display.display(image)
    assert len(luma.data_sent) == count  # identical frame sends nothing
    image.putpixel((4, 2), 1)
    display.display(image)
    assert len(luma.data_sent) == count + 1
    assert luma.commands[-1] == (0xB0, 6, 0x10)
    assert luma.data_sent[-1] == [4]
    image.putpixel((127, 63), 1)
    image.putpixel((127, 0), 1)
    display.display(image)
    assert len(luma.data_sent) == count + 3
    assert luma.commands[-2:] == [(0xB0, 1, 0x18), (0xB7, 1, 0x18)]
    assert luma.data_sent[-2:] == [[1], [128]]
    display.set_brightness(50)
    assert luma.contrast_values[-1] == 63
    display.set_brightness(50)
    assert len(luma.contrast_values) == 2
    display.set_power(False)
    assert luma.visible is False
    display.set_power(True)
    assert luma.visible is True
    luma.command = lambda *args: (_ for _ in ()).throw(OSError("wire loose"))
    image.putpixel((5, 2), 1)
    display.display(image)
    assert not display.connected
    assert "stopped answering" in capsys.readouterr().out


def test_oled_display_starts_disconnected_and_retries():
    calls = {"n": 0}

    def factory(address):
        calls["n"] += 1
        if calls["n"] == 1:
            raise OSError("no oled")
        return FakeLuma()

    now = {"t": 0.0}
    import yamper.hardware as hw

    real_monotonic = hw.time.monotonic
    hw.time.monotonic = lambda: now["t"]
    try:
        display = OledDisplay(0x3C, factory)
        assert not display.connected
        display.display(blank())
        assert calls["n"] == 1
        now["t"] = 10.0
        display.display(blank())
        assert display.connected
        assert calls["n"] == 2
    finally:
        hw.time.monotonic = real_monotonic


class FakeGpio:
    BCM = "BCM"
    IN = "IN"
    OUT = "OUT"
    PUD_UP = "PUD_UP"
    HIGH = 1
    LOW = 0

    def __init__(self):
        self.values = {}
        self.setup_calls = []
        self.output_values = []

    def setwarnings(self, flag):
        pass

    def setmode(self, mode):
        self.mode = mode

    def setup(self, pin, direction, pull_up_down=None):
        self.setup_calls.append((pin, direction, pull_up_down))
        self.values[pin] = self.HIGH

    def input(self, pin):
        return self.values[pin]

    def output(self, pin, value):
        self.values[pin] = value
        self.output_values.append((pin, value))

    def cleanup(self, pin=None):
        self.cleaned = pin


def test_gpio_button_polling_and_led():
    gpio = FakeGpio()
    button = GpioButton(pin=17, gpio=gpio)
    assert button.is_pressed() is False
    gpio.values[17] = gpio.LOW
    assert button.is_pressed() is True
    assert button.wait_for_press(timeout=0.2) is True
    # Still held: that is the same press, not a new one.
    assert button.wait_for_press(timeout=0.02) is False
    gpio.values[17] = gpio.HIGH
    assert button.is_pressed() is False
    gpio.values[17] = gpio.LOW
    assert button.wait_for_press(timeout=0.2) is True
    button.cleanup()
    assert gpio.cleaned == 17
    led = GpioLed(pin=27, gpio=gpio)
    led.set(True)
    assert gpio.values[27] == gpio.HIGH
    led.set(False)
    assert gpio.values[27] == gpio.LOW
    led.cleanup()


class FakeStream:
    def __init__(self, chunks=None):
        self.chunks = list(chunks or [])
        self.started = False
        self.stopped = False
        self.closed = False
        self.aborted = False
        self.written = []

    def start(self):
        self.started = True

    def read(self, size):
        return self.chunks.pop(0), False

    def write(self, data):
        self.written.append(data)

    def stop(self):
        self.stopped = True

    def close(self):
        self.closed = True

    def abort(self):
        self.aborted = True


class FakeSD:
    def __init__(self, stream):
        self.stream = stream
        self.created = []

    def InputStream(self, **kwargs):
        self.created.append(kwargs)
        return self.stream

    def OutputStream(self, **kwargs):
        self.created.append(kwargs)
        return self.stream


def test_sounddevice_microphone_records_and_fails():
    chunks = [np.full((1600, 1), 1000, dtype=np.int16), np.zeros((1600, 1), dtype=np.int16)]
    stream = FakeStream(chunks)
    sd = FakeSD(stream)
    microphone = SoundDeviceMicrophone(sd)
    result = microphone.record(lambda chunk: True, 0.2)
    assert result and result[:4] == b"RIFF"
    assert stream.started and stream.stopped and stream.closed
    assert sd.created[0]["samplerate"] == config.MIC_SAMPLE_RATE
    stream2 = FakeStream([])
    assert SoundDeviceMicrophone(FakeSD(stream2)).record(lambda chunk: False, 1.0) is None
    assert not stream2.started

    class BrokenSD:
        def InputStream(self, **kwargs):
            raise OSError("mic missing")

    with pytest.raises(MicrophoneError):
        SoundDeviceMicrophone(BrokenSD()).record(lambda chunk: True, 1.0)


def test_sounddevice_speaker_play_cancel_and_failure():
    stream = FakeStream()
    sd = FakeSD(stream)
    speaker = SoundDeviceSpeaker(sd)
    clip = Clip(np.full(4800, 1000, dtype=np.int16), 24000)
    levels = []
    cancel = threading.Event()
    assert speaker.play(clip, lambda: 0.5, cancel, on_level=levels.append) is True
    assert stream.started and stream.stopped
    assert stream.written and np.abs(stream.written[0].astype(int)).max() <= 500
    assert levels[-1] == 0.0
    cancel.set()
    stream2 = FakeStream()
    speaker2 = SoundDeviceSpeaker(FakeSD(stream2))
    assert speaker2.play(clip, lambda: 0.5, cancel) is True
    assert stream2.aborted
    speaker.release()
    assert stream.closed

    class BrokenSD:
        def OutputStream(self, **kwargs):
            raise OSError("no speaker")

    assert SoundDeviceSpeaker(BrokenSD()).play(clip, lambda: 1.0, threading.Event()) is False


def test_fake_hardware_helpers():
    button = FakeButton()
    assert not button.pressed
    button.tap()
    assert button.wait_for_press(0) is True
    assert button.wait_for_press(0) is False
    button.press()
    assert button.is_pressed()
    button.release()
    assert not button.is_pressed()
    button.cleanup()
    assert button.cleaned
    led = FakeLed()
    led.set(True)
    led.set(True)
    assert led.history == [True]
    led.cleanup()
    assert not led.on and led.cleaned
    speaker = FakeSpeaker()
    clip = Clip(np.zeros(10, dtype=np.int16), 16000)
    assert speaker.play(clip, lambda: 1.0, threading.Event()) is True
    assert speaker.played == [clip]
    speaker.fail = True
    assert speaker.play(clip, lambda: 1.0, threading.Event()) is False
    microphone = FakeMicrophone(np.ones(1600, dtype=np.int16) * 500)
    assert microphone.record(lambda chunk: True, 0.2)[:4] == b"RIFF"
    assert microphone.opened == 1
    microphone.fail = True
    with pytest.raises(MicrophoneError):
        microphone.record(lambda chunk: True, 1.0)
    display = FakeDisplay(connected=False)
    display.set_brightness(20)
    display.set_power(False)
    assert display.brightness == 20 and display.powered is False


def test_button_light_patterns_and_safety():
    led = FakeLed()
    light = Light(led, enabled=True)
    try:
        light.set("recording")
        assert led.on is True
        light.set("off")
        assert led.on is False
        light.set("thinking")
        time.sleep(0.02)
        assert light.pattern == "thinking"
        light.set("off")
        with pytest.raises(ValueError):
            light.set("party")
    finally:
        light.close()
    assert led.cleaned
    led2 = FakeLed()
    light2 = Light(led2, enabled=False)
    light2.set("thinking")
    assert light2.pattern == "off" and not led2.on
    light2.close()
