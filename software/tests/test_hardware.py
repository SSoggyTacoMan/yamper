import io
import time

from PIL import Image

from yamper import config
from yamper.button import Button
from yamper.eyes import Eyes
from yamper.hardware import (
    FakeButton,
    FakeDisplay,
    FakeLed,
    FakeMicrophone,
    FakeSpeaker,
    GpioButton,
    TerminalDisplay,
    TerminalLed,
    TerminalEyeRenderer,
    make_silence_wav,
    make_terminal_displays,
)


def test_fake_hardware_interfaces():
    display = FakeDisplay()
    img = Image.new("1", (config.OLED_WIDTH, config.OLED_HEIGHT), 1)
    display.display(img)
    display.hide()
    display.show()
    assert display.display_calls == 1
    assert display.last_image is not None
    assert display.shown is True

    button = FakeButton()
    button.queue_press(True)
    assert button.wait_for_press(timeout=1.0) is True
    assert button.wait_calls == [1.0]

    led = FakeLed()
    led.set(True)
    assert led.is_on is True
    assert led.history == [True]

    mic = FakeMicrophone()
    assert mic.record_while_pressed(lambda: True, 2.0) == mic.wav_bytes
    assert mic.record_seconds(1.0) == mic.wav_bytes
    assert mic.record_calls == [(2.0, True)]
    assert mic.record_seconds_calls == [1.0]
    assert make_silence_wav().startswith(b"RIFF")

    speaker = FakeSpeaker()
    assert speaker.play_audio(make_silence_wav()) is True
    assert speaker.play_tone(440, 0.5, 0.2) is True
    assert speaker.audio_calls
    assert speaker.tone_calls == [(440, 0.5, 0.2)]
    failing = FakeSpeaker(fail=True)
    assert failing.play_audio(b"x") is False


def test_button_facade_uses_injected_interfaces():
    input_button = FakeButton()
    led = FakeLed()
    button = Button(input=input_button, led=led)
    assert button.is_pressed() is False
    assert led.on is False
    button.set_led(True)
    assert led.on is True
    button.cleanup()
    assert input_button.cleaned is True
    assert led.cleaned is True
    assert led.on is False


def test_eyes_accepts_injected_displays_and_renders_state():
    left = FakeDisplay()
    right = FakeDisplay()
    eyes = Eyes(left, right)
    eyes.start()
    try:
        eyes.set_state("thinking")
        deadline = time.time() + 2.0
        while left.display_calls == 0 and time.time() < deadline:
            time.sleep(0.02)
    finally:
        eyes.stop()
    assert eyes.state == "thinking"
    assert left.display_calls > 0
    assert right.display_calls > 0


def test_terminal_displays_render_shared_frame_without_hardware():
    stream = io.StringIO()
    left, right = make_terminal_displays(stream=stream)
    assert isinstance(left, TerminalDisplay) and isinstance(right, TerminalDisplay)
    left.display(Image.new("1", (config.OLED_WIDTH, config.OLED_HEIGHT), 1))
    right.display(Image.new("1", (config.OLED_WIDTH, config.OLED_HEIGHT), 0))
    output = stream.getvalue()
    assert "█" in output
    renderer = TerminalEyeRenderer(stream=io.StringIO())
    renderer.update("left", Image.new("1", (config.OLED_WIDTH, config.OLED_HEIGHT), 0))
    assert "█" not in renderer.last_output


def test_terminal_led_prints_changes_only():
    stream = io.StringIO()
    led = TerminalLed(stream=stream)
    led.set(True)
    led.set(True)
    led.set(False)
    assert stream.getvalue() == "[led] on\n[led] off\n"


class FakeGpio:
    """GPIO without edge detection: any wait_for_edge call is an AttributeError."""

    BCM, IN, PUD_UP, LOW, HIGH = "bcm", "in", "up", 0, 1

    def __init__(self, levels):
        self.levels = list(levels)

    def setwarnings(self, _on):
        pass

    def setmode(self, _mode):
        pass

    def setup(self, *_args, **_kwargs):
        pass

    def input(self, _pin):
        return self.levels.pop(0) if len(self.levels) > 1 else self.levels[0]


def test_gpio_button_detects_press_without_edge_detection():
    assert GpioButton(gpio=FakeGpio([1, 1, 0])).wait_for_press(timeout=1.0) is True
    assert GpioButton(gpio=FakeGpio([1])).wait_for_press(timeout=0.03) is False


def test_gpio_button_ignores_bounce_and_requires_release_between_presses():
    assert GpioButton(gpio=FakeGpio([0, 1])).wait_for_press(timeout=0.05) is False

    gpio = FakeGpio([0])
    button = GpioButton(gpio=gpio)
    assert button.wait_for_press(timeout=1.0) is True
    assert button.wait_for_press(timeout=0.05) is False  # still held
    gpio.levels = [1, 0]
    assert button.wait_for_press(timeout=1.0) is True


def test_setup_text_is_not_mirrored_on_the_right_eye():
    left, right = FakeDisplay(), FakeDisplay()
    eyes = Eyes(left, right)
    eyes.set_state("wifi_setup")
    eyes.start()
    deadline = time.time() + 2.0
    while right.display_calls == 0 and time.time() < deadline:
        time.sleep(0.01)
    eyes.stop()
    assert left.images[0].tobytes() == right.images[0].tobytes()
