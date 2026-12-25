import argparse
import queue
import signal
import sys
import threading
import time

from . import audio
from . import battery
from . import config
from . import power
from . import wifi
from . import wifi_setup
from .observability import init_sentry
from .button import Button
from .eyes import Eyes
from .hardware import (
    FakeMicrophone,
    FakeSpeaker,
    KeyboardButton,
    PlaybackResult,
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
    """Shared failure path: show error briefly, reset eyes/idle and LED off."""
    print(message)
    eyes.set_state("error")
    time.sleep(2.0)
    eyes.set_state("idle")
    _set_led(button, False)
    return history


def _log_transcript(prefix, text):
    """Transcripts are private by default; opt in with DEBUG_LOG_TRANSCRIPTS=1."""
    if config.DEBUG_LOG_TRANSCRIPTS:
        print(prefix, text)


_TTS_ERROR = object()


def _timed_playback_fn(speaker):
    if speaker is None:
        return audio.play_audio_timed
    if hasattr(speaker, "play_audio_timed"):
        return speaker.play_audio_timed

    def fallback(audio_bytes):
        start = time.perf_counter()
        ok = speaker.play_audio(audio_bytes)
        return PlaybackResult(
            ok=ok,
            decode_ms=0.0,
            play_ms=(time.perf_counter() - start) * 1000.0,
        )

    return fallback


def _emit_timing(timings, outcome):
    """Emit all per-stage timings as one journald-friendly line."""
    fields = [
        f"outcome={outcome}",
        f"record_ms={timings.get('record_ms', 0.0):.1f}",
        f"stt_ms={timings.get('stt_ms', 0.0):.1f}",
        f"llm_ms={timings.get('llm_ms', 0.0):.1f}",
        f"tts_ms={timings.get('tts_ms', 0.0):.1f}",
        f"decode_ms={timings.get('decode_ms', 0.0):.1f}",
        f"play_ms={timings.get('play_ms', 0.0):.1f}",
        f"total_ms={timings.get('total_ms', 0.0):.1f}",
        f"segments={timings.get('segments', 0)}",
    ]
    print("YAMPER_TIMING " + " ".join(fields), flush=True)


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
    tts_fn = ai.text_to_speech if ai is not None else audio.text_to_speech
    play_timed_fn = _timed_playback_fn(speaker)

    if ai is not None:
        stream_fn = getattr(ai, "stream_chat", None)
        if stream_fn is None:
            chat_fn = ai.chat

            def stream_fn(user_text, hist):
                reply, new_history = chat_fn(user_text, hist)
                if reply:
                    if new_history is not hist:
                        hist[:] = new_history
                    yield reply
    else:
        stream_fn = audio.stream_chat

    timings = {
        "record_ms": 0.0,
        "stt_ms": 0.0,
        "llm_ms": 0.0,
        "tts_ms": 0.0,
        "decode_ms": 0.0,
        "play_ms": 0.0,
        "segments": 0,
    }
    outcome = "ok"
    total_start = time.perf_counter()

    try:
        print("button pressed, listening...")
        _set_led(led, False)
        press_start = time.time()
        shutdown_requested = [False]

        if not button.is_pressed():
            print("button not held, not recording")
            eyes.set_state("idle")
            outcome = "not_held"
            return history

        eyes.set_state("listening")
        _set_led(led, True)  # recording indicator LED on only while listening/recording
        wav_bytes = None
        try:
            time.sleep(0.15)
            if not button.is_pressed():
                print("button not held, not recording")
                eyes.set_state("idle")
                outcome = "not_held"
                return history
            press_start = time.time()

            def check_button():
                if not button.is_pressed():
                    return False
                if time.time() - press_start >= config.SHUTDOWN_HOLD_SECONDS:
                    shutdown_requested[0] = True
                    return False
                return True

            record_start = time.perf_counter()
            wav_bytes = record_fn(check_button)
            timings["record_ms"] = (time.perf_counter() - record_start) * 1000.0
        finally:
            _set_led(led, False)

        if not wav_bytes:
            # A broken microphone must not take the long-press shutdown with it.
            while check_button():
                time.sleep(0.05)

        if shutdown_requested[0]:
            outcome = "shutdown"
            return "SHUTDOWN"

        if not wav_bytes:
            outcome = "mic_failed"
            return _fail(eyes, led, "audio capture failed :(", history)

        print("thinking...")
        eyes.set_state("thinking")

        stt_start = time.perf_counter()
        text = transcribe_fn(wav_bytes)
        timings["stt_ms"] = (time.perf_counter() - stt_start) * 1000.0
        if not text:
            outcome = "stt_failed"
            return _fail(eyes, led, "couldn't understand that", history)

        _log_transcript("user said:", text)

        sentence_queue = queue.Queue()
        audio_queue = queue.Queue()
        worker_lock = threading.Lock()
        worker_state = {
            "tts_ms": 0.0,
            "decode_ms": 0.0,
            "play_ms": 0.0,
            "segments": 0,
            "tts_error": None,
            "play_error": None,
            "speaking_started": False,
        }

        def tts_worker():
            while True:
                sentence = sentence_queue.get()
                if sentence is None:
                    audio_queue.put(None)
                    return
                t0 = time.perf_counter()
                audio_data = tts_fn(sentence)
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                if not audio_data:
                    with worker_lock:
                        worker_state["tts_error"] = "tts failed"
                    audio_queue.put(_TTS_ERROR)
                    return
                with worker_lock:
                    worker_state["tts_ms"] += elapsed_ms
                    worker_state["segments"] += 1
                audio_queue.put(audio_data)

        def playback_worker():
            while True:
                audio_data = audio_queue.get()
                if audio_data is None:
                    return
                if audio_data is _TTS_ERROR:
                    return
                if not worker_state["speaking_started"]:
                    worker_state["speaking_started"] = True
                    eyes.set_state("speaking")
                result = play_timed_fn(audio_data)
                with worker_lock:
                    worker_state["decode_ms"] += result.decode_ms
                    worker_state["play_ms"] += result.play_ms
                if not result.ok:
                    with worker_lock:
                        worker_state["play_error"] = "playback failed"
                    return

        tts_thread = threading.Thread(target=tts_worker, daemon=True)
        play_thread = threading.Thread(target=playback_worker, daemon=True)
        tts_thread.start()
        play_thread.start()

        splitter = audio.SentenceSplitter()
        reply_parts = []
        llm_start = time.perf_counter()
        stream_error = None
        try:
            for delta in stream_fn(text, history):
                if not delta:
                    continue
                reply_parts.append(delta)
                for sentence in splitter.feed(delta):
                    sentence_queue.put(sentence)
            for sentence in splitter.flush():
                sentence_queue.put(sentence)
        except Exception as exc:
            stream_error = exc
            print("llm failed:", exc)
        finally:
            timings["llm_ms"] = (time.perf_counter() - llm_start) * 1000.0
            sentence_queue.put(None)

        reply = "".join(reply_parts)
        if reply:
            _log_transcript("yamper says:", reply)

        tts_thread.join()
        play_thread.join()

        timings["tts_ms"] = worker_state["tts_ms"]
        timings["decode_ms"] = worker_state["decode_ms"]
        timings["play_ms"] = worker_state["play_ms"]
        timings["segments"] = worker_state["segments"]

        if not reply:
            outcome = "llm_failed"
            return _fail(eyes, led, "llm failed", history)
        if stream_error is not None and not reply_parts:
            outcome = "llm_failed"
            return _fail(eyes, led, "llm failed", history)
        if worker_state["tts_error"]:
            outcome = "tts_failed"
            return _fail(eyes, led, "tts failed", history)
        if worker_state["play_error"]:
            outcome = "playback_failed"
            return _fail(eyes, led, "playback failed", history)

        eyes.set_state("idle")
        _set_led(led, False)
        print("done, back to idle")
        return history
    finally:
        timings["total_ms"] = (time.perf_counter() - total_start) * 1000.0
        _emit_timing(timings, outcome)

def _speak_notice(text, speaker=None):
    audio_data = audio.text_to_speech(text)
    if not audio_data:
        return False
    if speaker is not None:
        return _timed_playback_fn(speaker)(audio_data).ok
    return audio.play_audio_timed(audio_data).ok


def handle_battery_check(watcher, eyes, now, *, speaker=None, shutdown_fn=None):
    """Poll battery and apply low/critical handling; returns check status."""
    status = watcher.check(now)
    if status == "low":
        battery.handle_battery_status(
            "low",
            eyes,
            speak_fn=lambda text: _speak_notice(text, speaker=speaker),
        )
    elif status == "critical":
        announced, watcher.critical_announced = watcher.critical_announced, True
        status = battery.handle_battery_status(
            "critical",
            eyes,
            speak_fn=None if announced else lambda text: _speak_notice(text, speaker=speaker),
            shutdown_fn=shutdown_fn or power.shutdown_now,
        )
        if status == "shutdown_failed":
            watcher.critical_handled = False  # try again at the next poll
    return status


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

        success = wifi_setup.run_setup_mode(eyes, is_running_func)
        if success:
            force_setup = False
            print("setup complete, checking internet again...")
            internet_working = wifi.internet_ok()
            if not internet_working:
                eyes.set_state("wifi_error")
        elif is_running_func():
            print("setup mode failed or aborted, retrying in a moment...")
            time.sleep(2)


def show_resting_eyes(eyes, online):
    """Between interactions, show idle eyes or the no-WiFi eyes when offline."""
    resting = "idle" if online else "wifi_error"
    if eyes.state != resting:
        eyes.set_state(resting)


def check_api_keys(eyes):
    try:
        config.validate_api_keys(config.load_config())
    except config.ConfigError as exc:
        print(f"ERROR: {exc}")
        eyes.set_state("error")
        time.sleep(5)
        eyes.stop()
        sys.exit(power.EXIT_CONFIG)


def _install_signal_handlers(set_running_false):
    import threading

    if threading.current_thread() is not threading.main_thread():
        return

    def on_exit(signum, frame):
        print(f"\ngot signal {signum}, stopping...")
        set_running_false()

    signal.signal(signal.SIGTERM, on_exit)
    signal.signal(signal.SIGINT, on_exit)


def _run_simulate(fake_audio=False, real_ai=False):
    print("starting yamper in simulate mode...")
    print(
        "simulate: press Enter/Space to talk (hold to simulate long press), "
        f"q or Ctrl+C to quit; AI is {'real (uses your API keys)' if real_ai else 'mocked'}"
    )
    left, right = make_terminal_displays()
    eyes = Eyes(left, right)
    eyes.start()
    eyes.set_state("boot")
    if real_ai:
        check_api_keys(eyes)
    time.sleep(0.5)
    eyes.set_state("idle")

    button = KeyboardButton()
    led = TerminalLed()
    microphone = FakeMicrophone() if fake_audio else create_microphone("simulate")
    speaker = FakeSpeaker() if fake_audio else create_speaker("simulate")
    ai = None if real_ai else MockAI()
    history = []

    running = True

    def stop():
        nonlocal running
        running = False

    _install_signal_handlers(stop)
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


def run_robot(simulate=False, fake_audio=False, real_ai=False):
    if simulate:
        _run_simulate(fake_audio=fake_audio, real_ai=real_ai)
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
    _set_led(led, False)
    battery_watcher = battery.BatteryWatcher()
    connectivity = wifi.ConnectivityMonitor()
    connectivity.start()

    while running:
        show_resting_eyes(eyes, connectivity.online)
        if handle_battery_check(
            battery_watcher, eyes, time.monotonic(), shutdown_fn=power.shutdown_now
        ) == "critical":
            running = False
            break
        if not button.wait_for_press(timeout=1.0):
            continue

        res = process_audio_interaction(eyes, button, history, led=led)
        if res == "SHUTDOWN":
            print("long press detected! initiating shutdown...")
            eyes.set_state("sleep")
            time.sleep(1.0)
            if power.shutdown_now():
                running = False
                break
            _fail(eyes, led, "shutdown not permitted, still running", history)
            continue
        history = res

    connectivity.stop()
    cleanup(eyes, button, led)


def main(argv=None):
    init_sentry()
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
    parser.add_argument(
        "--real-ai",
        action="store_true",
        help="with --simulate: call the configured AI providers (for latency measurements)",
    )
    args = parser.parse_args(argv)
    if args.fake_audio and not args.simulate:
        parser.error("--fake-audio requires --simulate")
    if args.real_ai and not args.simulate:
        parser.error("--real-ai requires --simulate")
    run_robot(simulate=args.simulate, fake_audio=args.fake_audio, real_ai=args.real_ai)


if __name__ == "__main__":
    main()
