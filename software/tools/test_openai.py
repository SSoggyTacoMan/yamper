"""Sends a short chat prompt and plays the TTS reply using the configured provider."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from yamper import audio
from yamper import config


def main():
    print(f"testing {config.LLM_PROVIDER} api with model {config.CHAT_MODEL}...")
    try:
        config.validate_api_keys(config.load_config())
    except config.ConfigError as exc:
        print(exc)
        return

    print("asking it to say hello")
    reply, _ = audio.chat("say hello in one short sentence")
    if not reply:
        print("chat failed")
        return

    print("reply:", reply)
    print("converting to speech...")

    mp3 = audio.text_to_speech(reply)
    if not mp3:
        print("tts failed")
        return

    print("playing audio...")
    audio.play_mp3_bytes(mp3)
    print("done!")


if __name__ == "__main__":
    main()
