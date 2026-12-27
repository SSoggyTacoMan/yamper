"""The short menu behind a long press on the dial.

Turn to choose, press to pick, hold or wait to leave. Every choice is spoken, also without
internet: the lines are fixed, so they come from the speech cache or from the voice on the
robot itself.
"""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING

from . import network, wake

if TYPE_CHECKING:
    from .robot import Robot

LEAVE_SECONDS = 12.0
BRIGHTNESS_STEP = 10
WAKE_WORDS = (
    (wake.YAMPER, "Hey Yamper"),
    ("hey jarvis", "Hey Jarvis"),
    (wake.OFF, "Off"),
)

BRIGHTNESS, WAKE_WORD, PAIRING = "Brightness", "Wake word", "Pairing code"
WIFI, STATUS, SLEEP = "WiFi setup", "Status", "Sleep"
ITEMS = (BRIGHTNESS, WAKE_WORD, PAIRING, WIFI, STATUS, SLEEP)

OPEN_LINE = "Menu. Turn me to choose, and press to pick."
BRIGHTNESS_LINE = "Turn to change how bright my eyes are, then press."
WAKE_LINE = "Which wake word? It works while I am charging."
HOME_LINE = "I already have a home. Give me away on my website first."
NO_WIFI_LINE = "I need WiFi before I can show a code."
CODE_LINE = "Type the code from my eyes on my website."
WIFI_LINE = "Pick Yamper Setup in the WiFi list of your phone."
DONE_LINE = "Okay!"
SLEEP_LINE = "Good night! Press my button to wake me."


def brightness_line(percent: int) -> str:
    return f"{percent} percent."


LINES = (
    *(OPEN_LINE, BRIGHTNESS_LINE, WAKE_LINE, HOME_LINE, NO_WIFI_LINE, CODE_LINE, WIFI_LINE),
    *(DONE_LINE, SLEEP_LINE),
    *(f"{item}." for item in ITEMS),
    *(f"{name}." for _, name in WAKE_WORDS),
    *(brightness_line(percent) for percent in range(BRIGHTNESS_STEP, 101, BRIGHTNESS_STEP)),
)


class Menu:
    def __init__(self, robot: Robot):
        self._robot = robot
        self._cancel = threading.Event()

    def run(self) -> str:
        """Returns an action for the robot, for example "sleep", or an empty string."""
        try:
            at = self._choose(ITEMS, OPEN_LINE)
            return self._pick(ITEMS[at]) if at is not None else ""
        finally:
            self._cancel.set()

    # --- Speaking and waiting ---

    def _say(self, line: str) -> None:
        """Start a line, and stop the one that was still being said."""
        self._cancel.set()
        cancel = self._cancel = threading.Event()
        voice = self._robot.voice

        def speak() -> None:
            voice.say(line, common=True, quick=True, cancel=cancel)

        threading.Thread(target=speak, name="menu", daemon=True).start()

    def _wait(self, turned) -> bool:
        """Call ``turned`` for every turn. True when the dial was pressed, False to leave."""
        robot = self._robot
        until = robot.clock.monotonic() + LEAVE_SECONDS
        while robot.running and robot.clock.monotonic() < until:
            robot.watchdog.alive()
            moved = robot.dial.read()
            if moved.held or robot.button.wait_for_press(0):
                return False
            if moved.tapped:
                return True
            if moved.clicks:
                until = robot.clock.monotonic() + LEAVE_SECONDS
                turned(moved.clicks)
            robot.clock.sleep(0.02)
        return False

    def _choose(
        self, names: tuple[str, ...], line: str, title: str = "", at: int = 0
    ) -> int | None:
        eyes = self._robot.eyes

        def show() -> None:
            if title:
                eyes.set_state("menu", left=title, right=names[at])
            else:
                eyes.set_state("menu", left=names[at], at=at, count=len(names))

        def turned(clicks: int) -> None:
            nonlocal at
            at = (at + clicks) % len(names)
            show()
            self._say(f"{names[at]}.")

        show()
        self._say(line)
        return at if self._wait(turned) else None

    # --- What the choices do ---

    def _pick(self, item: str) -> str:
        robot = self._robot
        if item == BRIGHTNESS:
            self._brightness()
        elif item == WAKE_WORD:
            values = [value for value, _ in WAKE_WORDS]
            now = robot.settings.wake_word
            names = tuple(name for _, name in WAKE_WORDS)
            start = values.index(now) if now in values else len(values) - 1
            at = self._choose(names, WAKE_LINE, WAKE_WORD, start)
            if at is not None:
                robot.settings.set("wake_word", values[at])
                self._finish(DONE_LINE)
        elif item == PAIRING:
            if robot.has_home():
                self._finish(HOME_LINE)
            elif not robot.online():
                self._finish(NO_WIFI_LINE)
            else:
                robot.ask_for_pairing()
                self._finish(CODE_LINE)
        elif item == WIFI:
            robot.wifi_told = True  # said here, so not once more when it opens
            if robot.net.state != network.SETUP:
                robot.net.open_setup()
            self._finish(WIFI_LINE)
        elif item == STATUS:
            self._finish(robot.status_line(), fixed=False)
        elif item == SLEEP:
            self._finish(SLEEP_LINE)
            return "sleep"
        return ""

    def _brightness(self) -> None:
        robot = self._robot

        def turned(clicks: int) -> None:
            step = BRIGHTNESS_STEP
            level = round(robot.settings.brightness / step + clicks) * step
            level = min(max(level, step), 100)
            robot.settings.set("brightness", level)
            robot.eyes.set_state("level", percent=level)
            self._say(brightness_line(level))

        robot.eyes.set_state("level", percent=robot.settings.brightness)
        self._say(BRIGHTNESS_LINE)
        if self._wait(turned):
            self._finish(DONE_LINE)

    def _finish(self, line: str, *, fixed: bool = True) -> None:
        """Say how it ended, and wait for it; the button can cut it short."""
        self._cancel.set()
        robot = self._robot
        robot.eyes.set_emotion("happy")
        robot.eyes.set_state("speaking")
        robot.speak(line, common=fixed, quick=fixed or not robot.online())
