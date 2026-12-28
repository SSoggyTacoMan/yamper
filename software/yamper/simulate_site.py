"""A simulated Yamper that is connected to the website. For tests and for trying the site.

It runs the real robot, link, menu, timers and updates. Only the hardware, the WiFi and the
AI are pretend. With ``--window`` it also has a face, a voice and ears: see simulate_window.
Lines on standard input are what happens around it:

  :dial N            turn the dial N clicks (negative is to the left)
  :tap / :hold       press the dial, or hold it for the menu
  :button            press the big button once
  :hear TEXT         someone says TEXT with the button held; Yamper answers
  :tool NAME JSON    the next answer uses this tool first
  :battery N [plug]  set the battery
  :wifi on|off       lose the internet, or get it back
  :setup             a place with new WiFi: opens "Yamper Setup" and its WiFi page
  :timer N [LABEL]   a timer of N seconds
  :plan full|ok      ChatGPT says that its limit is reached, or not
  :learn TEXT        remember a fact
  :update            install the newest version now instead of at night
  :state             print one line of JSON
  :quit              stop
"""

from __future__ import annotations

import fcntl
import json
import os
import signal
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path
from typing import Any

import numpy as np

from . import __version__, config, diagnostics, simulate
from . import state as storage
from .battery import BatteryWatcher
from .dsp import Clip
from .eyes import Eyes
from .hardware import (
    FakeButton,
    FakeDial,
    FakeDisplay,
    FakeLed,
    FakeMicrophone,
    FakeSpeaker,
    SoundDeviceSpeaker,
)
from .link import Link
from .network import SETUP, Network
from .portal import Portal
from .providers import CloudAI
from .robot import Robot
from .simulate_window import CheckedMicrophone, Window
from .update import UpdateManager
from .wifi import AccessPoint

AROUND = (AccessPoint("Home WiFi", 82, True), AccessPoint("Free WiFi", 35, False))


class SimAI(simulate.MockAI):
    """Needs a login like the real one, and takes about as long to speak."""

    def has_chat_key(self) -> bool:
        return self.gpt.connected if self.brain() == config.CHATGPT else self.has_key()

    def has_key(self) -> bool:
        return self.account.connected

    def speak(self, text: str, voice: str = "", rate: float = 1.0, feeling: str = "") -> Clip:
        self.spoken.append(text)
        return Clip(np.ones(int(8000 * (0.5 + len(text) * 0.05)), dtype=np.int16), 8000)


class SimSpeaker(FakeSpeaker):
    def play(self, clip: Clip, *args: Any, **options: Any) -> bool:
        self.seconds = min(clip.seconds, 6.0)
        del self.played[:]
        del self.gains[:]
        return super().play(clip, *args, **options)


class SimMicrophone(FakeMicrophone):
    def record(self, keep_going: Any, max_seconds: float) -> bytes | None:
        def slowly(chunk: Any | None) -> bool:
            if chunk is not None:
                time.sleep(0.08)
            return keep_going(chunk)

        return super().record(slowly, max_seconds)


def build(site: str, *, real: bool = False) -> Robot:
    """``real``: with the microphone and speaker of this computer, and the AI you connected."""
    eyes = Eyes(FakeDisplay(), FakeDisplay())
    eyes.start()
    wifi = simulate.SimWifi(name="Home WiFi")
    wifi.scan = lambda: list(AROUND)  # type: ignore[method-assign]
    net = Network(wifi=wifi)
    net.step()
    robot = Robot(
        eyes=eyes,
        button=FakeButton(),
        led=FakeLed(),
        dial=FakeDial(),
        microphone=CheckedMicrophone() if real else SimMicrophone(),
        speaker=SoundDeviceSpeaker() if real else SimSpeaker(),
        ai=CloudAI() if real else SimAI(delay=0.05),
        net=net,
        battery=BatteryWatcher(battery=simulate.SimBattery(82), poll_seconds=0.5),
        # Only a test that made its own copy of the code may update it.
        updater=UpdateManager() if os.environ.get("YAMPER_SIM_UPDATES") else None,
        shutdown=lambda: True,
        reboot=lambda: True,
    )
    if not real:
        robot.voice.prepare = lambda *_args, **_options: None  # type: ignore[method-assign]
    # The WiFi page of a real Yamper always comes back at the same address.
    with socket.create_server(("127.0.0.1", 0)) as free:
        port = free.getsockname()[1]
    robot.portal = Portal(net, host="127.0.0.1", ports=(port, 0))
    commit = diagnostics.git_commit()
    robot.link = Link(robot, site=site, version=f"{__version__} {commit}".strip())
    return robot


def hear(robot: Robot, text: str) -> None:
    """Hold the button, say something, and let go."""
    button: Any = robot.button

    def on_chunk(number: int) -> None:
        if number == 12:
            button.release()

    robot.ai.transcript = text  # type: ignore[attr-defined]
    robot.conversation.microphone = SimMicrophone(
        simulate.fixture_audio(seconds=1.5), on_chunk=on_chunk
    )
    button.press()
    button.wait_for_press(0)
    robot.on_press()
    robot.conversation.microphone = SimMicrophone()


