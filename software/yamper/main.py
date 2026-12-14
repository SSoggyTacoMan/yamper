import argparse
import signal
import subprocess
import sys
import time

from . import audio
from . import config
from . import wifi
from . import wifi_setup
from .button import Button
from .eyes import Eyes
from .hardware import (
    FakeMicrophone,
    FakeSpeaker,
    KeyboardButton,
    TerminalLed,
    create_microphone,
    create_speaker,
    make_terminal_displays,
)
from .simulate import MockAI


class _ButtonLedAdapter:
    """Adapt the legacy button.set_led API to the small Led interface."""

    def __init__(self, button):
        self.button = button

    def set(self, on):
        self.button.set_led(on)

    def cleanup(self):
        pass


def _set_led(led, on):
    if hasattr(led, "set"):
        led.set(on)
    elif hasattr(led, "set_led"):
        led.set_led(on)


def cleanup(eyes, *devices):
    print("cleaning up hardware...")
    eyes.set_state("sleep")
    time.sleep(0.5)
    eyes.stop()
    for device in devices:
        if device is not None and hasattr(device, "cleanup"):
            try:
                device.cleanup()
            except Exception:
                pass
    print("bye!")


def _fail(eyes, button, message, history):
    """Shared failure path: show error briefly, reset eyes/idle and LED on."""
    print(message)
    eyes.set_state("error")
    time.sleep(2.0)
    eyes.set_state("idle")
    _set_led(button, True)
    return history


def process_audio_interaction(
    eyes, button, history, *, led=None, microphone=None, speaker=None, ai=None
):
    if led is None:
        led = _ButtonLedAdapter(button) if hasattr(button, "set_led") else button

    record_fn = (
        microphone.record_while_pressed
        if microphone is not None
        else audio.record_while_pressed
    )
    transcribe_fn = ai.transcribe if ai is not None else audio.transcribe
    chat_fn = ai.chat if ai is not None else audio.chat
    tts_fn = ai.text_to_speech if ai is not None else audio.text_to_speech
    if speaker is not None:
        play_fn = speaker.play_audio
    else:
        play_fn = audio.play_mp3_bytes

    print("button pressed, listening...")
    _set_led(led, False)
    eyes.set_state("listening")
    time.sleep(0.15)

    press_start = time.time()
    shutdown_requested = [False]

    def check_button():
        if not button.is_pressed():
            return False
        if time.time() - press_start >= config.SHUTDOWN_HOLD_SECONDS:
            shutdown_requested[0] = True
            return False
        return True

    wav_bytes = record_fn(check_button)

    if shutdown_requested[0]:
        return "SHUTDOWN"

    if not wav_bytes:
        return _fail(eyes, led, "audio capture failed :(", history)

    print("thinking...")
    eyes.set_state("thinking")

    text = transcribe_fn(wav_bytes)
    if not text:
        return _fail(eyes, led, "couldn't understand that", history)

    print("user said:", text)
    reply, history = chat_fn(text, history)

    if not reply:
        return _fail(eyes, led, "llm failed", history)

    print("yamper says:", reply)
    audio_data = tts_fn(reply)

    if not audio_data:
        return _fail(eyes, led, "tts failed", history)

    print("speaking...")
    eyes.set_state("speaking")
    if not play_fn(audio_data):
        return _fail(eyes, led, "playback failed", history)

    eyes.set_state("idle")
    _set_led(led, True)
    print("done, back to idle")
    return history


def check_force_setup(button):
    if not button.is_pressed():
        return False
    print(
        f"button is held, waiting {config.WIFI_SETUP_FORCE_HOLD_SECONDS}s "
        "to check for force setup..."
    )
    start_hold = time.time()
    while button.is_pressed():
        if time.time() - start_hold >= config.WIFI_SETUP_FORCE_HOLD_SECONDS:
            print("force setup triggered!")
            return True
        time.sleep(0.1)
    return False


def handle_wifi_setup(eyes, force_setup, is_running_func):
    if is_running_func():
        print("checking internet...")
    internet_working = wifi.internet_ok()
    if not internet_working:
        # Distinct offline eyes state while setup is needed; internet_ok has
        # explicit timeout + retry so startup cannot hang on the check.
        eyes.set_state("wifi_error")

    while is_running_func() and (force_setup or not internet_working):
        if force_setup:
            print("force setup requested.")
        else:
            print("no internet, entering setup mode...")

        success = wifi_setup.run_setup_mode(eyes)
        if success:
            force_setup = False
            print("setup complete, checking internet again...")
            internet_working = wifi.internet_ok()
            if not internet_working:
                eyes.set_state("wifi_error")
        else:
            print("setup mode failed or aborted, retrying in a moment...")
            time.sleep(2)


