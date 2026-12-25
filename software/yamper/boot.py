"""How long starting takes, as one line in the journal."""

from __future__ import annotations

import time
from pathlib import Path


def _process_age() -> float | None:
    """Seconds since this process was started, so the imports count as well."""
    try:
        fields = Path("/proc/self/stat").read_text().rsplit(")", 1)[1].split()
        uptime = float(Path("/proc/uptime").read_text().split()[0])
        import os

        return uptime - int(fields[19]) / os.sysconf("SC_CLK_TCK")
    except (OSError, IndexError, ValueError):
        return None


class BootTimer:
    def __init__(self) -> None:
        self._start = time.monotonic() - (_process_age() or 0.0)
        self._marks: dict[str, float] = {}
        self._reported = False

    def mark(self, name: str) -> None:
        self._marks.setdefault(name, time.monotonic() - self._start)

    def report(self) -> str:
        """Print YAMPER_BOOT once. ``uptime_s`` is the time since the Pi got power."""
        line = "YAMPER_BOOT " + " ".join(f"{k}_s={v:.1f}" for k, v in self._marks.items())
        try:
            line += f" uptime_s={float(Path('/proc/uptime').read_text().split()[0]):.1f}"
        except (OSError, ValueError):
            pass
        if not self._reported:
            self._reported = True
            print(line, flush=True)
        return line
