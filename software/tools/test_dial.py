"""Prints every click and press of the dial."""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from yamper.dial import Dial  # noqa: E402
from yamper.hardware import KernelDial  # noqa: E402


def main() -> int:
    print("turn, press and hold the dial... press Ctrl+C to quit")
    dial = Dial(KernelDial())
    total = 0
    try:
        while True:
            moved = dial.read()
            if moved.clicks:
                total += moved.clicks
                print(f"{moved.clicks:+d} clicks, {total} together")
            if moved.tapped:
                print("pressed")
            if moved.held:
                print("held")
            time.sleep(0.02)
    except KeyboardInterrupt:
        print("done")
    finally:
        dial.cleanup()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