def check_api_keys(eyes):
    try:
        config.validate_api_keys(config.load_config())
    except config.ConfigError as exc:
        print(f"ERROR: {exc}")
        eyes.set_state("error")
        time.sleep(5)
        eyes.stop()
        sys.exit(1)


def _install_signal_handlers(set_running_false):
    import threading

    if threading.current_thread() is not threading.main_thread():
        return

    def on_exit(signum, frame):
        print(f"\ngot signal {signum}, stopping...")
        set_running_false()

    signal.signal(signal.SIGTERM, on_exit)
    signal.signal(signal.SIGINT, on_exit)


def _run_simulate(fake_audio=False):
    print("starting yamper in simulate mode...")
    print(
        "simulate: press Enter/Space to talk (hold to simulate long press), "
        "q or Ctrl+C to quit; AI is mocked"
    )
    left, right = make_terminal_displays()
    eyes = Eyes(left, right)
    eyes.start()
    eyes.set_state("boot")
    time.sleep(0.5)
    eyes.set_state("idle")

    button = KeyboardButton()
    led = TerminalLed()
    microphone = FakeMicrophone() if fake_audio else create_microphone("simulate")
    speaker = FakeSpeaker() if fake_audio else create_speaker("simulate")
    ai = MockAI()
    history = []

    running = True

    def stop():
        nonlocal running
        running = False

    _install_signal_handlers(stop)
    led.set(True)
    print("simulate ready.")

    try:
        while running and not button.closed:
            if not button.wait_for_press(timeout=0.5):
                continue
            res = process_audio_interaction(
                eyes,
                button,
                history,
                led=led,
                microphone=microphone,
                speaker=speaker,
                ai=ai,
            )
            if res == "SHUTDOWN":
                print(
                    "long press detected: simulated shutdown requested "
                    "(not powering off this computer)"
                )
                eyes.set_state("sleep")
                time.sleep(0.5)
                break
            history = res
    except KeyboardInterrupt:
        print("\nstopping...")
    finally:
        cleanup(eyes, button, led)


def run_robot(simulate=False, fake_audio=False):
    if simulate:
        _run_simulate(fake_audio=fake_audio)
        return

    print("starting yamper...")

    eyes = Eyes()
    eyes.start()
    eyes.set_state("boot")
    time.sleep(1.5)

    if not audio.has_sd and sys.platform != "darwin":
        print("WARNING: sounddevice not found! Audio will not work.")

    button_facade = Button()
    button = button_facade.input
    led = button_facade.led
    history = []

    running = True

    def stop():
        nonlocal running
        running = False

    _install_signal_handlers(stop)

    force_setup = check_force_setup(button)
    handle_wifi_setup(eyes, force_setup, lambda: running)

    if not running:
        cleanup(eyes, button, led)
        return

    check_api_keys(eyes)

    print("wifi ok! yamper is ready.")
    eyes.set_state("idle")
    _set_led(led, True)

    while running:
        if not button.wait_for_press(timeout=1.0):
            continue

        res = process_audio_interaction(eyes, button, history, led=led)
        if res == "SHUTDOWN":
            print("long press detected! initiating shutdown...")
            eyes.set_state("sleep")
            time.sleep(1.0)
            subprocess.run(["sudo", "shutdown", "-h", "now"])
            running = False
            break
        history = res

    cleanup(eyes, button, led)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m yamper")
    parser.add_argument(
        "--simulate",
        action="store_true",
        help="run on a laptop with keyboard button, laptop audio and terminal eyes",
    )
    parser.add_argument(
        "--fake-audio",
        action="store_true",
        help="with --simulate: use fake microphone/speaker instead of laptop audio",
    )
    args = parser.parse_args(argv)
    if args.fake_audio and not args.simulate:
        parser.error("--fake-audio requires --simulate")
    run_robot(simulate=args.simulate, fake_audio=args.fake_audio)


if __name__ == "__main__":
    main()
