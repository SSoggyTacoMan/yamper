"""Plays a 2-second 440 Hz tone on the speaker."""

import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from yamper import sounds  # noqa: E402
from yamper.hardware import SoundDeviceSpeaker  # noqa: E402


def main() -> int:
    print("testing speaker... playing tone for 2s")
    speaker = SoundDeviceSpeaker()
    try:
        ok = speaker.play(sounds.render("listen"), lambda: 0.8, threading.Event())
    finally:
        speaker.release()
    print("done!" if ok else "speaker test failed")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
