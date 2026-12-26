import argparse
import json
import signal
import sys
import threading
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any, cast

from . import __version__, config, diagnostics, errors, network, power, resources, service, simulate
from .battery import BatteryWatcher
from .boot import BootTimer
from .clock import Clock, VirtualClock
from .eyes import Eyes
from .hardware import (
    ButtonInput,
    FakeButton,
    FakeDisplay,
    FakeLed,
    FakeMicrophone,
    FakeSpeaker,
    Led,
    SoundDeviceMicrophone,
    SoundDeviceSpeaker,
    open_button,
)
from .observability import init_sentry
from .portal import Portal
from .providers import CloudAI
from .robot import Robot
from .settings import Settings

SIMULATE_HELP = """Commands:
  type a sentence      talk to Yamper (local skills answer without an LLM)
  :audio [text]        hold the button and "say" the text, through the whole audio pipeline
  :fail KIND           the next answer fails: offline, timeout, auth, rate_limit, unavailable
  :battery N [plug]    set the battery to N percent, with or without charger
  :wifi on|off         connect or lose the internet
  :call [text]         the same with the wake word (choose one, and plug in the charger)
  :wait SECONDS        let time pass (needs --fixed-time to skip ahead)
  :state               show eyes, battery, mood and settings
  :sleep / :wake       put Yamper to sleep or wake it
  :render DIR          write eye frames as PNG files
  :help                show this help
  :quit                leave the simulator
"""


def _install_signal_handlers(stop_fn):
    if threading.current_thread() is not threading.main_thread():
        return

    def on_exit(signum, frame):
        print(f"\ngot signal {signum}, stopping...")
        stop_fn()

    signal.signal(signal.SIGTERM, on_exit)
    signal.signal(signal.SIGINT, on_exit)


def check_force_setup(button, net) -> bool:
    """Hold the button during startup to open the setup hotspot."""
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
            net.open_setup()
            return True
        time.sleep(0.1)
    return False


def run_doctor(*, hardware: bool = False, as_json: bool = False) -> int:
    report = diagnostics.run_checks(hardware=hardware)
    print(json.dumps(report, indent=1) if as_json else diagnostics.format_report(report))
    return 0 if report["ok"] else 1


def run_render_face(directory: str) -> int:
    written = simulate.render_frames(directory)
    sheet = simulate.write_eye_sheet(directory)
    print(f"wrote {len(written)} eye frames and {sheet.name} to {directory}")
    return 0