def state(robot: Robot) -> dict[str, Any]:
    face = robot.eyes.face
    return {
        "id": robot.link._identity["id"],
        "paired": robot.link.paired,
        "connected": robot.link.connected,
        "watched": robot.link.watched,
        "code": robot.link.code,
        "eyes": face.state,
        "mood": face.emotion,
        "face": robot.link.face,
        "asleep": robot.asleep,
        "net": robot.net.state,
        "page": robot.portal.address() if robot.portal.running else "",
        "settings": robot.settings.as_dict(),
        "facts": robot.memory.facts,
        "timers": len(robot.timers.pending),
        "ai": robot.ai.has_chat_key(),
        "apps": list(robot.apps.connected),
        "version": __version__,
        "update": robot.update_state(),
        "traffic": vars(robot.link.traffic),
    }


def command(robot: Robot, line: str) -> None:
    name, _, value = line.strip().partition(" ")
    if name in (":hear", ":tool", ":plan") and not isinstance(robot.ai, SimAI):
        print("this Yamper has real ears: hold the button and say it", flush=True)
        return
    dial: Any = robot.dial._source
    battery: Any = robot.battery_watcher.battery
    wifi: Any = robot.net._wifi
    if name == ":dial":
        dial.turn(int(value))
    elif name in (":tap", ":hold"):
        # A person keeps holding until something happens.
        until = time.monotonic() + 10
        dial.press()
        while robot.dial._down_since is None and time.monotonic() < until:
            time.sleep(0.02)
        while name == ":hold" and not robot.dial._handled and time.monotonic() < until:
            time.sleep(0.02)
        dial.release()
        time.sleep(0.05)
    elif name == ":button":
        robot.button.tap()  # type: ignore[attr-defined]
    elif name == ":hear":
        robot.submit(lambda: hear(robot, value))
    elif name == ":tool":
        tool, _, arguments = value.partition(" ")
        call = {"name": tool, "arguments": json.loads(arguments or "{}")}
        robot.ai.scripts.append(  # type: ignore[attr-defined]
            {"tool": call, "reply": "[happy] You are free until three."}
        )
    elif name == ":battery":
        percent, _, plug = value.partition(" ")
        battery.percent, battery.plugged = float(percent), plug == "plug"
    elif name == ":wifi":
        wifi.is_online = value == "on"
        wifi.name = "Home WiFi" if wifi.is_online else None
        if robot.net.state == SETUP and wifi.is_online:
            robot.net.connect("Home WiFi", "")
    elif name == ":setup":
        wifi.is_online = False
        robot.net.open_setup()
    elif name == ":timer":
        seconds, _, label = value.partition(" ")
        robot.timers.add_countdown(float(seconds), label=label)
    elif name == ":plan":
        robot.ai.plan_full = value == "full"
    elif name == ":learn":
        robot.memory.remember(value)
    elif name == ":update":
        if robot.updater:
            robot.updater.install_and_restart(lambda: robot.submit(robot.restart))
    elif name == ":state":
        # In one piece and on a line of its own, because other threads print too.
        sys.stdout.write("\nSTATE " + json.dumps(state(robot)) + "\n")
        sys.stdout.flush()
    elif name == ":quit":
        robot.stop()
    elif name:
        print(__doc__, flush=True)


def _only_one() -> Any:
    """Two at the same time would be one Yamper in two places. None when it already runs."""
    lock = (storage.state_dir() / "window.lock").open("w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        lock.close()
        return None
    return lock


def run(site: str, pages: str = "") -> int:
    """Run until ``:quit`` or a signal. With ``pages``, also until its window is closed."""
    lock = _only_one() if pages else None
    if pages and not lock:
        print("this Yamper is already running", flush=True)
        return 1
    robot = build(site, real=bool(pages))

    def read() -> None:
        for line in sys.stdin:
            try:
                command(robot, line)
            except Exception as exc:
                print(f"that did not work: {type(exc).__name__}: {exc}", flush=True)

    for number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(number, lambda *_: robot.stop())
    config.reload()
    robot.net.start()
    robot.link.start()
    threading.Thread(target=read, name="input", daemon=True).start()
    print(f"simulated yamper {__version__} on {site}", flush=True)
    window = None
    if pages:
        microphone: Any = robot.conversation.microphone
        window = Window(robot, Path(pages), microphone)
        window.start()
        print(f"open {window.address}", flush=True)
        if not os.environ.get("YAMPER_SIM_NO_BROWSER"):
            webbrowser.open(window.address)
        robot.voice.effect("boot")
    code = robot.run()
    if window:
        window.stop()
    robot.link.stop()
    robot.net.stop()
    return code
