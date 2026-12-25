"""Prints button press/release events and toggles the button LED."""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from yamper.hardware import GpioButton, GpioLed  # noqa: E402


def main() -> int:
    print("testing button... press Ctrl+C to quit")
    button = GpioButton()
    led = GpioLed()
    count = 0
    try:
        while True:
            led.set(False)
            if button.wait_for_press(1):
                count += 1
                print(f"pressed {count} times!")
                led.set(True)
                while button.is_pressed():
                    time.sleep(0.05)
                print("released")
    except KeyboardInterrupt:
        print("done")
    finally:
        led.cleanup()
        button.cleanup()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
