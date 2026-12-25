import subprocess
import threading
import time

import pytest

from yamper import config, wifi, wifi_portal, wifi_setup
from tests.fakes import RecordingEyes


@pytest.fixture
def nmcli(monkeypatch):
    """Record nmcli calls; ``outputs`` maps a word in the command to its stdout."""
    calls = []
    outputs = {}

    def run(cmd, **_kwargs):
        calls.append(cmd)
        stdout = next((text for word, text in outputs.items() if word in cmd), "")
        return subprocess.CompletedProcess(cmd, 0, stdout=stdout, stderr="")

    monkeypatch.setattr(wifi, "is_mock", lambda: False)
    monkeypatch.setattr(wifi.subprocess, "run", run)
    return calls, outputs


def test_hotspot_is_open_at_documented_address_by_default(monkeypatch, nmcli):
    calls, _ = nmcli
    monkeypatch.setattr(config, "WIFI_SETUP_AP_PASSWORD", "")
    assert wifi.start_hotspot() is True
    add = next(cmd for cmd in calls if "add" in cmd)
    assert add[add.index("ssid") + 1] == "Yamper Setup"
    assert add[add.index("ipv4.addresses") + 1] == "192.168.4.1/24"
    assert not any("security" in part for part in add)
    assert not any("hotspot" in cmd for cmd in calls)
    assert calls[-1] == ["nmcli", "connection", "up", "yamper-hotspot"]


def test_hotspot_uses_wpa_when_password_is_set(monkeypatch, nmcli):
    calls, _ = nmcli
    monkeypatch.setattr(config, "WIFI_SETUP_AP_PASSWORD", "setup-pass")
    assert wifi.start_hotspot() is True
    add = next(cmd for cmd in calls if "add" in cmd)
    assert add[add.index("802-11-wireless-security.psk") + 1] == "setup-pass"


def test_scan_keeps_order_and_connect_marks_unseen_networks_hidden(nmcli):
    calls, outputs = nmcli
    outputs["list"] = "Strong\nMy:Net\n\nStrong\n"
    assert wifi.scan_networks() == ["Strong", "My:Net"]

    assert wifi.connect_to_wifi("My:Net", "password123") is True
    assert calls[-1] == [
        "nmcli", "device", "wifi", "connect", "My:Net", "password", "password123"
    ]
    assert wifi.connect_to_wifi("Secret", "") is True
    assert calls[-1] == ["nmcli", "device", "wifi", "connect", "Secret", "hidden", "yes"]


def test_connectivity_monitor_reports_loss_and_recovery():
    answers = [False, True]
    seen = []
    done = threading.Event()

    def check():
        seen.append(monitor.online)
        if not answers:
            done.set()
            return True
        return answers.pop(0)

    monitor = wifi.ConnectivityMonitor(check=check, interval=0.001)
    assert monitor.online is True
    monitor.start()
    assert done.wait(2)
    monitor.stop()
    assert seen[:3] == [True, False, True]


@pytest.fixture
def setup_mode(monkeypatch):
    monkeypatch.setattr(wifi_setup.time, "sleep", lambda _s: None)
    monkeypatch.setattr(wifi, "scan_networks", lambda: [])
    monkeypatch.setattr(wifi, "start_hotspot", lambda: True)
    monkeypatch.setattr(wifi, "stop_hotspot", lambda: True)


def test_setup_mode_recovers_when_saved_network_returns(monkeypatch, setup_mode):
    monkeypatch.setattr(wifi_portal, "run_portal", lambda *a, **k: (None, None))
    monkeypatch.setattr(wifi, "internet_ok", lambda: True)
    assert wifi_setup.run_setup_mode(RecordingEyes()) is True


def test_setup_mode_stops_on_request_and_frees_the_port(monkeypatch, setup_mode):
    monkeypatch.setattr(config, "WIFI_SETUP_PORT", 0)
    monkeypatch.setattr(wifi, "internet_ok", lambda: pytest.fail("must stop, not reconnect"))
    stop_at = time.monotonic() + 0.2
    assert wifi_setup.run_setup_mode(
        RecordingEyes(), lambda: time.monotonic() < stop_at
    ) is False


def test_idle_phone_connection_does_not_block_portal():
    assert 0 < wifi_portal.PortalHandler.timeout <= 10
