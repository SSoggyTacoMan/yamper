"""Power off and reboot for the non-root yamper service.

The service runs as ``pi``. Two exact commands are allowed without a password, without
any wildcard, by software/systemd/yamper-shutdown.sudoers:

    pi ALL=(root) NOPASSWD: /usr/sbin/shutdown -h now, /usr/sbin/shutdown -r now

Install it as /etc/sudoers.d/yamper-shutdown (mode 0440) and validate with
``sudo visudo -cf /etc/sudoers.d/yamper-shutdown``.
"""

from __future__ import annotations

import subprocess
from collections.abc import Callable
from typing import Any

EXIT_CONFIG = 78
SHUTDOWN = ("/usr/sbin/shutdown", "-h", "now")
REBOOT = ("/usr/sbin/shutdown", "-r", "now")

Runner = Callable[..., Any]


def _run(command: tuple[str, ...], runner: Runner | None) -> bool:
    try:
        (runner or subprocess.run)(["sudo", "-n", *command], check=True, timeout=10)
        return True
    except Exception as exc:
        print(f"{' '.join(command)} failed: {type(exc).__name__}")
        return False


def shutdown_now(runner: Runner | None = None) -> bool:
    return _run(SHUTDOWN, runner)


def reboot_now(runner: Runner | None = None) -> bool:
    return _run(REBOOT, runner)


def permission_ok(command: tuple[str, ...] = SHUTDOWN, runner: Runner | None = None) -> bool:
    """Check the sudoers rule without running the command."""
    probe = ["sudo", "-n", "-l", *command]
    try:
        result = (runner or subprocess.run)(probe, capture_output=True, text=True, timeout=10)
        return getattr(result, "returncode", 1) == 0
    except Exception:
        return False
