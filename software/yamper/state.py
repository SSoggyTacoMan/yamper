"""Where Yamper keeps its own data, and how it writes it without losing it.

A Pi can lose power at any moment, so every file is written to a temporary file
first and then renamed into place. A file that cannot be read is set aside
instead of crashing the robot or being silently overwritten.
"""

from __future__ import annotations

import json
import math
import os
import shutil
import tempfile
import threading
from pathlib import Path
from typing import Any

SERVICE_STATE_DIR = Path("/var/lib/yamper")


def state_dir() -> Path:
    """Return the state directory, creating it when needed.

    The systemd unit creates ``/var/lib/yamper``. A manual run on the same Pi uses
    that directory too, so memory and settings do not depend on how Yamper started.
    """
    configured = os.environ.get("YAMPER_STATE_DIR", "").strip()
    if configured:
        path = Path(configured).expanduser()
    elif SERVICE_STATE_DIR.is_dir() and os.access(SERVICE_STATE_DIR, os.W_OK):
        path = SERVICE_STATE_DIR
    else:
        path = Path("~/.local/state/yamper").expanduser()
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    return path


def write_atomic(path: Path, data: bytes, mode: int = 0o600) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(handle, "wb") as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        os.chmod(temporary, mode)
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def as_list(value: Any) -> list[Any]:
    """A list from a file that someone may have edited by hand."""
    return value if isinstance(value, list) else []


def as_number(value: Any, default: float = 0.0) -> float:
    """A normal number. JSON files can also contain NaN and Infinity, which spread."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    try:
        return value if math.isfinite(value) else default
    except OverflowError:  # a whole number too large to calculate with
        return default


class JsonFile:
    """A small JSON object on disk with atomic writes."""

    def __init__(self, path: Path, lock: threading.Lock | None = None):
        self.path = path
        self._lock = lock or threading.Lock()

    def load(self) -> dict[str, Any]:
        with self._lock:
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
            except FileNotFoundError:
                return {}
            except (OSError, ValueError) as exc:
                print(f"{self.path.name} is unreadable ({type(exc).__name__}), starting fresh")
                self._set_aside()
                return {}
            if not isinstance(data, dict):
                self._set_aside()
                return {}
            return data

    def save(self, data: dict[str, Any]) -> bool:
        """Write the data; a full or read-only disk must not stop the robot."""
        with self._lock:
            try:
                text = json.dumps(data, ensure_ascii=False, indent=1)
                write_atomic(self.path, text.encode("utf-8"))
                return True
            except OSError as exc:
                print(f"could not save {self.path.name}: {exc.strerror}")
                return False

    def delete(self) -> None:
        with self._lock:
            self.path.unlink(missing_ok=True)
            self.path.with_suffix(".corrupt").unlink(missing_ok=True)

    def _set_aside(self) -> None:
        try:
            os.replace(self.path, self.path.with_suffix(".corrupt"))
        except OSError:
            pass


def clear_directory(path: Path) -> None:
    """Delete everything inside one of Yamper's own directories."""
    if not path.is_dir():
        return
    for entry in path.iterdir():
        if entry.is_dir() and not entry.is_symlink():
            shutil.rmtree(entry, ignore_errors=True)
        else:
            entry.unlink(missing_ok=True)
