"""Runs the full guided hardware test: eyes, button, speaker, mic, and API."""

import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from yamper import config, dsp, sounds  # noqa: E402
from yamper.eyes import Eyes  # noqa: E402
from yamper.hardware import (  # noqa: E402
    FakeButton,
    GpioButton,
    GpioLed,
    SoundDeviceMicrophone,
    SoundDeviceSpeaker,
)
from yamper.providers import CloudAI  # noqa: E402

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
    if not (eyes.left.connected and eyes.right.connected):
        problem("an OLED was not found, see the message above")
    print("Eyes should be displaying idle animation.")
    return eyes


def test_button():
    print("\n2. Testing Button & LED...")
    try:
        button = GpioButton()
        led = GpioLed()
    except Exception as exc:
        sys.exit(f"PROBLEM: GPIO is not available ({exc}), cannot continue without the button.")
    if isinstance(button, FakeButton):
        sys.exit("PROBLEM: GPIO is not available, cannot continue without the button.")
    led.set(True)
    print("Press the button to continue...")
    button.wait_for_press(timeout=None)
    led.set(False)
    print("Button pressed!")
    return button, led


def test_speaker(eyes):
    print("\n3. Testing Speaker...")
    eyes.set_state("speaking")
    speaker = SoundDeviceSpeaker()
    try:
        if not speaker.play(sounds.render("boot"), lambda: 0.8, threading.Event()):
            problem("the tone could not be played")
    finally:
        speaker.release()
    eyes.set_state("idle")


def test_microphone(eyes, button, led):
    print("\n4. Testing Microphone...")
    print("Hold the button and speak into the microphone (up to 5 seconds)...")
    led.set(True)
    button.wait_for_press(timeout=None)
    led.set(False)
    eyes.set_state("listening")
    started = time.monotonic()

    def keep_going(chunk):
        if chunk is None:
            return True
        return button.is_pressed() and time.monotonic() - started < 5.0

    wav_bytes = SoundDeviceMicrophone().record(keep_going, 5.0)
    eyes.set_state("idle")
    if not wav_bytes:
        problem("microphone recording failed or was too short")
        return
    print("Playing back recorded audio...")
    eyes.set_state("speaking")
    speaker = SoundDeviceSpeaker()
    try:
        if not speaker.play(dsp.decode(wav_bytes), lambda: 0.7, threading.Event()):
            problem("the recording could not be played back")
    finally:
        speaker.release()
    eyes.set_state("idle")


def test_api(eyes):
    print("\n5. Testing API Connection...")
    try:
        config.validate_api_keys(config.load_config())
    except config.ConfigError as exc:
        problem(f"API test skipped: {exc}")
        return
    eyes.set_state("thinking")
    print("Sending test message 'say hello in one short sentence' to LLM...")
    ai = CloudAI()
    try:
        reply = "".join(ai.stream([{"role": "user", "content": "say hello in one short sentence"}]))
    except Exception as exc:
        problem(f"chat API failed: {type(exc).__name__}")
        return
    if not reply:
        problem("chat API failed")
        return
    print("Reply:", reply)
    eyes.set_state("speaking")
    try:
        clip = ai.speak(reply)
    except Exception as exc:
        problem(f"TTS failed: {type(exc).__name__}")
        return
    speaker = SoundDeviceSpeaker()
    try:
        if not speaker.play(clip, lambda: 0.7, threading.Event()):
            problem("the spoken reply could not be played")
    finally:
        speaker.release()


def main():
    print("=== Yamper Hardware Test ===")
    eyes = test_eyes()
    button, led = test_button()
    test_speaker(eyes)
    test_microphone(eyes, button, led)
    test_api(eyes)
    print(f"\nTest complete with {len(problems)} problem(s). Cleaning up...")
    eyes.set_state("goodbye")
    time.sleep(1)
    eyes.stop()
    led.cleanup()
    button.cleanup()
    print("Done.")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
