"""Cycles every eye state on both OLED displays for a couple of seconds each."""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from yamper.eyes import Eyes  # noqa: E402
from yamper.face import EMOTIONS, SCREENS, STATES  # noqa: E402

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


def main() -> int:
    print("testing screens... press Ctrl+C to stop")
    eyes = Eyes()
    eyes.start()
    try:
        for state in sorted(STATES) + sorted(SCREENS):
            print("showing:", state)
            eyes.set_state(state, **SAMPLE.get(state, {}))
            time.sleep(1.5)
        for emotion in EMOTIONS:
            print("showing emotion:", emotion)
            eyes.set_emotion(emotion)
            eyes.set_state("speaking")
            time.sleep(1.0)
        print("going back to idle")
        eyes.set_state("idle")
        time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        eyes.stop()
    print("done")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
