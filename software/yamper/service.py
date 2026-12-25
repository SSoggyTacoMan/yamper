"""Talking to systemd: ready, watchdog, and restarting on purpose."""

from __future__ import annotations

import os
import socket
import sys
import time

RESTART_EXIT_CODE = 75  # RestartForceExitStatus in yamper.service
_ORIGINAL_ENVIRONMENT = dict(os.environ)


class Watchdog:
    """Tell systemd that the main loop is alive. Does nothing outside systemd.

    Only the main loop may call ``alive``. When it hangs, systemd restarts Yamper.
    """

    INTERVAL = 10.0

    def __init__(self) -> None:
        self._address = os.environ.get("NOTIFY_SOCKET", "")
        self._last = 0.0

    def _send(self, message: str) -> None:
        if not self._address:
            return
        address = self._address
        if address.startswith("@"):
            address = "\0" + address[1:]
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as connection:
                connection.connect(address)
                connection.sendall(message.encode("ascii"))
        except OSError:
            pass

    def ready(self) -> None:
        self._send("READY=1")

    def alive(self) -> None:
        now = time.monotonic()
        if now - self._last >= self.INTERVAL:
            self._last = now
            self._send("WATCHDOG=1")

    def stopping(self) -> None:
        self._send("STOPPING=1")


def under_systemd() -> bool:
    return bool(os.environ.get("INVOCATION_ID"))


def restart_self() -> int:
    """Start Yamper again with fresh code and settings.

    Under systemd the exit code does that. A manual run replaces itself, with the
    environment from before ``.env`` was read, so changed keys are picked up.
    """
    if under_systemd():
        return RESTART_EXIT_CODE
    sys.stdout.flush()
    os.execve(
        sys.executable, [sys.executable, "-m", "yamper", *sys.argv[1:]], _ORIGINAL_ENVIRONMENT
    )
