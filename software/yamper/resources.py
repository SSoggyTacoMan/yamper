"""Keep an eye on memory, disk and temperature. The Pi Zero 2 W has 512 MB of memory."""

from __future__ import annotations

import gc
import os
import shutil
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .state import state_dir

CHECK_SECONDS = 60.0
LOW_MEMORY_MB = 50
LOW_DISK_MB = 200
HOT = 75.0  # Celsius; the Pi slows down at 80, and PETG gets soft at about 75
TEMPORARY_PREFIX = "yamper-"


def _meminfo(path: Path = Path("/proc/meminfo")) -> dict[str, int]:
    try:
        lines = path.read_text().splitlines()
    except OSError:
        return {}
    pairs = (line.split(":", 1) for line in lines if ":" in line)
    return {name: int(value.split()[0]) // 1024 for name, value in pairs}


def _own_memory_mb() -> int | None:
    try:
        for line in Path("/proc/self/status").read_text().splitlines():
            if line.startswith("VmRSS:"):
                return int(line.split()[1]) // 1024
    except (OSError, ValueError):
        pass
    return None


def _temperature() -> float | None:
    try:
        return int(Path("/sys/class/thermal/thermal_zone0/temp").read_text()) / 1000
    except (OSError, ValueError):
        return None


def is_hot() -> bool:
    return (_temperature() or 0.0) >= HOT


def snapshot() -> dict[str, Any]:
    memory = _meminfo()
    disk = shutil.disk_usage(state_dir())
    return {
        "memory_free_mb": memory.get("MemAvailable"),
        "memory_total_mb": memory.get("MemTotal"),
        "own_memory_mb": _own_memory_mb(),
        "disk_free_mb": disk.free // 1024**2,
        "load": round(os.getloadavg()[0], 2),
        "temperature": _temperature(),
    }


def low_disk() -> bool:
    return shutil.disk_usage(state_dir()).free < LOW_DISK_MB * 1024**2


def relieve(drop_caches: Callable[[], None]) -> bool:
    """Free memory before Linux starts killing processes. Returns whether it was needed."""
    available = _meminfo().get("MemAvailable")
    if available is None or available >= LOW_MEMORY_MB:
        return False
    print(f"low memory ({available} MB free), dropping caches")
    drop_caches()
    gc.collect()
    return True


def clean_temporary_files(older_than: float = 3600.0) -> int:
    """Remove files that an earlier run left behind when the power was cut."""
    removed = 0
    oldest = time.time() - older_than
    for folder in {Path(tempfile.gettempdir()), Path("/dev/shm")}:
        if not folder.is_dir():
            continue
        for entry in folder.glob(f"{TEMPORARY_PREFIX}*"):
            try:
                if entry.stat().st_uid != os.getuid() or entry.stat().st_mtime > oldest:
                    continue
                shutil.rmtree(entry) if entry.is_dir() else entry.unlink()
                removed += 1
            except OSError:
                continue
    for folder in (state_dir(), state_dir() / "cache" / "speech"):
        for leftover in folder.glob(".*.??????*"):
            try:
                if leftover.is_file() and leftover.stat().st_mtime < oldest:
                    leftover.unlink()
                    removed += 1
            except OSError:
                continue
    return removed
