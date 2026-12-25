"""Compatibility button facade over the hardware interfaces.

New code should use :mod:`yamper.hardware` directly (separate button input and
LED interfaces). This facade keeps manual tools and older imports working.
"""

from __future__ import annotations

import sys

from .hardware import (
    ButtonInput,
    FakeButton,
    FakeLed,
    GpioButton,
    GpioLed,
    Led,
)

try:
    import RPi.GPIO as GPIO  # type: ignore  # noqa: F401

    has_gpio = True
except Exception as exc:
    has_gpio = False
    if sys.platform.startswith("linux"):
        print(f"WARNING: GPIO unavailable ({exc}); the button and LED will not work")


class Button:
    def __init__(self, input: ButtonInput | None = None, led: Led | None = None):
        if input is None:
            input = GpioButton() if has_gpio else FakeButton()
        if led is None:
            led = GpioLed() if has_gpio else FakeLed()
        self.input = input
        self.led = led
        self.set_led(False)

    def wait_for_press(self, timeout=None):
        return self.input.wait_for_press(timeout)

    def is_pressed(self):
        return self.input.is_pressed()

    def set_led(self, on):
        self.led.set(on)

    def cleanup(self):
        self.set_led(False)
        self.input.cleanup()
        self.led.cleanup()
