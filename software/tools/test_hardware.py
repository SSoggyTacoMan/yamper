"""Runs the full guided hardware test: eyes, button, speaker, mic, and API."""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from yamper import audio
from yamper import config
from yamper.button import Button
from yamper.eyes import Eyes


def test_eyes():
    print("\n1. Testing OLED Screens...")
    eyes = Eyes()
    eyes.start()
    eyes.set_state("boot")
    time.sleep(2)
    eyes.set_state("idle")
    print("Eyes should be displaying idle animation.")
    return eyes


def test_button():
    print("\n2. Testing Button & LED...")
    button = Button()
    button.set_led(True)
    print("Press the button to continue...")
    button.wait_for_press(timeout=None)
    button.set_led(False)
    print("Button pressed!")
    return button


def test_speaker(eyes):
    print("\n3. Testing Speaker...")
    eyes.set_state("speaking")
    audio.play_tone(440, 1.0, 0.5)
    eyes.set_state("idle")


def test_microphone(eyes, button):
    print("\n4. Testing Microphone...")
    print("Hold the button and speak into the microphone (up to 5 seconds)...")
    button.set_led(True)
    button.wait_for_press(timeout=None)
    button.set_led(False)

    eyes.set_state("listening")
    wav_bytes = audio.record_while_pressed(button.is_pressed, max_seconds=5.0)
    eyes.set_state("idle")

    if wav_bytes:
        print("Playing back recorded audio...")
        eyes.set_state("speaking")
        audio.play_wav_bytes(wav_bytes)
        eyes.set_state("idle")
    else:
        print("Microphone recording failed or was too short.")


def test_api(eyes):
    print("\n5. Testing API Connection...")
    if config.LLM_PROVIDER == "openrouter":
        has_key = not config.is_placeholder_secret(config.OPENROUTER_API_KEY)
    elif config.LLM_PROVIDER == "hackclub":
        has_key = not config.is_placeholder_secret(config.HACKCLUB_API_KEY)
    else:
        has_key = not config.is_placeholder_secret(config.OPENAI_API_KEY)

    if not has_key:
        print("Skipping API test (no valid API key found).")
        return

    eyes.set_state("thinking")
    print("Sending test message 'say hello in one short sentence' to LLM...")
    reply, _ = audio.chat("say hello in one short sentence")
    if reply:
        print("Reply:", reply)
        eyes.set_state("speaking")
        mp3 = audio.text_to_speech(reply)
        if mp3:
            print("Playing TTS reply...")
            audio.play_mp3_bytes(mp3)
        else:
            print("TTS failed.")
    else:
        print("Chat API failed.")


def main():
    print("=== Yamper Hardware Test ===")
    eyes = test_eyes()
    button = test_button()
    test_speaker(eyes)
    test_microphone(eyes, button)
    test_api(eyes)

    print("\nTest complete! Cleaning up...")
    eyes.set_state("sleep")
    time.sleep(1)
    eyes.stop()
    button.cleanup()
    print("Done.")


if __name__ == "__main__":
    main()
