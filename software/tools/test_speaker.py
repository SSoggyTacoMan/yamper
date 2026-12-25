"""Plays a 2-second 440 Hz tone on the speaker."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from yamper import audio


def main():
    print("testing speaker... playing tone for 2s")
    audio.play_tone(440, 2.0, 0.5)
    print("done!")


if __name__ == "__main__":
    main()
