"""Records 3 seconds from the microphone, saves test_recording.wav, and plays it back."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from yamper import audio


def main():
    print("testing mic... recording 3s of audio")
    wav = audio.record_seconds(3)
    if not wav:
        print("mic test failed")
        return

    audio.save_wav(wav, "test_recording.wav")
    print("playing it back...")
    audio.play_wav_bytes(wav)
    print("done!")


if __name__ == "__main__":
    main()
