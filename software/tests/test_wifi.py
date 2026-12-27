import socket
import subprocess

import pytest
from yamper import config, wifi


@pytest.fixture
def nmcli(monkeypatch):
    """Record commands; ``outputs`` maps a word in the command to its output or an error."""
    calls, outputs = [], {}

    def run(cmd, **_kwargs):
        calls.append(cmd)
        result = next((value for word, value in outputs.items() if word in cmd), "")
        if isinstance(result, Exception):
            raise result
        return subprocess.CompletedProcess(cmd, 0, stdout=result, stderr="")

    monkeypatch.setattr(wifi.subprocess, "run", run)
    return calls, outputs


def test_hotspot_is_open_at_the_documented_address_by_default(monkeypatch, nmcli):
    calls, _ = nmcli
    monkeypatch.setattr(config, "WIFI_SETUP_AP_PASSWORD", "")
    assert wifi.start_hotspot() == ""
    add = next(cmd for cmd in calls if "add" in cmd)
    assert add[add.index("ssid") + 1] == "Yamper Setup"
    assert add[add.index("ipv4.addresses") + 1] == "192.168.4.1/24"
    assert not any("security" in part for part in add)
    assert calls[-1] == ["nmcli", "connection", "up", "yamper-hotspot"]


def test_hotspot_uses_wpa_with_a_password_and_reports_problems(monkeypatch, nmcli):
    calls, outputs = nmcli
    monkeypatch.setattr(config, "WIFI_SETUP_AP_PASSWORD", "setup-pass")
    assert wifi.start_hotspot() == ""
    add = next(cmd for cmd in calls if "add" in cmd)
    assert add[add.index("802-11-wireless-security.psk") + 1] == "setup-pass"
    outputs["up"] = subprocess.CalledProcessError(4, "nmcli", stderr="Not authorized\n")
    assert wifi.start_hotspot() == "Not authorized"


def test_scan_sorts_by_strength_and_understands_names_with_colons(nmcli):
    _, outputs = nmcli
    outputs["list"] = "40:WPA2:Weak\n90::My:Open:Net\n70:WPA2:Weak\n50:WPA2:\n"
    assert wifi.scan() == [
        wifi.AccessPoint("My:Open:Net", 90, False),
        wifi.AccessPoint("Weak", 70, True),
    ]


def test_connect_marks_hidden_and_forgets_a_wrong_password(nmcli, capsys):
    calls, outputs = nmcli
    outputs["list"] = "80:WPA2:Home\n"
    assert wifi.connect("Home", "password123") == ""
    assert calls[-1][-2:] == ["password", "password123"]
    assert wifi.connect("Secret", "") == ""
    assert calls[-1][-2:] == ["hidden", "yes"]
    outputs["connect"] = subprocess.CalledProcessError(4, "nmcli password123")
    assert wifi.connect("Home", "password123") == "failed"
    assert calls[-1] == ["nmcli", "connection", "delete", "id", "Home"]
    outputs["show"] = "802-11-wireless:Home\n"
    assert wifi.connect("Home", "password123") == "failed"
    assert "delete" not in calls[-1]  # a network that worked before is kept
    assert "password123" not in capsys.readouterr().out


@pytest.mark.parametrize(
    ("name", "said", "reason"),
    [
        ("Home", "Error: (7) Secrets were required, but not provided.", "password"),
        ("Home", "Error: (53) The Wi-Fi network could not be found.", "missing"),
        ("Home", "Error: No network with SSID 'Home' found.", "missing"),
        ("Home", "Error: something new", "failed"),
        ("Home", None, "failed"),
        ("Far away", "Error: something new", "missing"),
    ],
)
def test_connect_tells_why_it_failed(nmcli, capsys, name, said, reason):
    _, outputs = nmcli
    outputs["list"] = "80:WPA2:Home\n"
    outputs["connect"] = subprocess.CalledProcessError(4, "nmcli password123", stderr=said)
    assert wifi.connect(name, "password123") == reason
    assert "password123" not in capsys.readouterr().out


def test_a_scan_that_saw_nothing_does_not_blame_the_network(nmcli):
    _, outputs = nmcli
    outputs["connect"] = subprocess.CalledProcessError(4, "nmcli", stderr="Error: something new")
    assert wifi.connect("Home", "password123") == "failed"


def test_current_network_ignores_the_own_hotspot(nmcli):
    _, outputs = nmcli
    outputs["show"] = "loopback:lo\n802-11-wireless:yamper-hotspot\n"
    assert wifi.current_network() is None
    outputs["show"] = "802-11-wireless:Home: 5G\n"
    assert wifi.current_network() == "Home: 5G"


def test_internet_check_is_a_normal_connection(monkeypatch):
    with socket.create_server(("127.0.0.1", 0)) as server:
        port = server.getsockname()[1]
        asked = []
        connect = socket.create_connection

        def local(address, timeout):
            asked.append(address)
            return connect(("127.0.0.1", port), timeout=timeout)

        monkeypatch.setattr(wifi.socket, "create_connection", local)
        assert wifi.internet_ok() is True
        assert asked == [(config.WIFI_CHECK_HOST, 443)]
    assert wifi.internet_ok() is False  # nobody answers any more

    def no_dns(*_arguments, **_options):
        raise socket.gaierror("name not known")

    monkeypatch.setattr(wifi.socket, "create_connection", no_dns)
    assert wifi.internet_ok() is False
