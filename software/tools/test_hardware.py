"""Runs the full guided hardware test: eyes, button, speaker, mic, and API."""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from yamper import audio
from yamper import config
from yamper.button import Button
from yamper.eyes import Eyes
from yamper.hardware import FakeButton, FakeDisplay

problems = []


def problem(message):
    print("PROBLEM:", message)
    problems.append(message)


def test_eyes():
    print("\n1. Testing OLED Screens...")
    eyes = Eyes()
    eyes.start()
    eyes.set_state("boot")
    time.sleep(2)
    eyes.set_state("idle")
    if isinstance(eyes.left, FakeDisplay) or isinstance(eyes.right, FakeDisplay):
        problem("an OLED was not found, see the message above")
    print("Eyes should be displaying idle animation.")
    return eyes


def test_button():
    print("\n2. Testing Button & LED...")
    button = Button()
    if isinstance(button.input, FakeButton):
        sys.exit("PROBLEM: GPIO is not available, cannot continue without the button.")
    button.set_led(True)
    print("Press the button to continue...")
    button.wait_for_press(timeout=None)
    button.set_led(False)
    print("Button pressed!")
    return button


def test_speaker(eyes):
    print("\n3. Testing Speaker...")
    eyes.set_state("speaking")
    if not audio.play_tone(440, 1.0, 0.5):
        problem("the tone could not be played")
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
        if not audio.play_wav_bytes(wav_bytes):
            problem("the recording could not be played back")
        eyes.set_state("idle")
    else:
        problem("microphone recording failed or was too short")


def test_api(eyes):
    print("\n5. Testing API Connection...")
    try:
        config.validate_api_keys(config.load_config())
    except config.ConfigError as exc:
        problem(f"API test skipped: {exc}")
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
            if not audio.play_mp3_bytes(mp3):
                problem("the spoken reply could not be played")
        else:
            problem("TTS failed")
    else:
        problem("chat API failed")


def main():
    print("=== Yamper Hardware Test ===")
    eyes = test_eyes()
    button = test_button()
    test_speaker(eyes)
    test_microphone(eyes, button)
    test_api(eyes)

    print(f"\nTest complete with {len(problems)} problem(s). Cleaning up...")
    eyes.set_state("sleep")
    time.sleep(1)
    eyes.stop()
    button.cleanup()
    print("Done.")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
