"""Compare local wake detectors on mono 16 kHz PCM fixtures, never a live microphone."""

import argparse
import json
import wave
from pathlib import Path
from time import process_time

import numpy as np
from yamper import wake

RATE = 16000
FIXTURES = Path(__file__).resolve().parents[1] / "software/tests/data"


def measure(phrase: str, path: Path) -> dict[str, int | float | None]:
    if phrase == wake.YAMPER and wake.config.MIC_SAMPLE_RATE != RATE:
        raise ValueError("Set MIC_SAMPLE_RATE=16000 for the Yamper wake benchmark.")
    detector = wake.load_detector(phrase)
    with wave.open(str(path)) as source:
        if (source.getframerate(), source.getnchannels(), source.getsampwidth()) != (RATE, 1, 2):
            raise ValueError("Use mono 16 kHz signed 16-bit WAV files.")
        quiet = np.zeros(12800, dtype=np.int16)
        found = None
        frames = 0
        cpu = 0.0

        def feed(pcm: np.ndarray) -> None:
            nonlocal found, frames, cpu
            start = process_time()
            detected = detector.heard(pcm)
            cpu += process_time() - start
            frames += len(pcm)
            if detected and found is None:
                found = round((frames - len(quiet)) * 1000 / RATE)

        for chunk in np.split(quiet, 8):
            feed(chunk)
        while data := source.readframes(1600):
            feed(np.frombuffer(data, dtype="<i2"))
        for chunk in np.split(quiet, 8):
            feed(chunk)
    return {"first_hit_ms": found, "cpu_ms_per_second": round(cpu * 1000 * RATE / frames, 2)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phrase", choices=[wake.YAMPER, *wake.PHRASES], action="append")
    parser.add_argument("wav", type=Path, nargs="*")
    args = parser.parse_args()
    paths = args.wav or [FIXTURES / f"{name}.wav" for name in ("hey_yamper", "hey_jarvis")]
    for phrase in args.phrase or (wake.YAMPER, "hey jarvis"):
        for index, path in enumerate(paths, 1):
            print(json.dumps({"phrase": phrase, "sample": index, **measure(phrase, path)}))


if __name__ == "__main__":
    main()
