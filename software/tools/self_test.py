"""Checks the whole robot: config, network, OLEDs, button, sound, battery and permissions.

Runs the same checks as ``python -m yamper --doctor --hardware`` and then tests the
speaker and microphone for real. Exits 1 if anything fails; missing hardware is a
failure, never a silent fallback.
"""

from __future__ import annotations

import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from yamper import diagnostics, dsp, sounds  # noqa: E402
from yamper.hardware import SoundDeviceMicrophone, SoundDeviceSpeaker  # noqa: E402

SILENT_PEAK = 50


def check_speaker() -> str:
    speaker = SoundDeviceSpeaker()
    clip = sounds.render("boot")
    used = [0.0]

    def gain() -> float:
        used[0] += 1
        return 0.5

    try:
        ok = speaker.play(clip, gain, threading.Event())
    finally:
        speaker.release()
    if not ok:
        raise RuntimeError("the tone could not be played")
    return "Beep sent to the speaker (did you hear it?)"


def check_microphone() -> str:
    print("Recording for 2 seconds, please speak...")
    microphone = SoundDeviceMicrophone()
    chunks = {"count": 0}

    def keep_going(chunk) -> bool:
        if chunk is not None:
            chunks["count"] += 1
        return chunks["count"] < 20

    wav = microphone.record(keep_going, 2.0)
    if not wav:
        raise RuntimeError("recording failed")
    peak = int(abs(dsp.decode(wav).samples.astype("int32")).max(initial=0))
    if peak < SILENT_PEAK:
        raise RuntimeError(f"recording was silent (peak {peak}); check the microphone")
    return f"Microphone recorded sound (peak {peak})"


def main() -> int:
    report = diagnostics.run_checks(hardware=True)
    print(diagnostics.format_report(report))
    extra_failed = False
    for name, check in (("speaker", check_speaker), ("microphone", check_microphone)):
        try:
            print(f"[OK  ] {name}: {check()}")
        except Exception as exc:
            extra_failed = True
            print(f"[FAIL] {name}: {exc}")
    return 0 if report["ok"] and not extra_failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
