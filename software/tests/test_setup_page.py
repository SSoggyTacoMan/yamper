"""The WiFi page that phones open by themselves."""

import http.client
import json
import re

import pytest
from yamper import config
from yamper.clock import VirtualClock
from yamper.network import CONNECTING, Network
from yamper.portal import WEB, Portal
from yamper.wifi import AccessPoint

from tests.fakes import make_robot
from tests.test_network import FakeWifi


@pytest.fixture
def page():
    wifi = FakeWifi(online=False, name=None)
    wifi.scan_points = [AccessPoint("<b>Home</b>", 90, True), AccessPoint("Cafe", 40, False)]
    net = Network(wifi, VirtualClock())
    net.open_setup()
    net.step()
    portal = Portal(net, host="127.0.0.1", ports=(0,))
    portal.start()
    yield portal
    portal.stop()


def ask(portal, method, path, body=None, host="127.0.0.1", kind="application/json"):
    connection = http.client.HTTPConnection("127.0.0.1", portal.port, timeout=5)
    connection.request(method, path, body, {"Host": host, "Content-Type": kind})
    answer = connection.getresponse()
    return answer.status, dict(answer.getheaders()), answer.read()


@pytest.mark.parametrize(
    ("host", "path"),
    [
        ("captive.apple.com", "/hotspot-detect.html"),
        ("connectivitycheck.gstatic.com", "/generate_204"),
        ("www.msftconnecttest.com", "/connecttest.txt"),
        ("127.0.0.1", "/anything"),
    ],
)
def test_every_phone_is_sent_to_the_page(page, host, path):
    status, headers, _ = ask(page, "GET", path, host=host)
    assert status == 302 and headers["Location"] == page.address()


def test_page_needs_no_code_and_no_internet(page):
    status, headers, body = ask(page, "GET", "/")
    assert status == 200 and "script-src 'self'" in headers["Content-Security-Policy"]
    text = body.decode() + (WEB / "app.js").read_text() + (WEB / "app.css").read_text()
    assert not re.search(r"https?://|innerHTML|QR|sticker", text)
    for path in ("/app.js", "/app.css"):
        assert ask(page, "GET", path)[0] == 200


def test_networks_and_connecting(page):
    wifi = json.loads(ask(page, "GET", "/wifi")[2])
    assert [n["name"] for n in wifi["networks"]] == ["<b>Home</b>", "Cafe"]
    status, _, body = ask(page, "POST", "/wifi", json.dumps({"name": "Cafe", "password": "short"}))
    assert status == 400 and b"8 to 63" in body
    status, _, _ = ask(page, "POST", "/wifi", json.dumps({"name": "Cafe", "password": "password1"}))
    assert status == 200 and page.net._request == ("Cafe", "password1")


def test_page_hears_what_went_wrong_after_the_hotspot_is_back(page):
    page.net._wifi.connect_ok, page.net._wifi.reason = False, "password"
    ask(page, "POST", "/wifi", json.dumps({"name": "Cafe", "password": "password1"}))
    assert json.loads(ask(page, "GET", "/wifi")[2])["problem"] == ""  # still trying
    page.net.step()
    assert "password is not right for Cafe" in json.loads(ask(page, "GET", "/wifi")[2])["problem"]


def test_bad_requests_change_nothing(page):
    good = json.dumps({"name": "Cafe"})
    assert ask(page, "POST", "/wifi", good, kind="text/plain")[0] == 404  # another website
    assert ask(page, "POST", "/other", good)[0] == 404
    for bad in ("[]", "{", "{}", json.dumps({"name": "x" * 5000})):
        assert ask(page, "POST", "/wifi", bad)[0] == 400
    page.net.state = CONNECTING
    assert ask(page, "POST", "/wifi", good)[0] == 409
    assert page.net._request is None


def test_password_is_never_printed(page, capsys):
    ask(page, "POST", "/wifi", json.dumps({"name": "Cafe", "password": "very-secret-1"}))
    page.net.step()
    captured = capsys.readouterr()
    assert "very-secret-1" not in captured.out + captured.err


def test_page_is_only_there_during_the_setup():
    robot = make_robot()
    robot.portal = Portal(robot.net, host="127.0.0.1", ports=(0,))
    robot.tick()
    assert not robot.portal.running
    robot.net.open_setup()
    robot.net.step()
    robot.tick()
    assert robot.portal.running and robot.eyes.state == "wifi_setup"
    robot.net.connect("Home", "password1")
    robot.net.step()
    robot.tick()
    assert robot.net.online and not robot.portal.running
    robot.light.close()


def test_a_taken_port_is_not_the_end(page, capsys):
    second = Portal(page.net, host="127.0.0.1", ports=(page.port, 0))
    second.start()
    assert second.running and second.port != page.port
    assert "cannot use port" in capsys.readouterr().out
    second.stop()


def test_hotspot_sends_every_name_to_yamper():
    folder = WEB.parents[1]
    lines = (folder / "dnsmasq/yamper-setup.conf").read_text().splitlines()
    assert f"address=/#/{config.load_config({}).wifi_setup_ip}" in lines
    assert (
        "/etc/NetworkManager/dnsmasq-shared.d/yamper-setup.conf"
        in (folder / "install.sh").read_text()
    )
