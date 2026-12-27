import time

import pytest
from yamper import config
from yamper.clock import VirtualClock
from yamper.network import (
    OFFLINE,
    ONLINE,
    SETUP,
    STARTING,
    CredentialError,
    Network,
    check_credentials,
)
from yamper.wifi import AccessPoint


class FakeWifi:
    def __init__(self, online=True, name="Home", connect_ok=True, reason="failed"):
        self.is_online = online
        self.name = name
        self.connect_ok = connect_ok
        self.reason = reason
        self.calls = []
        self.hotspot = False
        self.hotspot_problem = ""
        self.scan_points = [AccessPoint("Home", 80, True)]

    def internet_ok(self):
        self.calls.append("internet_ok")
        return self.is_online

    def current_network(self):
        return self.name

    def scan(self):
        self.calls.append("scan")
        return self.scan_points

    def start_hotspot(self):
        self.calls.append("start_hotspot")
        if self.hotspot_problem:
            return self.hotspot_problem
        self.hotspot = True
        return ""

    def stop_hotspot(self):
        self.calls.append("stop_hotspot")
        self.hotspot = False

    def forget(self):
        self.calls.append("forget")
        self.name, self.is_online = None, False

    def bars(self):
        return 2

    def saved_networks(self):
        return {"Home", *getattr(self, "extra", set())}

    def remember(self, name, password):
        self.extra = {*getattr(self, "extra", set()), name}
        return True

    def remove(self, name):
        self.extra = getattr(self, "extra", set()) - {name}

    def connect(self, name, password):
        self.calls.append(("connect", name, password))
        if self.connect_ok:
            self.name = name
            self.is_online = True
        return "" if self.connect_ok else self.reason


@pytest.mark.parametrize(
    ("name", "password"),
    [
        ("", ""),
        (None, ""),
        ("-hidden", "password1"),
        ("name", 123),
        ("name", "short"),
        ("a" * 33, "password1"),
        ("na\nme", "password1"),
    ],
)
def test_check_credentials_rejects_bad_input(name, password):
    with pytest.raises(CredentialError):
        check_credentials(name, password)


def test_check_credentials_accepts_valid():
    assert check_credentials(" Cafe ", "password1") == (" Cafe ", "password1")
    assert check_credentials("Open", "") == ("Open", "")


def test_network_comes_online_and_detects_loss_with_two_misses():
    clock = VirtualClock()
    wifi = FakeWifi(online=True, name="Home")
    net = Network(wifi, clock)
    pause = net.step()
    assert net.state == ONLINE and net.online
    assert net.name == "Home"
    assert pause == config.WIFI_RETRY_INTERVAL
    wifi.is_online = False
    assert net.step() == 1.0
    assert net.state == ONLINE
    assert net.step() == 1.0
    assert net.state == OFFLINE and not net.online
    wifi.is_online = True
    net.step()
    assert net.state == ONLINE
    assert net._misses == 0


def test_network_opens_hotspot_after_boot_patience_and_closes_after_timeout():
    clock = VirtualClock()
    wifi = FakeWifi(online=False, name=None)
    net = Network(wifi, clock)
    assert net.step() == 2.0
    assert net.state == STARTING
    clock.advance(25)
    assert net.step() == 2.0
    assert net.state == SETUP
    assert wifi.hotspot is True
    assert wifi.calls.count("scan") == 1
    # A visitor keeps the hotspot open.
    net.note_visitor()
    clock.advance(config.WIFI_SETUP_TIMEOUT - 1)
    assert net.step() == 2.0
    assert net.state == SETUP
    clock.advance(130)
    assert net.step() == 2.0
    assert net.state == STARTING
    assert wifi.hotspot is False


def test_network_does_not_open_hotspot_when_wifi_works_but_internet_does_not():
    clock = VirtualClock()
    wifi = FakeWifi(online=False, name="Home")
    net = Network(wifi, clock)
    net._become(STARTING)
    clock.advance(25)
    assert net.step() == config.WIFI_RETRY_INTERVAL
    assert net.state == OFFLINE
    assert not wifi.hotspot


