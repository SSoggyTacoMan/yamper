"""Cross-check the firmware's schedule wire format and the shared V1 skills."""

import asyncio
from functools import partial

import pytest
from websockets.asyncio.client import connect
from yamper.clock import VirtualClock
from yamper.timers import ALARM, REMINDER, TIMER

from . import bridge
from .companion import Command, Companion
from .schedule import Slot, decode
from .test_bridge import AUTH, bench
from .test_companion import PANEL, provider
from .test_conversation import receive


def test_new_firmware_gets_add_drop_and_named_reminders_without_chat():
    ai = provider(
        "Set a 15 second timer called eggs",
        "Remind me to drink tea in two minutes",
        "Cancel all timers",
        "List reminders",
    )

    async def run():
        async with (
            bench(partial(bridge.voice_reply, ai)) as url,
            connect(url, additional_headers=AUTH) as client,
        ):
            assert await client.recv() == "ready 1"

            async def turn(number, left, schedule):
                await client.send(f"start {number}")
                await client.send(bridge.HEADER.pack(number) + bytes(8))
                await client.send(f"stop {number} {left} 50 0 80 {schedule}")
                assert await client.recv() == f"thinking {number}"
                return await receive(client, number)

            assert (await turn(1, 0, "-"))[0] == "add 1 t15:65676773"
            assert (await turn(2, 12, "t12:65676773"))[0] == "add 2 r120:6472696e6b20746561"
            assert (await turn(3, 10, "t10,a57,r117:746561,t3597"))[0] == "drop 3 9"
            await turn(4, 115, "r115:6472696e6b20746561")
            assert "drink tea" in ai.speak.call_args.args[0]

    asyncio.run(run())
    ai.stream.assert_not_called()


@pytest.mark.parametrize(
    ("wire", "left"),
    [
        ("-", 1),
        ("t1", 0),
        ("t0", 0),
        ("t86401", 86401),
        ("t5,a4", 5),
        ("r15", 15),
        ("t1:ff", 1),
        ("t1:0", 1),
        ("t1:00", 1),
        ("x2", 2),
        ("t1:" + "41" * 31, 1),
        (",".join(["a10"] * 9), 10),
    ],
)
def test_reject_invalid_schedule(wire, left):
    with pytest.raises(ValueError):
        decode(wire, left)


def test_alarm_uses_configured_clock_and_timer_confirmation_survives_turn():
    pup = Companion(clock=VirtualClock(1800000000))
    pup.settings.set("timezone", "Europe/Amsterdam")
    now = pup.now()
    upcoming = (now.hour + 1) % 24
    reply, change = pup.local(
        f"Set an alarm for {upcoming % 12 or 12}:00 {'pm' if upcoming >= 12 else 'am'}",
        0,
        PANEL,
        (),
    )
    assert reply and "Alarm set" in reply.speech
    assert change == Command("add", f"a{3600 - now.minute * 60 - now.second}")
    reply, change = pup.local("Set a timer", 0, PANEL, ())
    assert reply and reply.listen and not change
    _, change = pup.local("Five minutes", 0, PANEL, ())
    assert change == Command("add", "t300")


@pytest.mark.parametrize(
    "text",
    [
        "set a timer for 2 minutes or five minutes",
        "don't set a timer for 10 minutes",
        "remind me to water every plant in the house and the garden in five minutes",
        "set a timer for 25 hours",
    ],
)
def test_ambiguous_or_unsupported_requests_do_not_change_board(text):
    _, change = Companion().local(text, 0, PANEL, ())
    assert not change


def test_full_device_and_expired_snapshot_cannot_mutate_another_deadline():
    pup = Companion()
    slots = (Slot("timer", 15),) * 8
    reply, change = pup.local("Set a five minute timer", 15, PANEL, slots)
    assert reply and "eight" in reply.speech and not change
    reply, change = pup.local("Cancel my timer", 15, PANEL, slots, 15.1)
    assert reply and "due" in reply.speech and not change
    _, change = pup.local("Cancel all timers", 15, PANEL, slots)
    assert change == Command("drop", "255")


@pytest.mark.parametrize(
    "text",
    [
        "Remind me in five minutes to exercise for two minutes",
        "Remind me to exercise for two minutes in five minutes",
    ],
)
def test_reminder_uses_the_matched_duration_and_label(text):
    reply, change = Companion().local(text, 0, PANEL, ())
    assert reply and reply.speech == "Okay, I'll remind you in 5 minutes."
    assert change == Command("add", Slot(REMINDER, 300, "exercise for two minutes").encode())


def test_cancel_all_mask_cannot_outlive_its_sorted_snapshot():
    slots = (Slot(TIMER, 5), Slot(ALARM, 60), Slot(REMINDER, 120, "tea"))
    reply, change = Companion().local("Cancel all timers", 5, PANEL, slots, 5.1)
    assert reply and "due" in reply.speech and not change

    reply, change = Companion().local("Cancel all timers", 5, PANEL, slots, 4.9)
    assert reply and change == Command("drop", "1")