def _parse_fixed_time(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return float(value)
    except ValueError:
        pass
    try:
        moment = datetime.fromisoformat(value)
    except ValueError as exc:
        raise SystemExit(f"--fixed-time expects ISO time, got {value!r}") from exc
    return moment.timestamp()


def _pretend(what: str) -> Callable[[], bool]:
    def command() -> bool:
        print(f"(simulated: {what})")
        return True

    return command


def _build_robot(
    *,
    clock: Clock,
    fake_audio: bool,
    ai,
    portal_enabled: bool,
    fixed_battery: simulate.SimBattery | None = None,
    sim: bool = False,
    captive: bool = False,
    eyes: Eyes | None = None,
) -> tuple[Robot, Portal | None]:
    if eyes is None:
        left, right = (FakeDisplay(), FakeDisplay()) if sim else (None, None)
        eyes = Eyes(left, right) if sim else Eyes()
        eyes.start()
        eyes.set_state("boot")
    if sim:
        button, led = cast(ButtonInput, FakeButton()), cast(Led, FakeLed())
    else:
        button, led, _ = open_button()
    settings = Settings()
    microphone = FakeMicrophone() if fake_audio else SoundDeviceMicrophone()
    speaker = FakeSpeaker() if fake_audio else SoundDeviceSpeaker()
    if sim:
        wifi = simulate.SimWifi()
        net = network.Network(wifi=wifi, clock=clock)
        net.step()  # come online immediately in the simulator
        battery = BatteryWatcher(
            battery=fixed_battery or simulate.SimBattery(),
            poll_seconds=1.0,
        )
    else:
        net = network.Network(clock=clock)
        battery = BatteryWatcher()
    robot = Robot(
        eyes=eyes,
        button=button,
        led=led,
        microphone=microphone,
        speaker=speaker,
        ai=ai,
        net=net,
        battery=battery,
        settings=settings,
        clock=clock,
        # Never the real commands in the simulator: that would turn off your own computer.
        shutdown=_pretend("the Pi turns off") if sim else power.shutdown_now,
        reboot=_pretend("the Pi restarts") if sim else power.reboot_now,
    )
    portal: Portal | None = None
    if portal_enabled and config.PORTAL_ENABLED:
        try:
            portal = Portal(robot, net, captive=captive)
            portal.start()
            robot.portal = portal
        except OSError as exc:
            print(f"portal could not start: {exc}")
            portal = None
    return robot, portal


def _print_reply(robot: Robot) -> str:
    reply = robot.conversation.last_reply
    if reply:
        print(f"yamper: {reply}")
    return reply


def _handle_action(robot: Robot, action: str) -> bool:
    if not action:
        return False
    print(f"[action] {action}")
    robot.act(action)
    return action in ("shutdown", "reboot")


def _simulate_outside_world(robot: Robot, name: str, value: str, clock: Clock) -> bool:
    """Commands that change what happens around the robot. Returns False when unknown."""
    if name == ":fail":
        if value not in errors.SPOKEN or not hasattr(robot.ai, "scripts"):
            print(f"choose one of: {', '.join(sorted(errors.SPOKEN))} (not with --real-ai)")
        else:
            robot.ai.scripts = [{"error": value}]
            print(f"the next answer fails with: {value}")
        return True
    if name == ":battery":
        percent, _, plug = value.partition(" ")
        if not percent.isdigit():
            print("for example :battery 12, or :battery 12 plug")
            return True
        battery = cast(simulate.SimBattery, robot.battery_watcher.battery)
        battery.percent, battery.plugged = min(float(percent), 100.0), plug.startswith("plug")
        robot.battery_watcher.poll_seconds = 0
        robot.tick()
        robot.tick()  # a critical level has to be seen twice
    elif name == ":wifi":
        cast(simulate.SimWifi, robot.net._wifi).is_online = value == "on"
        robot.net.step()
        robot.net.step()
        robot.tick()
    elif name == ":wait":
        try:
            seconds = float(value)
        except ValueError:
            print("for example :wait 60")
            return True
        if isinstance(clock, VirtualClock):
            clock.advance(seconds)
        else:
            clock.sleep(min(seconds, 60))
        robot.tick()
    else:
        return False
    print(f"eyes: {robot.eyes.state} ({robot.eyes.power})")
    return True


def _audio_turn(robot: Robot, text: str = "", *, called: bool = False) -> None:
    """Play a scripted audio fixture through the real conversation pipeline."""
    from . import simulate as sim

    audio = sim.fixture_audio(seconds=1.0)
    if text and hasattr(robot.ai, "transcript"):
        robot.ai.transcript = text
    button = cast(FakeButton, robot.button)
    microphone = FakeMicrophone(audio)
    first = {"done": False}

    def on_chunk(number: int) -> None:
        if number == 0 and not first["done"]:
            first["done"] = True
            button.release()
        robot.tick()

    microphone.on_chunk = on_chunk
    robot.conversation.microphone = microphone
    if called:
        robot.on_call()
    else:
        button.press()
        button.wait_for_press(0)  # the main loop has seen this press
        robot.on_press()
    robot.conversation.microphone = FakeMicrophone()
    _print_reply(robot)


def _run_script(robot: Robot, path: str, clock: Clock) -> int:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"could not read script: {exc}")
        return 1
    entries = data.get("turns", data) if isinstance(data, dict) else data
    if not isinstance(entries, list):
        print("script must be a JSON list of turns")
        return 1
    robot.eyes.set_state("idle")
    robot.tick()  # greeting
    for entry in entries:
        if isinstance(entry, str):
            entry = {"user": entry}
        if not isinstance(entry, dict):
            continue
        if hasattr(robot.ai, "scripts"):
            robot.ai.scripts = [dict(entry)]
        if entry.get("audio"):
            _audio_turn(robot)
        else:
            text = str(entry.get("user") or entry.get("text") or entry.get("say") or "")
            if not text:
                continue
            print(f"you: {text}")
            action = robot.conversation.run_text(text)
            robot.tick()
            _print_reply(robot)
            if _handle_action(robot, action):
                break
        if isinstance(clock, VirtualClock):
            clock.advance(0.1)
    return 0


