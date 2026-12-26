"""The start on a real Pi, with every real part replaced by a fake one."""

import http.client
import re
import signal
import threading
import time

import pytest
from yamper import config, main, network, service
from yamper.hardware import FakeButton, FakeDisplay, FakeLed, FakeMicrophone, FakeSpeaker
from yamper.simulate import MockAI, SimWifi


@pytest.fixture
def pi(monkeypatch):
    parts = {
        "button": FakeButton(),
        "led": FakeLed(),
        "displays": [],
        "speaker": FakeSpeaker(),
        "wifi": SimWifi(),
        "robots": [],
    }

    def display(address):
        parts["displays"].append(FakeDisplay())
        return parts["displays"][-1]

    original = main.Robot

    def robot(**options):
        parts["robots"].append(original(**options))
        return parts["robots"][-1]

    monkeypatch.setattr("yamper.eyes.open_display", display)
    monkeypatch.setattr(main, "open_button", lambda: (parts["button"], parts["led"], True))
    monkeypatch.setattr(main, "SoundDeviceMicrophone", FakeMicrophone)
    monkeypatch.setattr(main, "SoundDeviceSpeaker", lambda: parts["speaker"])
    monkeypatch.setattr(main, "CloudAI", MockAI)
    monkeypatch.setattr(main, "Robot", robot)
    real_network = network.Network
    monkeypatch.setattr(
        main.network, "Network", lambda clock: real_network(wifi=parts["wifi"], clock=clock)
    )
    monkeypatch.setattr(main.power, "shutdown_now", lambda: True)
    monkeypatch.setattr(config, "PORTAL_ENABLED", True)
    monkeypatch.setattr(config, "PORTAL_PORT", 0)
    monkeypatch.setattr(config, "PISUGAR_PORT", 1)
    monkeypatch.setattr(config, "PISUGAR_SOCKET", "/nonexistent")
    before = signal.getsignal(signal.SIGTERM), signal.getsignal(signal.SIGINT)
    yield parts
    signal.signal(signal.SIGTERM, before[0])
    signal.signal(signal.SIGINT, before[1])


def _when_running(parts, action):
    """Do something in another thread once the robot has said hello."""

    def work():
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            if parts["robots"] and parts["robots"][0].ai.spoken:
                break
            time.sleep(0.05)
        action(parts["robots"][0])

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    return thread


def test_start_greets_serves_the_page_and_stops_on_sigterm(pi, capsys):
    pages = []

    def visit(robot):
        connection = http.client.HTTPConnection("127.0.0.1", robot.portal.port, timeout=5)
        connection.request("GET", "/healthz")
        pages.append(connection.getresponse().status)
        signal.raise_signal(signal.SIGTERM)

    thread = _when_running(pi, visit)
    assert main.main([]) == 0
    thread.join(5)
    assert pages == [200]
    out = capsys.readouterr().out
    boot = re.search(r"YAMPER_BOOT eyes_s=([\d.]+) robot_s=([\d.]+) .*ready_s=([\d.]+)", out)
    assert boot and float(boot.group(1)) <= float(boot.group(2)) <= float(boot.group(3))
    assert "is missing or still set to a placeholder" in out  # a warning, not the end
    assert "What's your name?" in pi["robots"][0].ai.spoken[0]
    assert all(display.last_image.getbbox() is None for display in pi["displays"])
    assert pi["led"].cleaned and pi["button"].cleaned


def test_restart_exit_code_reaches_systemd(pi, monkeypatch):
    monkeypatch.setenv("INVOCATION_ID", "systemd")
    _when_running(pi, lambda robot: robot.submit(robot.restart))
    assert main.main([]) == service.RESTART_EXIT_CODE


def test_restart_without_systemd_starts_the_program_again(pi, monkeypatch):
    monkeypatch.delenv("INVOCATION_ID", raising=False)
    started = []
    monkeypatch.setattr(service.os, "execve", lambda *arguments: started.append(arguments))
    _when_running(pi, lambda robot: robot.submit(robot.restart))
    main.main([])
    assert started[0][1][1:3] == ["-m", "yamper"]


def test_button_held_at_the_start_opens_the_hotspot(pi, monkeypatch):
    monkeypatch.setattr(config, "WIFI_SETUP_FORCE_HOLD_SECONDS", 0.2)
    pi["button"].press()
    states = []

    def look(robot):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and robot.net.state != network.SETUP:
            time.sleep(0.05)
        states.append(robot.net.state)
        pi["button"].release()
        robot.stop()

    def work():
        while not pi["robots"]:
            time.sleep(0.05)
        look(pi["robots"][0])

    threading.Thread(target=work, daemon=True).start()
    assert main.main([]) == 0
    assert states == [network.SETUP]
