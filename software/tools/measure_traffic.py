"""Counts what goes over the connection with the website in one day.

    python tools/measure_traffic.py            # the table in docs/PERFORMANCE.md

The real robot and link run on a clock that jumps ahead, so a whole day takes seconds. Only
the website is pretend. The counts are exact for the messages and their WebSocket frames. For
every message, 62 bytes of TLS, TCP and IP come on top, and 52 bytes to confirm it.
"""

from __future__ import annotations

import base64
import json
import queue
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cryptography.hazmat.primitives.asymmetric import ec
from tests.fakes import make_robot
from yamper.link import Link
from yamper.sealed import public_bytes

AROUND, CONFIRM = 22 + 40, 52
DAY = 86_400


class Website:
    def __init__(self, robot, clock, plan):
        self.robot, self.clock, self.plan = robot, clock, plan
        self.messages: queue.Queue[str] = queue.Queue()
        self.end = clock.monotonic() + DAY

    def connect(self, _url, _headers):
        return self

    def tell(self, **message):
        self.messages.put(json.dumps(message, separators=(",", ":")))

    def send(self, text):
        if text == "p":
            self.messages.put("o")

    def recv(self, timeout):
        if self.messages.empty():
            if self.clock.monotonic() >= self.end:
                self.robot.link._stopped.set()
            self.clock.advance(timeout)
            self.plan(self, self.clock.monotonic() - self.end + DAY)
            self.robot.eyes.draw()
            raise TimeoutError
        return self.messages.get()

    def close(self):
        pass


def idle(site: Website, seconds: float) -> None:
    """Nobody talks and nobody looks. The battery drains and Yamper falls asleep."""
    site.robot.battery_watcher.battery.percent = 100 - seconds / DAY * 60
    if int(seconds) % 20 == 0:
        site.robot.tick()


class Busy:
    """An ordinary day: 40 questions, the dial now and then, and the website open for half
    an hour, with 60 changes and sliders that move for a minute."""

    def __init__(self):
        rng = random.Random(1)
        self.talks = sorted(rng.uniform(8 * 3600, 21 * 3600) for _ in range(40))
        self.looks = [(9 * 3600, 600), (13 * 3600, 300), (19 * 3600, 900)]
        self.number = 0
        self.changed = 0.0
        self.states = iter(())

    def __call__(self, site: Website, seconds: float) -> None:
        robot = site.robot
        idle(site, seconds)
        looking = any(start <= seconds < start + length for start, length in self.looks)
        if looking != robot.link.watched and site.messages.empty():
            site.tell(t="watch", on=looking)
            if looking:
                key = ec.generate_private_key(ec.SECP256R1())
                site.tell(t="key", c="a", k=base64.b64encode(public_bytes(key)).decode())
        if self.talks and seconds >= self.talks[0]:
            self.talks.pop(0)
            robot.memory.note_interaction("hello")
            self.states = iter([("listening", 3), ("thinking", 2), ("speaking", 6), ("idle", 0)])
            self.until = seconds
        if self.states and seconds >= getattr(self, "until", 0):
            state, length = next(self.states, ("", 0))
            if state:
                robot.eyes.set_state(state)
                robot.voice.saying = "You are free until three." if state == "speaking" else ""
                if state == "speaking":
                    robot.conversation.note("you", "What does my afternoon look like?")
                    robot.conversation.note("yamper", "You are free until three. " * 4)
                self.until = seconds + length
        # 60 changes, of which 30 seconds of a moving slider at five times a second.
        if looking and seconds - self.changed >= (0.2 if self.number < 150 else 25):
            self.changed = seconds
            self.number += 1
            site.tell(t="set", s={"volume": [self.number, self.number % 100]})


def measure(plan) -> dict[str, float]:
    robot = make_robot()
    clock = robot.test.clock
    site = Website(robot, clock, plan)
    robot.link = link = Link(
        robot, site="https://yamper.ssoggy.com", connect=site.connect, monotonic=clock.monotonic
    )
    link._set_home(True)
    robot.tick()
    link.visit()
    robot.light.close()
    traffic = link.traffic
    packets = traffic.sent + traffic.received
    data = traffic.sent_bytes + traffic.received_bytes
    return {
        "sent": traffic.sent,
        "received": traffic.received,
        "frames_kb": data / 1000,
        "total_kb": (data + packets * (AROUND + CONFIRM)) / 1000,
    }


def main() -> int:
    print("| One day | Sent by Yamper | Sent to Yamper | Messages | With TLS and TCP |")
    print("|---|---|---|---|---|")
    for name, plan in (("Idle", idle), ("In use", Busy())):
        r = measure(plan)
        print(
            f"| {name} | {r['sent']} | {r['received']} | {r['frames_kb']:.0f} kB "
            f"| {r['total_kb']:.0f} kB |"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
