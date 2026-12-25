"""Plain commands to NetworkManager. ``network.py`` decides when to use them.

Output of a failed command is never printed when it could contain the WiFi password.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass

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
    timeout = config.WIFI_CHECK_TIMEOUT
    try:
        subprocess.run(
            ["ping", "-c", "1", "-W", str(timeout), config.WIFI_CHECK_HOST],
            capture_output=True,
            check=True,
            timeout=timeout + 2,
        )
        return True
    except (OSError, subprocess.SubprocessError):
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
    return {name for kind, _, name in lines if kind == "802-11-wireless"}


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


def connect(name: str, password: str) -> bool:
    known = name in saved_networks()
    # The scan also refreshes NetworkManager's list, which is stale after hotspot mode.
    visible = any(point.name == name for point in scan())
    command = ["device", "wifi", "connect", name, "ifname", INTERFACE]
    if password:
        command += ["password", password]
    if not visible:
        command += ["hidden", "yes"]
    try:
        _nmcli(*command, timeout=config.WIFI_CONNECT_TIMEOUT)
        return True
    except (OSError, subprocess.SubprocessError):
        if not known:
            # A saved profile with a wrong password would be tried again at every boot.
            _delete(name)
        return False
