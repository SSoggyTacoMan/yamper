"""Plain commands to NetworkManager. ``network.py`` decides when to use them.

Output of a failed command is never printed when it could contain the WiFi password.
"""

from __future__ import annotations

import socket
import subprocess
from dataclasses import dataclass
from pathlib import Path

from . import config

HOTSPOT = "yamper-hotspot"
INTERFACE = "wlan0"


@dataclass(frozen=True)
class AccessPoint:
    name: str
    signal: int  # 0 to 100
    secured: bool


def _nmcli(*args: str, timeout: float | None = None) -> str:
    return subprocess.run(
        ["nmcli", *args],
        capture_output=True,
        text=True,
        check=True,
        timeout=config.NETWORK_TIMEOUT if timeout is None else timeout,
    ).stdout


def internet_ok() -> bool:
    """Open a normal web connection. Not ping: many schools and offices block that."""
    address = (config.WIFI_CHECK_HOST, 443)
    try:
        with socket.create_connection(address, timeout=config.WIFI_CHECK_TIMEOUT):
            return True
    except OSError:
        return False


def current_network() -> str | None:
    """Return the name of the WiFi network Yamper is connected to, if any."""
    try:
        output = _nmcli("-t", "-e", "no", "-f", "TYPE,NAME", "connection", "show", "--active")
    except (OSError, subprocess.SubprocessError):
        return None
    for line in output.splitlines():
        kind, _, name = line.partition(":")
        if kind == "802-11-wireless" and name != HOTSPOT:
            return name
    return None


def saved_networks() -> set[str]:
    try:
        output = _nmcli("-t", "-e", "no", "-f", "TYPE,NAME", "connection", "show")
    except (OSError, subprocess.SubprocessError):
        return set()
    lines = (line.partition(":") for line in output.splitlines())
    return {name for kind, _, name in lines if kind == "802-11-wireless" and name != HOTSPOT}


def remember(name: str, password: str) -> bool:
    """Save a network without joining it now, such as the hotspot of a phone."""
    _delete(name)
    security = ("wifi-sec.key-mgmt", "wpa-psk", "wifi-sec.psk", password) if password else ()
    try:
        _nmcli(
            *("connection", "add", "type", "wifi", "ifname", INTERFACE, "con-name", name),
            *("ssid", name, "connection.autoconnect", "yes", *security),
        )
    except (OSError, subprocess.SubprocessError) as exc:
        print("could not save the WiFi:", type(exc).__name__)
        return False
    return True


def remove(name: str) -> None:
    if name != HOTSPOT:
        _delete(name)


def forget() -> None:
    """Delete every saved network, with its password."""
    for name in saved_networks():
        _delete(name)


def bars(path: Path = Path("/proc/net/wireless")) -> int:
    """Signal from 0 to 3. The kernel keeps this file; reading it starts no scan."""
    try:
        line = next(line for line in path.read_text().splitlines() if INTERFACE in line)
        level = float(line.split()[3])  # dBm
    except (OSError, StopIteration, IndexError, ValueError):
        return 3
    return 3 if level > -60 else 2 if level > -70 else 1


def scan() -> list[AccessPoint]:
    """Return the networks in range, strongest first."""
    try:
        output = _nmcli(
            *("-t", "-e", "no", "-f", "SIGNAL,SECURITY,SSID"),
            *("device", "wifi", "list", "ifname", INTERFACE, "--rescan", "yes"),
            timeout=config.WIFI_CONNECT_TIMEOUT,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        print("WiFi scan failed:", type(exc).__name__)
        return []
    best: dict[str, AccessPoint] = {}
    for line in output.splitlines():
        # The name comes last because it may contain a colon itself.
        signal, _, rest = line.partition(":")
        security, _, name = rest.partition(":")
        if not name.strip() or not signal.isdigit():
            continue
        point = AccessPoint(name, int(signal), security not in ("", "--"))
        if name not in best or best[name].signal < point.signal:
            best[name] = point
    return sorted(best.values(), key=lambda point: -point.signal)


def _delete(name: str) -> None:
    try:
        _nmcli("connection", "delete", "id", name)
    except (OSError, subprocess.SubprocessError):
        pass


def start_hotspot() -> str:
    """Open the setup hotspot. Returns an empty string, or what went wrong."""
    _delete(HOTSPOT)
    # Not "nmcli device wifi hotspot": it invents a password when none is given
    # and uses 10.42.0.1 instead of the documented setup address.
    options = {
        "802-11-wireless.mode": "ap",
        "802-11-wireless.band": "bg",
        "ipv4.method": "shared",
        "ipv4.addresses": f"{config.WIFI_SETUP_IP}/24",
        "ipv6.method": "disabled",
    }
    if config.WIFI_SETUP_AP_PASSWORD:
        options |= {
            "802-11-wireless-security.key-mgmt": "wpa-psk",
            "802-11-wireless-security.proto": "rsn",
            "802-11-wireless-security.pairwise": "ccmp",
            "802-11-wireless-security.group": "ccmp",
            "802-11-wireless-security.psk": config.WIFI_SETUP_AP_PASSWORD,
        }
    try:
        _nmcli(
            *("connection", "add", "type", "wifi", "ifname", INTERFACE, "con-name", HOTSPOT),
            *("autoconnect", "no", "ssid", config.WIFI_SETUP_AP_SSID),
            *(word for option in options.items() for word in option),
            timeout=config.WIFI_CONNECT_TIMEOUT,
        )
        _nmcli("connection", "up", HOTSPOT, timeout=config.WIFI_CONNECT_TIMEOUT)
        return ""
    except subprocess.CalledProcessError as exc:
        # nmcli names the cause here, most often a missing polkit permission.
        return (exc.stderr or "").strip() or "nmcli failed"
    except (OSError, subprocess.SubprocessError) as exc:
        return type(exc).__name__


def stop_hotspot() -> None:
    try:
        _nmcli("connection", "down", HOTSPOT, timeout=10)
    except (OSError, subprocess.SubprocessError):
        pass
    _delete(HOTSPOT)


def connect(name: str, password: str) -> str:
    """Join a network. Returns an empty string, or why not: password, missing or failed."""
    known = name in saved_networks()
    # The scan also refreshes NetworkManager's list, which is stale after hotspot mode.
    names = {point.name for point in scan()}
    command = ["device", "wifi", "connect", name, "ifname", INTERFACE]
    if password:
        command += ["password", password]
    if name not in names:
        command += ["hidden", "yes"]
    try:
        _nmcli(*command, timeout=config.WIFI_CONNECT_TIMEOUT)
        return ""
    except (OSError, subprocess.SubprocessError) as exc:
        if not known:
            # A saved profile with a wrong password would be tried again at every boot.
            _delete(name)
        said = str(getattr(exc, "stderr", "") or "").lower()  # never printed
        if "secrets were required" in said:
            return "password"
        if "not be found" in said or "no network with" in said or (names and name not in names):
            return "missing"
        return "failed"
