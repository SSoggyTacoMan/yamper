import subprocess
import sys
import threading
import time

from . import config
from .resilience import with_retry

HOTSPOT_CONNECTION = "yamper-hotspot"

_setup_status = "hotspot starting"
_mock_connected = False


def is_mock():
    return sys.platform == "darwin" or getattr(config, "WIFI_MOCK_MODE", False)


def get_setup_status():
    return _setup_status


def set_setup_status(status):
    global _setup_status
    _setup_status = status
    print(f"Status: {status}")


def get_ip_address(ifname="wlan0"):
    if is_mock():
        return "127.0.0.1"
    try:
        import fcntl
        import socket
        import struct

        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        return socket.inet_ntoa(
            fcntl.ioctl(
                s.fileno(),
                0x8915,  # SIOCGIFADDR
                struct.pack("256s", ifname[:15].encode("utf-8")),
            )[20:24]
        )
    except Exception:
        try:
            res = subprocess.run(
                ["ip", "-o", "-4", "addr", "show", ifname],
                capture_output=True,
                text=True,
                check=True,
                timeout=config.NETWORK_TIMEOUT,
            )
            for line in res.stdout.split("\n"):
                parts = line.split()
                if len(parts) >= 4 and parts[2] == "inet":
                    return parts[3].split("/")[0]
        except Exception:
            pass
        return None


def get_setup_ip():
    ip = get_ip_address("wlan0")
    if ip:
        return ip
    return config.WIFI_SETUP_IP


def _ping_once():
    timeout = config.WIFI_CHECK_TIMEOUT
    wait_arg = str(int(timeout * 1000)) if sys.platform == "darwin" else str(timeout)
    subprocess.run(
        [
            "ping",
            "-c",
            "1",
            "-W",
            wait_arg,
            config.WIFI_CHECK_HOST,
        ],
        capture_output=True,
        check=True,
        timeout=timeout + 0.5,
    )
    return True


def internet_ok():
    global _mock_connected
    if is_mock():
        return bool(_mock_connected)

    def operation():
        if not _ping_once():
            raise ConnectionError("no internet")
        return True

    try:
        return with_retry(
            operation,
            attempts=config.RETRY_ATTEMPTS,
            backoff=config.RETRY_BACKOFF,
        )
    except Exception:
        return False


def wait_for_internet(timeout, should_continue=lambda: True):
    """Give NetworkManager time to rejoin a saved network."""
    deadline = time.monotonic() + timeout
    while should_continue():
        if internet_ok():
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(1)
    return False


class ConnectivityMonitor:
    """Check the internet in the background so pings never delay the button."""

    def __init__(self, check=None, interval=None):
        self.online = True
        self._check = internet_ok if check is None else check
        self._interval = config.WIFI_RETRY_INTERVAL if interval is None else interval
        self._stopped = threading.Event()

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def stop(self):
        self._stopped.set()

    def _run(self):
        while not self._stopped.wait(self._interval):
            online = self._check()
            if online != self.online:
                print("internet connection", "restored" if online else "lost")
            self.online = online


def scan_networks():
    if is_mock():
        return ["Fake_WiFi_1", "Fake_WiFi_2", "My_Home_Network"]
    try:
        res = subprocess.run(
            [
                "nmcli",
                "-t",
                "-e",
                "no",
                "-f",
                "SSID",
                "device",
                "wifi",
                "list",
                "--rescan",
                "yes",
            ],
            capture_output=True,
            text=True,
            check=True,
            timeout=config.WIFI_CONNECT_TIMEOUT,
        )
        return list(dict.fromkeys(s for s in res.stdout.split("\n") if s.strip()))
    except Exception as e:
        print("scan_networks failed:", e)
        return []


def start_hotspot():
    ssid = config.WIFI_SETUP_AP_SSID
    password = config.WIFI_SETUP_AP_PASSWORD
    if is_mock():
        print(f"[MOCK] Starting hotspot '{ssid}'")
        return True

    try:
        subprocess.run(
            ["nmcli", "connection", "delete", HOTSPOT_CONNECTION],
            capture_output=True,
            timeout=config.NETWORK_TIMEOUT,
        )
    except Exception:
        pass

    # Not "nmcli device wifi hotspot": it invents a password when none is given
    # and uses 10.42.0.1 instead of the documented setup address.
    cmd = [
        "nmcli",
        "connection",
        "add",
        "type",
        "wifi",
        "ifname",
        "wlan0",
        "con-name",
        HOTSPOT_CONNECTION,
        "autoconnect",
        "no",
        "ssid",
        ssid,
        "802-11-wireless.mode",
        "ap",
        "802-11-wireless.band",
        "bg",
        "ipv4.method",
        "shared",
        "ipv4.addresses",
        f"{config.WIFI_SETUP_IP}/24",
        "ipv6.method",
        "disabled",
    ]
    if password:
        cmd.extend(
            [
                "802-11-wireless-security.key-mgmt",
                "wpa-psk",
                "802-11-wireless-security.proto",
                "rsn",
                "802-11-wireless-security.pairwise",
                "ccmp",
                "802-11-wireless-security.group",
                "ccmp",
                "802-11-wireless-security.psk",
                password,
            ]
        )

    try:
        for command in (cmd, ["nmcli", "connection", "up", HOTSPOT_CONNECTION]):
            subprocess.run(
                command,
                capture_output=True,
                text=True,
                check=True,
                timeout=config.WIFI_CONNECT_TIMEOUT,
            )
        return True
    except subprocess.CalledProcessError as exc:
        # nmcli names the cause here, most often a missing polkit permission.
        print("start_hotspot failed:", (exc.stderr or "").strip())
        return False
    except Exception:
        print("start_hotspot failed")
        return False


def stop_hotspot():
    if is_mock():
        print("[MOCK] Stopping hotspot")
        return True

    try:
        subprocess.run(
            ["nmcli", "connection", "down", HOTSPOT_CONNECTION],
            capture_output=True,
            timeout=config.NETWORK_TIMEOUT,
        )
        subprocess.run(
            ["nmcli", "connection", "delete", HOTSPOT_CONNECTION],
            capture_output=True,
            timeout=config.NETWORK_TIMEOUT,
        )
        return True
    except Exception:
        print("stop_hotspot failed")
        return False


def connect_to_wifi(ssid, password):
    global _mock_connected
    if is_mock():
        print(f"[MOCK] Connecting to '{ssid}'")
        time.sleep(2)

        success = False
        if ssid == "Fake_WiFi_1":
            success = password == "password123"
        elif ssid == "My_Home_Network":
            success = password == "secret"
        elif ssid == "Fake_WiFi_2":
            success = False  # Always fails to test network errors
        else:
            success = True

        if success:
            _mock_connected = True

        return success

    # The scan also refreshes NetworkManager's list, which is stale after AP mode.
    visible = ssid in scan_networks()
    cmd = ["nmcli", "device", "wifi", "connect", ssid]
    if password:
        cmd.extend(["password", password])
    if not visible:
        cmd.extend(["hidden", "yes"])

    def operation():
        # Do not print raw command output (it can contain the WiFi password).
        subprocess.run(
            cmd,
            capture_output=True,
            check=True,
            timeout=config.WIFI_CONNECT_TIMEOUT,
        )
        return True

    try:
        return with_retry(
            operation,
            attempts=config.RETRY_ATTEMPTS,
            backoff=config.RETRY_BACKOFF,
        )
    except Exception:
        print(f"connect_to_wifi failed for '{ssid}'")
        return False
