"""Sends a short chat prompt and plays the TTS reply using the configured provider."""

import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from yamper import config  # noqa: E402
from yamper.hardware import SoundDeviceSpeaker  # noqa: E402
from yamper.providers import CloudAI  # noqa: E402


def main() -> int:
    print(f"testing {config.LLM_PROVIDER} api with model {config.CHAT_MODEL}...")
    try:
        config.validate_api_keys(config.load_config())
    except config.ConfigError as exc:
        print(exc)
        return 1
    ai = CloudAI()
    print("asking it to say hello")
    reply = "".join(ai.stream([{"role": "user", "content": "say hello in one short sentence"}]))
    if not reply:
        print("chat failed")
        return 1
    print("reply:", reply)
    print("converting to speech...")
    clip = ai.speak(reply)
    print("playing audio...")
    speaker = SoundDeviceSpeaker()
    try:
        ok = speaker.play(clip, lambda: 0.7, threading.Event())
    finally:
        speaker.release()
    print("done!" if ok else "playback failed")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
