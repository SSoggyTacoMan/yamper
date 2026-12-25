"""Shared building blocks: a complete robot on fake hardware and a virtual clock."""

from __future__ import annotations

import random
from types import SimpleNamespace

from yamper.battery import BatteryWatcher
from yamper.clock import VirtualClock
from yamper.eyes import Eyes
from yamper.hardware import FakeButton, FakeDisplay, FakeLed, FakeMicrophone, FakeSpeaker
from yamper.network import Network
from yamper.robot import Robot
from yamper.simulate import MockAI, SimBattery, SimWifi


class RecordingEyes(Eyes):
    """Real eyes that also remember every state they were given."""

    def __init__(self):
        super().__init__(FakeDisplay(), FakeDisplay())
        self.states = []

    def set_state(self, state, **data):
        if not self.states or self.states[-1] != state:
            self.states.append(state)
        super().set_state(state, **data)


def make_robot(
    *, scripts=(), battery=None, online=True, greeted=True, speaker=None, ai=None, **options
):
    clock = VirtualClock(start=1_767_002_400.0)  # Monday 29 December 2025, 11:00 in Amsterdam
    wifi = SimWifi(online=online, name="Home" if online else None)
    net = Network(wifi, clock)
    net.step()
    power = SimpleNamespace(calls=[], answers=[])

    def command(name):
        def run():
            power.calls.append(name)
            return power.answers.pop(0) if power.answers else True

        return run

    robot = Robot(
        eyes=RecordingEyes(),
        button=FakeButton(),
        led=FakeLed(),
        microphone=FakeMicrophone(),
        speaker=speaker or FakeSpeaker(),
        ai=ai or MockAI(list(scripts)),
        net=net,
        battery=BatteryWatcher(battery=battery or SimBattery(80), poll_seconds=0),
        clock=clock,
        shutdown=command("shutdown"),
        reboot=command("reboot"),
        rng=random.Random(1),
        **options,
    )
    robot.settings.update({"timezone": "Europe/Amsterdam", "sounds": False})
    robot.voice.prepare = lambda *_args, **_kwargs: None  # no background speech in tests
    robot._greeted = greeted
    robot.test = SimpleNamespace(clock=clock, wifi=wifi, power=power)
    return robot


def hold_to_talk(robot, *recordings, seconds=1.5):
    """Hold the button while speaking each recording; follow-ups hear silence."""
    clock, button = robot.test.clock, robot.button

    def on_chunk(number):
        clock.advance(0.1)
        if button.pressed and number * 0.1 >= seconds:
            button.release()

    robot.conversation.microphone = FakeMicrophone(*recordings, on_chunk=on_chunk)
    button.press()
    button.wait_for_press(0)
    robot.on_press()
    return robot.conversation.microphone
