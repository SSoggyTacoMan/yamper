"""Power-off helper for the non-root yamper service.

The service runs as ``pi``. Powering off therefore needs either a narrowly
scoped sudoers rule or a polkit rule. Yamper ships an exact-command sudoers
rule (no wildcard): software/systemd/yamper-shutdown.sudoers:

    pi ALL=(root) NOPASSWD: /usr/sbin/shutdown -h now

Install it as /etc/sudoers.d/yamper-shutdown (mode 0440) and validate with
``sudo visudo -cf /etc/sudoers.d/yamper-shutdown``.
"""

from __future__ import annotations

import subprocess

EXIT_CONFIG = 78
SHUTDOWN_COMMAND = ("sudo", "-n", "/usr/sbin/shutdown", "-h", "now")


def shutdown_command() -> list[str]:
    return list(SHUTDOWN_COMMAND)


def shutdown_now(runner=None) -> bool:
    """Run the exact sudoers-approved shutdown command (non-interactive)."""
    run = subprocess.run if runner is None else runner
    try:
        run(shutdown_command(), check=True, timeout=10)
        return True
    except Exception as exc:
        print(f"shutdown failed: {exc}")
        return False


def shutdown_permission_ok(runner=None) -> bool:
    """Check the sudoers rule without actually powering off the machine."""
    run = subprocess.run if runner is None else runner
    probe = ["sudo", "-n", "-l", "/usr/sbin/shutdown", "-h", "now"]
    try:
        result = run(probe, capture_output=True, text=True, timeout=10)
        return getattr(result, "returncode", 1) == 0
    except Exception:
        return False