def test_network_looks_less_often_while_the_website_is_connected():
    net = Network(FakeWifi(online=True), VirtualClock())
    assert net.step() == config.WIFI_RETRY_INTERVAL
    net.linked = lambda: True
    assert net.step() == 60


def test_network_opens_hotspot_on_request_and_handles_hotspot_failure():
    clock = VirtualClock()
    wifi = FakeWifi(online=True, name="Home")
    net = Network(wifi, clock)
    net.step()
    net.open_setup()
    assert net.step() == 2.0
    assert net.state == SETUP and wifi.hotspot
    wifi.hotspot_problem = "nmcli refused"
    net._become(SETUP)
    wifi.stop_hotspot()
    net.open_setup()
    assert net.step() == config.WIFI_RETRY_INTERVAL
    assert net.state == OFFLINE
    wifi.hotspot_problem = ""
    net.request_scan()
    assert net.step() == config.WIFI_RETRY_INTERVAL  # online again
    assert net.networks == wifi.scan_points


def test_network_connect_success_from_setup_closes_hotspot():
    clock = VirtualClock()
    wifi = FakeWifi(online=False, name=None)
    net = Network(wifi, clock)
    net.open_setup()
    net.step()
    assert net.state == SETUP
    net.connect("Cafe", "password1")
    assert net.step() == 1.0
    assert net.state == ONLINE
    assert net.name == "Cafe"
    assert clock.slept == [2, 2]
    assert wifi.hotspot is False


def test_network_connect_failure_reports_problem_and_reopens_hotspot():
    clock = VirtualClock()
    wifi = FakeWifi(online=False, name=None, connect_ok=False)
    net = Network(wifi, clock)
    net.open_setup()
    net.step()
    net.connect("Cafe", "wrongpass1")
    assert net.step() == 2.0
    assert net.state == SETUP
    assert "Could not connect to Cafe" in net.problem
    assert wifi.hotspot is True


def test_every_reason_has_its_own_words_and_the_newest_counts():
    wifi = FakeWifi(online=False, name=None, connect_ok=False)
    net = Network(wifi, VirtualClock())
    net.open_setup()
    net.step()
    for reason, words in (
        ("password", "That password is not right"),
        ("missing", "2.4 GHz"),
        ("failed", "Could not connect"),
    ):
        wifi.reason = reason
        net.connect("Cafe", "password1")
        assert net.failed == net.problem == ""
        net.step()
        assert net.failed == reason and words in net.problem and "Cafe" in net.problem
    wifi.connect_ok = True
    net.connect("Cafe", "password1")
    net.step()
    assert net.online and net.failed == net.problem == ""


def test_network_connect_failure_while_online_returns_to_previous_network():
    clock = VirtualClock()
    wifi = FakeWifi(online=True, name="Home", connect_ok=False)
    net = Network(wifi, clock)
    net.step()
    net.connect("Cafe", "wrongpass1")
    assert net.step() == 2.0
    assert net.state == STARTING
    assert "Cafe" in net.problem
    wifi.is_online = True
    net.step()
    assert net.state == ONLINE


def test_network_invalid_credentials_raise_before_connecting():
    net = Network(FakeWifi(), VirtualClock())
    with pytest.raises(CredentialError):
        net.connect("Cafe", "bad")


def test_network_thread_starts_and_stops_cleanly():
    clock = VirtualClock()
    wifi = FakeWifi(online=True)
    net = Network(wifi, clock)
    net.start()
    try:
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline and net.state != ONLINE:
            time.sleep(0.01)
        assert net.state == ONLINE
    finally:
        net.stop()
    assert net._stopped is True


def test_network_scan_not_done_while_hotspot_active():
    clock = VirtualClock()
    wifi = FakeWifi(online=False, name=None)
    net = Network(wifi, clock)
    net.open_setup()
    net.step()
    assert net.state == SETUP
    before = len(wifi.calls)
    net.request_scan()
    net._scan_wanted = True
    net.step()
    assert "scan" not in wifi.calls[before:]
