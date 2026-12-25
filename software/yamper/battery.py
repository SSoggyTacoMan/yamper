"""Optional PiSugar 3 battery monitoring through pisugar-server.

Quoted from the official PiSugar Power Manager documentation / README
(https://github.com/PiSugar/pisugar-power-manager-rs#unix-domain-socket-websocket--tcp-api):

    Default ports:
        uds     /tmp/pisugar-server.sock
        tcp     0.0.0.0:8423
        ws      0.0.0.0:8422
        http    0.0.0.0:8421

    | get battery | battery level % | battery: [number] |
    | get battery_power_plugged | charging usb plugged (new model only) | battery_power_plugged: [true|false] |

    echo "get battery" | nc -q 0 127.0.0.1 8423

Yamper only uses the documented ``get battery`` and ``get battery_power_plugged``
commands over TCP 127.0.0.1:8423 (falling back to the documented UDS path if present) using the
standard library socket module. When pisugar-server is absent, ``read()``
returns None silently.
"""

from __future__ import annotations

from dataclasses import dataclass
import os
import re
import socket

from . import config

BATTERY_COMMAND = "get battery"
PLUGGED_COMMAND = "get battery_power_plugged"
BATTERY_RESPONSE_RE = re.compile(r"battery:\s*([0-9]+(?:\.[0-9]+)?)")
PLUGGED_RESPONSE_RE = re.compile(r"battery_power_plugged:\s*(true|false)")
LOW_BATTERY_MESSAGE = "My battery is low. Please charge me."
CRITICAL_BATTERY_MESSAGE = "Battery critical. Shutting down now."


@dataclass(frozen=True)
class BatteryReading:
    percent: float
    plugged: bool = False


def parse_battery_level(response: str) -> float | None:
    match = BATTERY_RESPONSE_RE.search(response or "")
    if not match:
        return None
    try:
        value = float(match.group(1))
    except ValueError:
        return None
    if not 0.0 <= value <= 100.0:
        return None
    return value


def parse_plugged(response: str) -> bool:
    """An unknown answer counts as unplugged, so the battery stays protected."""
    match = PLUGGED_RESPONSE_RE.search(response or "")
    return match is not None and match.group(1) == "true"


def _exchange(connection: socket.socket, command: str) -> str:
    connection.settimeout(1.0)
    connection.sendall((command + "\n").encode("utf-8"))
    try:
        connection.shutdown(socket.SHUT_WR)
    except OSError:
        pass
    chunks = []
    while True:
        try:
            chunk = connection.recv(1024)
        except socket.timeout:
            break
        if not chunk:
            break
        chunks.append(chunk)
        if sum(len(part) for part in chunks) > 4096:
            break
    return b"".join(chunks).decode("utf-8", errors="replace")


class PiSugarBattery:
    """Read battery level from pisugar-server; silently absent when not running."""

    def __init__(
        self,
        host: str | None = None,
        port: int | None = None,
        socket_path: str | None = None,
        timeout: float = 1.0,
    ):
        self.host = config.PISUGAR_HOST if host is None else host
        self.port = config.PISUGAR_PORT if port is None else port
        self.socket_path = config.PISUGAR_SOCKET if socket_path is None else socket_path
        self.timeout = timeout

    def _ask_tcp(self, command: str) -> str:
        with socket.create_connection(
            (self.host, self.port), timeout=self.timeout
        ) as connection:
            return _exchange(connection, command)

    def _ask_socket(self, command: str) -> str:
        if not self.socket_path or not os.path.exists(self.socket_path):
            return ""
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
            connection.settimeout(self.timeout)
            connection.connect(self.socket_path)
            return _exchange(connection, command)

    def read(self) -> BatteryReading | None:
        for ask in (self._ask_tcp, self._ask_socket):
            try:
                percent = parse_battery_level(ask(BATTERY_COMMAND))
            except Exception:
                continue
            if percent is None:
                continue
            try:
                plugged = parse_plugged(ask(PLUGGED_COMMAND))
            except Exception:
                plugged = False
            return BatteryReading(percent=percent, plugged=plugged)
        return None


class BatteryWatcher:
    """Poll battery periodically; announce low once per crossing; critical once.

    While the charger is connected nothing is announced and nothing shuts down.
    """

    def __init__(
        self,
        battery=None,
        low_percent: float | None = None,
        critical_percent: float | None = None,
        poll_seconds: float | None = None,
    ):
        self.battery = PiSugarBattery() if battery is None else battery
        self.low_percent = (
            config.BATTERY_LOW_PERCENT if low_percent is None else low_percent
        )
        self.critical_percent = (
            config.BATTERY_CRITICAL_PERCENT
            if critical_percent is None
            else critical_percent
        )
        self.poll_seconds = (
            config.BATTERY_POLL_SECONDS if poll_seconds is None else poll_seconds
        )
        self._last_check: float | None = None
        self.low_announced = False
        self.critical_handled = False
        self.critical_announced = False

    def check(self, now: float) -> str | None:
        if (
            self._last_check is not None
            and now - self._last_check < self.poll_seconds
        ):
            return None
        self._last_check = now
        reading = self.battery.read()
        if reading is None:
            return None
        if reading.plugged:
            self._reset()
            return "ok"
        if reading.percent <= self.critical_percent:
            if self.critical_handled:
                return None
            self.critical_handled = True
            return "critical"
        if reading.percent <= self.low_percent:
            if self.low_announced:
                return None
            self.low_announced = True
            return "low"
        self._reset()
        return "ok"

    def _reset(self) -> None:
        self.low_announced = False
        self.critical_handled = False
        self.critical_announced = False


def handle_battery_status(status, eyes, speak_fn=None, shutdown_fn=None):
    """Apply low/critical battery UI and one-time speech/action."""
    if status == "low":
        eyes.set_state("low_battery")
        if speak_fn is not None:
            speak_fn(LOW_BATTERY_MESSAGE)
        eyes.set_state("idle")
        return "low"
    if status == "critical":
        eyes.set_state("low_battery")
        if speak_fn is not None:
            speak_fn(CRITICAL_BATTERY_MESSAGE)
        eyes.set_state("sleep")
        if shutdown_fn is not None and shutdown_fn() is False:
            return "shutdown_failed"
        return "critical"
    return status
