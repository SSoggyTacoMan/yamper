"""Unit tests for schedule request validation and wire encoding."""

import pytest
from yamper.timers import ALARM, REMINDER, TIMER

from .schedule import Slot, requested


def test_requested_normalises_labels_and_rounds_absolute_times_up():
    now = 1000.0

    assert requested({"seconds": 30, "label": " tea  "}, now) == Slot(TIMER, 30, "tea")
    assert requested({"at": 1001.2, "label": " drink   tea "}, now) == Slot(
        REMINDER, 2, "drink tea"
    )
    assert requested({"at": 1001}, now) == Slot(ALARM, 1)


@pytest.mark.parametrize(
    "data",
    [
        {"seconds": True},
        {"seconds": 1.0},
        {"seconds": 0},
        {"seconds": 86401},
        {"seconds": 1, "at": 1001},
        {"at": True},
        {"at": 1001, "label": "é"},
        {"at": 1001, "label": "x" * 31},
        {"label": "missing time"},
        {},
    ],
)
def test_requested_rejects_invalid_times_and_labels(data):
    with pytest.raises(ValueError):
        requested(data, 1000.0)


def test_slot_encoding_uses_ascii_hex_labels():
    assert Slot(TIMER, 5, "tea").encode() == "t5:746561"
    assert Slot(ALARM, 5).encode() == "a5"
