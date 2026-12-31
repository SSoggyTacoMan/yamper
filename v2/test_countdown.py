"""Unit tests for strict spoken countdown parsing and timer replies."""

import pytest

from .countdown import LIMIT, TimerReply, duration_seconds, timer_request


@pytest.mark.parametrize(
    ("phrase", "seconds"),
    [
        ("two minutes and 30 seconds", 150),
        ("half an hour", 1800),
        ("one hour and a half", 5400),
        ("2.5 minutes", 150),
        ("24 hours", LIMIT),
    ],
)
def test_duration_seconds_accepts_complete_durations(phrase, seconds):
    assert duration_seconds(phrase) == seconds


@pytest.mark.parametrize(
    "phrase",
    [
        "",
        "five minutes or ten minutes",
        "don't set a five minute timer",
        "five minutes later",
        "five minutes and",
        "2.5.3 minutes",
    ],
)
def test_duration_seconds_rejects_ambiguous_or_partial_phrases(phrase):
    assert duration_seconds(phrase) is None


@pytest.mark.parametrize(
    ("text", "remaining", "reply"),
    [
        (
            "set a timer for 1.2 seconds",
            0,
            TimerReply("Timer set for 2 seconds.", 2),
        ),
        (
            "set a timer for 24 hours",
            0,
            TimerReply("Timer set for 1 day.", LIMIT),
        ),
        (
            "set a timer for 0 seconds",
            0,
            TimerReply("Try a timer between one second and 24 hours."),
        ),
        (
            "set a timer for 25 hours",
            0,
            TimerReply("Try a timer between one second and 24 hours."),
        ),
        ("cancel my timer", 10, TimerReply("Timer cancelled.", 0)),
        ("cancel my timer", 0, TimerReply("No timer is running.")),
        (
            "how much time is left on my timer?",
            70,
            TimerReply("You have 1 minute and 10 seconds left."),
        ),
        ("check my timer", 0, TimerReply("No timer is running.")),
        (
            "set a timer for 5 minutes",
            None,
            TimerReply("This device doesn't support timers yet."),
        ),
        (
            "set a timer for 5 minutes",
            1,
            TimerReply("One timer is already running. Cancel it before setting another."),
        ),
    ],
)
def test_timer_request_returns_exact_device_action(text, remaining, reply):
    assert timer_request(text, remaining) == reply


@pytest.mark.parametrize(
    "text",
    [
        "don't set a five-minute timer",
        "what is a timer?",
        "explain how to set a timer for 10 minutes",
    ],
)
def test_timer_request_ignores_non_commands(text):
    assert timer_request(text, 0) is None


def test_timer_request_rejects_an_ambiguous_duration_without_starting_a_timer():
    assert timer_request("timer for 2 minutes or five minutes", 0) == TimerReply(
        "Try a timer between one second and 24 hours."
    )
