"""Keeps Yamper connected, and opens the setup hotspot when that does not work.

Runs in its own thread, so slow WiFi commands never delay the button, the timers or
the eyes. ``step`` does one small piece of work and returns how long to wait before
the next one, which also makes the whole thing testable without a thread.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any, Protocol

from . import config
from .clock import Clock

STARTING, ONLINE, OFFLINE = "starting", "online", "offline"
SETUP, CONNECTING = "setup", "connecting"

BOOT_SECONDS = 20.0  # joining a saved network after boot can take this long
LINKED_SECONDS = 60.0
VISITOR_SECONDS = 120.0  # do not close the hotspot while someone is typing


PROBLEMS = {
    "password": "That password is not right for {}. Try again.",
    "missing": "I can't find {} from here. I only know 2.4 GHz WiFi, not 5 GHz.",
    "failed": "Could not connect to {}. Check the password and try again.",
}


class WifiCommands(Protocol):
    def internet_ok(self) -> bool: ...
    def current_network(self) -> str | None: ...
    def scan(self) -> list[Any]: ...
    def start_hotspot(self) -> str: ...
    def stop_hotspot(self) -> None: ...
    def connect(self, name: str, password: str) -> str: ...
    def forget(self) -> None: ...
    def bars(self) -> int: ...
    def saved_networks(self) -> set[str]: ...
    def remember(self, name: str, password: str) -> bool: ...
    def remove(self, name: str) -> None: ...


class CredentialError(ValueError):
    """The WiFi name or password cannot be right; the message is shown to the owner."""


def check_credentials(name: Any, password: Any) -> tuple[str, str]:
    if not isinstance(name, str) or not name.strip():
        raise CredentialError("Choose a network or type its name.")
    if not isinstance(password, str):
        raise CredentialError("The password must be text.")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in name + password):
        raise CredentialError("The name or password contains invalid characters.")
    if name.startswith("-"):
        raise CredentialError("Names that start with a dash are not supported.")
    if len(name.encode("utf-8")) > 32:
        raise CredentialError("A network name is at most 32 bytes long.")
    if password and not 8 <= len(password) <= 63:
        raise CredentialError("A WiFi password has 8 to 63 characters. Leave it empty for none.")
    return name, password


class Network:
    def __init__(self, wifi: WifiCommands | None = None, clock: Clock | None = None):
        if wifi is None:
            from . import wifi as commands

            wifi = commands
        self._wifi = wifi
        self._clock = clock or Clock()
        self.state = STARTING
        self.linked: Callable[[], bool] = lambda: False  # is the website connected?
        self.name: str | None = None
        self.saved: list[str] = []  # names only, for the website
        self.problem = ""  # shown on the WiFi page after a failed attempt
        self.failed = ""  # the same in one word, for the eyes and the voice
        self.tries = 0  # how many attempts failed
        self.networks: list[Any] = []
        self._since = self._clock.monotonic()
        self._misses = 0
        self._request: tuple[str, str] | None = None
        self._setup_wanted = False
        self._scan_wanted = False
        self._forget_wanted = False
        self._visited = -VISITOR_SECONDS
        self._wake = threading.Event()
        self._stopped = False
        self._thread: threading.Thread | None = None

    @property
    def online(self) -> bool:
        return self.state == ONLINE

    # --- Requests from the WiFi page, the website and the dial ---

    def connect(self, name: str, password: str) -> None:
        self._request = check_credentials(name, password)
        self.problem = self.failed = ""
        self._wake.set()

    def open_setup(self) -> None:
        self._setup_wanted = True
        self._wake.set()

    def request_scan(self) -> None:
        self._scan_wanted = True
        self._wake.set()

    def remember(self, name: Any, password: Any) -> bool:
        """Save one more network, to use when it is in range. Yamper stays where it is."""
        name, password = check_credentials(name, password)
        done = self._wifi.remember(name, password)
        self.look_at_saved()
        return done

    def remove(self, name: str) -> None:
        """Forget one network, but never the one that is in use."""
        if name != self.name:
            self._wifi.remove(name)
        self.look_at_saved()

    def look_at_saved(self) -> None:
        self.saved = sorted(self._wifi.saved_networks())

    def forget(self) -> None:
        """Forget every WiFi network, and wait for a new one."""
        self._forget_wanted = True
        self._wake.set()

    def bars(self) -> int:
        """How strong the WiFi is, from 0 to 3."""
        return self._wifi.bars() if self.state == ONLINE else 0

    def note_visitor(self) -> None:
        self._visited = self._clock.monotonic()

    # --- The thread ---

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="network", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stopped = True
        self._wake.set()
        if self._thread:
            self._thread.join(timeout=2.0)
        if self.state == SETUP:
            self._wifi.stop_hotspot()

    def _run(self) -> None:
        while not self._stopped:
            try:
                pause = self.step()
            except Exception as exc:
                print(f"network: {type(exc).__name__}")
                pause = config.WIFI_RETRY_INTERVAL
            self._wake.wait(pause)
            self._wake.clear()

    def _become(self, state: str) -> None:
        if state != self.state:
            print(f"network: {self.state} -> {state}")
            self.state = state
            self._since = self._clock.monotonic()
        if state == ONLINE:
            self.problem = self.failed = ""
        if state in (ONLINE, OFFLINE):
            self.name = self._wifi.current_network()

    def step(self) -> float:
        if self._request:
            return self._join(*self._request)
        if self._forget_wanted:
            self._forget_wanted = False
            self._wifi.forget()
            self.name = None
            return self._open_hotspot()
        if self._setup_wanted:
            self._setup_wanted = False
            return self._open_hotspot()
        if self._scan_wanted and self.state != SETUP:
            # The small radio of the Pi cannot scan while it is a hotspot itself.
            self._scan_wanted = False
            self.networks = self._wifi.scan() or self.networks
        waited = self._clock.monotonic() - self._since

        if self.state == SETUP:
            busy = self._clock.monotonic() - self._visited < VISITOR_SECONDS
            if waited < config.WIFI_SETUP_TIMEOUT or busy:
                return 2.0
            # Close the hotspot for a moment: maybe the router was only slow.
            self._wifi.stop_hotspot()
            self._become(STARTING)
            return 2.0

        if self._wifi.internet_ok():
            self._misses = 0
            self._become(ONLINE)
            # That connection notices a problem too, so looking every ten seconds is a waste.
            return LINKED_SECONDS if self.linked() else config.WIFI_RETRY_INTERVAL

        self._misses += 1
        if self.state == ONLINE:
            if self._misses >= 2:
                self._become(OFFLINE)
            return 1.0
        patience = BOOT_SECONDS if self.state == STARTING else config.WIFI_SETUP_AFTER
        if waited < patience:
            return 2.0
        if self._wifi.current_network():
            # The WiFi works but the internet does not; a hotspot would not help.
            self._become(OFFLINE)
            return config.WIFI_RETRY_INTERVAL
        return self._open_hotspot()

    def _open_hotspot(self) -> float:
        self.networks = self._wifi.scan() or self.networks
        problem = self._wifi.start_hotspot()
        if problem:
            print("setup hotspot could not start:", problem)
            self._become(OFFLINE)
            self._since = self._clock.monotonic()
            return config.WIFI_RETRY_INTERVAL
        self._become(SETUP)
        return 2.0

    def _join(self, name: str, password: str) -> float:
        self._request = None
        came_from_setup = self.state == SETUP
        self._become(CONNECTING)
        if came_from_setup:
            self._clock.sleep(2)  # let the phone receive the last page first
            self._wifi.stop_hotspot()
            self._clock.sleep(2)
        self.failed = self._wifi.connect(name, password)
        if not self.failed:
            self._become(ONLINE if self._wifi.internet_ok() else OFFLINE)
            return 1.0
        self.problem = PROBLEMS[self.failed].format(name)
        self.tries += 1
        if came_from_setup:
            return self._open_hotspot()
        self._become(STARTING)  # NetworkManager goes back to the previous network
        return 2.0
