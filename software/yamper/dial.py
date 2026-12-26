"""What someone does with the dial: turn it, press it, or hold it."""

from __future__ import annotations

from dataclasses import dataclass

from .clock import Clock
from .hardware import DialInput

HOLD_SECONDS = 0.7
VOLUME_STEP = 5  # percent for one click; the 20 clicks of one turn go from silent to loudest


@dataclass(frozen=True)
class Moved:
    clicks: int = 0
    tapped: bool = False
    held: bool = False

    def __bool__(self) -> bool:
        return bool(self.clicks or self.tapped or self.held)


class Dial:
    def __init__(self, source: DialInput, clock: Clock | None = None):
        self._source = source
        self._clock = clock or Clock()
        self._down_since: float | None = None
        self._handled = False  # turned or held since it was pressed, so letting go means nothing

    def read(self) -> Moved:
        """What happened since the last question."""
        clicks = self._source.turned()
        now = self._clock.monotonic()
        if self._source.is_pressed():
            if self._down_since is None:
                self._down_since, self._handled = now, False
            self._handled = self._handled or clicks != 0
            if not self._handled and now - self._down_since >= HOLD_SECONDS:
                self._handled = True
                return Moved(clicks, held=True)
            return Moved(clicks)
        tapped = self._down_since is not None and not self._handled
        self._down_since = None
        return Moved(clicks, tapped=tapped)

    def cleanup(self) -> None:
        self._source.cleanup()