def _run_simulate(
    *,
    fake_audio: bool = False,
    real_ai: bool = False,
    script: str | None = None,
    fixed_time: str | None = None,
    portal_enabled: bool = False,
) -> int:
    print("starting yamper in simulate mode...")
    fixed = _parse_fixed_time(fixed_time)
    clock: Clock = VirtualClock(start=fixed) if fixed is not None else Clock()
    if real_ai:
        try:
            config.validate_api_keys(config.load_config())
        except config.ConfigError as exc:
            print(f"ERROR: {exc}")
            return power.EXIT_CONFIG
        ai: Any = CloudAI()
    else:
        ai = simulate.MockAI()
    robot, portal = _build_robot(
        clock=clock,
        fake_audio=fake_audio,
        ai=ai,
        portal_enabled=portal_enabled,
        sim=True,
    )
    try:
        robot.voice.effect("boot")
        if script:
            return _run_script(robot, script, clock)
        print(
            "simulate: type a sentence and press Enter. "
            f"AI is {'real (uses your API keys)' if real_ai else 'mocked'}."
        )
        print("Type :help for simulator commands.")
        _install_signal_handlers(robot.stop)
        robot.eyes.set_state("idle")
        robot.tick()
        last_greeting = robot.conversation.last_reply
        if last_greeting:
            print(f"yamper: {last_greeting}")
        interactive = sys.stdin.isatty()
        while robot.running:
            try:
                line = input("you> " if interactive else "")
            except EOFError:
                break
            except KeyboardInterrupt:
                print()
                break
            text = line.strip()
            if not text:
                continue
            if text in (":quit", ":exit", "q"):
                break
            if text == ":help":
                print(SIMULATE_HELP)
                continue
            if text == ":state":
                print(
                    json.dumps(
                        {
                            "eyes": robot.eyes.state,
                            "battery": robot.battery(),
                            "online": robot.online(),
                            "mood": robot.mood.label,
                            "asleep": robot.asleep,
                            "settings": robot.settings.as_dict(),
                            "portal": portal.address() if portal else None,
                        },
                        indent=1,
                    )
                )
                continue
            if text.startswith(":render"):
                directory = text.removeprefix(":render").strip() or "eyes"
                run_render_face(directory)
                continue
            if text == ":sleep":
                robot.sleep()
                continue
            if text == ":wake":
                robot.wake()
                continue
            if text.startswith(":audio"):
                _audio_turn(robot, text.removeprefix(":audio").strip())
                robot.tick()
                continue
            if text.startswith(":call"):
                if robot.settings.wake_word == "off" or not robot.charging:
                    print("the ears are closed: choose a wake word and use :battery 80 plug")
                else:
                    _audio_turn(robot, text.removeprefix(":call").strip(), called=True)
                continue
            name, _, value = text.partition(" ")
            if _simulate_outside_world(robot, name, value.strip(), clock):
                continue
            if text.startswith(":"):
                print("unknown command, type :help")
                continue
            action = robot.conversation.run_text(text)
            robot.tick()
            _print_reply(robot)
            if _handle_action(robot, action):
                break
        return 0
    finally:
        if portal is not None:
            portal.stop()
        robot.close()


