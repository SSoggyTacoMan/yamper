"""Records a few seconds from the microphone, saves test_recording.wav, and plays it back."""

import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from yamper import dsp  # noqa: E402
from yamper.hardware import SoundDeviceMicrophone, SoundDeviceSpeaker  # noqa: E402


def main() -> int:
    print("testing mic... recording 3s of audio")
    microphone = SoundDeviceMicrophone()
    chunks = {"count": 0}

    def keep_going(chunk) -> bool:
        if chunk is not None:
            chunks["count"] += 1
        return chunks["count"] < 30

    wav = microphone.record(keep_going, 3.0)
    if not wav:
        print("mic test failed")
        return 1
    Path("test_recording.wav").write_bytes(wav)
    print("playing it back...")
    speaker = SoundDeviceSpeaker()
    ok = speaker.play(dsp.decode(wav), lambda: 0.7, threading.Event())
    speaker.release()
    print("done!" if ok else "playback failed")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