def run_robot(
    simulate_mode: bool = False,
    fake_audio: bool = False,
    real_ai: bool = False,
    *,
    script: str | None = None,
    fixed_time: str | None = None,
    portal_enabled: bool | None = None,
) -> int:
    if simulate_mode:
        return _run_simulate(
            fake_audio=fake_audio,
            real_ai=real_ai,
            script=script,
            fixed_time=fixed_time,
            portal_enabled=bool(portal_enabled) if portal_enabled is not None else False,
        )

    boot = BootTimer()
    cleaned = resources.clean_temporary_files()
    if cleaned:
        print(f"cleaned {cleaned} old temporary file(s)")
    print(f"starting yamper {__version__}...")

    eyes = Eyes()
    eyes.start()
    eyes.set_state("boot")
    boot.mark("eyes")

    try:
        config.validate_api_keys(config.load_config())
    except config.ConfigError as exc:
        print(f"WARNING: {exc}")  # the eyes ask for a key, the settings page accepts one

    clock = Clock()
    robot, portal = _build_robot(
        clock=clock,
        fake_audio=False,
        ai=CloudAI(),
        portal_enabled=True,
        captive=True,
        eyes=eyes,
    )
    boot.mark("robot")
    robot.net.start()
    boot.mark("network")
    boot.mark("ready")
    robot.light.set("off")
    print(f"yamper {__version__} is ready.")
    if portal is not None:
        print(f"settings page: {portal.address()} (code {portal.pin})")
    boot.report()

    stop = lambda: robot.stop()  # noqa: E731
    _install_signal_handlers(stop)
    try:
        robot.voice.effect("boot")
        check_force_setup(robot.button, robot.net)
        code = robot.run()
    finally:
        if portal is not None:
            portal.stop()
        robot.net.stop()
        if robot.running:
            robot.close()
    return code


def main(argv=None) -> int:
    init_sentry()
    parser = argparse.ArgumentParser(prog="python -m yamper")
    parser.add_argument("--version", action="version", version=f"yamper {__version__}")
    parser.add_argument(
        "--simulate",
        action="store_true",
        help="run on a laptop with fake hardware and typed chat (no Pi needed)",
    )
    parser.add_argument(
        "--fake-audio",
        action="store_true",
        help="with --simulate: use a fake microphone and speaker (silent)",
    )
    parser.add_argument(
        "--real-ai",
        action="store_true",
        help="with --simulate: call the configured AI providers (for latency measurements)",
    )
    parser.add_argument(
        "--script",
        help="with --simulate: run a JSON file of scripted turns instead of reading stdin",
    )
    parser.add_argument(
        "--fixed-time",
        help="with --simulate: start the simulated clock at an ISO time or unix timestamp",
    )
    parser.add_argument(
        "--portal",
        action="store_true",
        help="with --simulate: also start the settings page",
    )
    parser.add_argument(
        "--render-face",
        metavar="DIR",
        help="render Yamper's eye states as PNG files and exit",
    )
    parser.add_argument(
        "--doctor",
        action="store_true",
        help="run self-checks (dependencies, config, audio tools, resources) and exit",
    )
    parser.add_argument("--json", action="store_true", help="with --doctor: print JSON")
    parser.add_argument(
        "--hardware",
        action="store_true",
        help="with --doctor: also check OLEDs, button, audio devices, battery and shutdown",
    )
    args = parser.parse_args(argv)

    if args.render_face:
        return run_render_face(args.render_face)
    if args.doctor:
        return run_doctor(hardware=args.hardware, as_json=args.json)
    if args.fake_audio and not args.simulate:
        parser.error("--fake-audio requires --simulate")
    if args.real_ai and not args.simulate:
        parser.error("--real-ai requires --simulate")
    if args.script and not args.simulate:
        parser.error("--script requires --simulate")
    if args.fixed_time and not args.simulate:
        parser.error("--fixed-time requires --simulate")
    if args.portal and not args.simulate:
        parser.error("--portal requires --simulate")
    if (args.json or args.hardware) and not args.doctor:
        parser.error("--json and --hardware require --doctor")

    code = run_robot(
        simulate_mode=args.simulate,
        fake_audio=args.fake_audio,
        real_ai=args.real_ai,
        script=args.script,
        fixed_time=args.fixed_time,
        portal_enabled=args.portal if args.simulate else None,
    )
    if code == service.RESTART_EXIT_CODE and not service.under_systemd():
        code = service.restart_self()
    return code


if __name__ == "__main__":
    raise SystemExit(main())
