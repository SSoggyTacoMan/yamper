"""Exercise interaction modes, cancellation and V1 model tools without paid providers."""

import asyncio
from functools import partial
from threading import Event
from unittest.mock import Mock

import numpy as np
import pytest
from websockets.asyncio.client import connect
from yamper import errors
from yamper.apps import MAX_ROUNDS, THINK, ToolCall
from yamper.toolbox import RESEARCH

from . import bridge
from .companion import Command, Companion
from .dashboard import Prompt
from .test_bridge import AUTH, bench
from .test_companion import PANEL, provider


async def record(client, number, mode=""):
    await client.send(f"start {number} {mode}".rstrip())
    await client.send(bridge.HEADER.pack(number) + bytes(8))
    await client.send(f"stop {number} 0 50 0 80")
    assert await client.recv() == f"thinking {number}"


async def receive(client, number):
    commands = []
    while (message := await client.recv()) != f"idle {number}":
        if isinstance(message, str):
            assert not message.startswith("error")
            commands.append(message)
    return commands


def test_follow_up_only_when_requested_and_never_after_echo_quiet_or_exit():
    ai = provider(
        "What is Mars?",
        "Mars is a planet.",
        "What is Mars?",
        errors.ServiceError(errors.NO_SPEECH, "stt"),
        "Bye",
        "Forget everything",
    )
    ai.stream.side_effect = [iter(["Mars is a planet."]), iter(["Mars is red."])]

    async def run():
        async with (
            bench(partial(bridge.voice_reply, ai)) as url,
            connect(url, additional_headers=AUTH) as client,
        ):
            assert await client.recv() == "ready 1"
            for number, mode in enumerate(["chat", "follow", "chat", "follow", "chat", "chat"], 1):
                await record(client, number, mode)
                commands = await receive(client, number)
                assert (f"follow {number}" in commands) == (number in (1, 3))
                if mode == "follow":
                    assert not commands

    asyncio.run(run())
    assert ai.stream.call_count == 2


def test_cancel_after_first_frame_does_not_arm_confirmation():
    ai = provider("forget everything")
    ai.speak.return_value = bridge.dsp.Clip(np.ones(16000, dtype=np.int16), 16000)
    seen = []

    def reply(audio, turn):
        seen.append(turn)
        turn.companion.local("Remember that I like snow", 0, PANEL)
        yield from bridge.voice_reply(ai, audio, turn)

    async def run():
        async with bench(reply) as url, connect(url, additional_headers=AUTH) as client:
            assert await client.recv() == "ready 1"
            await record(client, 1, "chat")
            while not isinstance(await client.recv(), bytes):
                pass
            await client.send("cancel 1")
            await receive(client, 1)

    asyncio.run(run())
    pup = seen[0].companion
    pup.local("Yes", 0, PANEL)
    assert pup.memory.facts == ["I like snow"]


def test_forget_acknowledges_its_own_chat_reset():
    ai = provider("Remember that I like snow", "Forget the last thing")
    turns = []

    def reply(audio, turn):
        turns.append(turn)
        yield from bridge.voice_reply(ai, audio, turn)

    async def run():
        async with bench(reply) as url, connect(url, additional_headers=AUTH) as client:
            assert await client.recv() == "ready 1"
            await record(client, 1)
            await receive(client, 1)
            await record(client, 2)
            assert "speaking 2" in await receive(client, 2)

    asyncio.run(run())
    pup = turns[-1].companion
    assert not pup.memory.facts
    assert turns[-1].revision == pup.chat_revision
    assert turns[-1].heard == ""
    assert "forgot" in ai.speak.call_args.args[0].lower()
    assert "snow" not in ai.speak.call_args.args[0].lower()


def test_prefetch_during_playback_commits_only_after_last_frame():
    advanced = Event()
    frames = []

    def reply(audio, turn):
        yield bytes(bridge.FRAME_BYTES * 3)
        advanced.set()
        turn.delivered = lambda: frames.append("committed")
        yield bytes(2)

    class Socket:
        async def send(self, message):
            if isinstance(message, bytes):
                frames.append("frame")
                if len(frames) == 1:
                    assert await asyncio.to_thread(advanced.wait, 1)

    asyncio.run(bridge.play(Mock(send=Socket().send), 1, reply, b"", bridge.Turn(0)))
    assert frames == ["frame"] * 4 + ["committed"]


def test_delivery_after_chat_reset_is_ignored():
    ai = provider("Tell me about Mars")
    ai.stream.return_value = iter(["A planet."])
    pup = Companion()
    turn = bridge.Turn(0, pup, PANEL, revision=pup.chat_revision)
    list(bridge.voice_reply(ai, bytes(8), turn))
    assert turn.delivered
    pup.clear_chat()
    turn.delivered()
    assert not pup.history and not pup.last_reply


def test_delayed_confirmation_is_not_rearmed_after_chat_reset():
    pup = Companion()
    pup.local("Remember that I like snow", 0, PANEL)
    ai = provider("forget everything")
    turn = bridge.Turn(0, pup, PANEL, revision=pup.chat_revision)
    list(bridge.voice_reply(ai, bytes(8), turn))
    assert turn.delivered
    pup.clear_chat()
    turn.delivered()
    pup.local("yes", 0, PANEL)
    assert pup.memory.facts == ["I like snow"]
    assert not pup.last_reply


def test_play_skips_stale_delivery_and_dashboard_lines():
    pup = Companion()
    dashboard = Mock()
    delivered = Mock()
    turn = bridge.Turn(0, pup, PANEL, dashboard=dashboard, revision=pup.chat_revision)

    def reply(audio, context):
        context.heard = "private question"
        context.answer = "private answer"
        context.delivered = delivered
        yield bytes(2)

    class Socket:
        async def send(self, message):
            if message == "speaking 1":
                pup.clear_chat()

    asyncio.run(bridge.play(Mock(send=Socket().send), 1, reply, b"", turn))
    delivered.assert_not_called()
    dashboard.line.assert_not_called()


def test_stale_silent_turn_closes_idle_not_error():
    pup = Companion()
    turn = bridge.Turn(
        0, pup, PANEL, prompt=Prompt(1, "Repeat", True, True), revision=pup.chat_revision
    )
    pup.clear_chat()

    def reply(audio, context):
        yield from ()

    class Socket:
        def __init__(self):
            self.messages = []

        async def send(self, message):
            self.messages.append(message)

    socket = Socket()
    asyncio.run(bridge.play(Mock(send=socket.send), 1, reply, b"", turn))
    assert socket.messages[-1] == "idle 1"
    assert "error 1" not in socket.messages


def test_thinking_web_and_reports_stay_in_session():
    ai = provider("Research the weather")
    ai.can_search.return_value = ai.can_think.return_value = True
    ai.stream.side_effect = [
        iter([ToolCall("1", THINK, {})]),
        iter([ToolCall("2", "research", {"question": "Utrecht weather", "ignored": "x"})]),
        iter(["[happy] It looks sunny."]),
    ]
    ai.search.return_value = ("# Weather\nSunny.", [["Weather station", "https://example.org"]])
    pup = Companion()
    turn = bridge.Turn(0, pup, PANEL)
    chunks = list(bridge.voice_reply(ai, bytes(4), turn, web=True, think=True))
    assert Command("work", "reading") in chunks
    assert [call.kwargs["deep"] for call in ai.stream.call_args_list] == [False, True, True]
    ai.search.assert_called_once_with("Utrecht weather", RESEARCH, deep=True)
    assert ai.stream.call_args.args[0][-1]["role"] == "tool"
    assert not pup.reports.items
    assert turn.delivered
    turn.delivered()
    report, _ = pup.local("Read last report", 0, PANEL)
    sources, _ = pup.local("What sources did you use?", 0, PANEL)
    assert report and "Sunny" in report.speech
    assert sources and "Weather station" in sources.speech
    assert not Companion().reports.items
    pup.local("Forget everything", 0, PANEL)
    pup.local("Yes", 0, PANEL)
    assert not pup.reports.items


@pytest.mark.parametrize("web", [False, True])
def test_model_cannot_exceed_budget_or_issue_device_actions(web):
    ai = provider("Find out about Utrecht")
    ai.can_search.return_value = True
    ai.search.return_value = ("warm", [])
    ai.stream.side_effect = [
        iter(
            [ToolCall("0", "set_timer", {"seconds": 1})]
            + [ToolCall(str(i), "web_search", {"question": "Utrecht"}) for i in range(1, 20)]
        ),
        iter(["All done."]),
    ]
    turn = bridge.Turn(0, Companion(), PANEL)
    result = list(bridge.voice_reply(ai, bytes(4), turn, web=web))
    assert ai.search.call_count == (MAX_ROUNDS - 1 if web else 0)
    assert not any(isinstance(c, Command) and c.name == "timer" for c in result)
    assert not ai.stream.call_args.args[1]
    ai.can_think.assert_not_called()


def test_timing_log_omits_speech_and_failure_details(capsys):
    ai = provider("My name is SecretName", RuntimeError("private failure"))
    socket = Mock()

    async def send(message):
        pass

    socket.send = send
    for i in range(2):
        turn = bridge.Turn(0, timings=True)
        asyncio.run(bridge.play(socket, i + 1, partial(bridge.voice_reply, ai), bytes(640), turn))
    first, second = capsys.readouterr().out.splitlines()
    assert "outcome=ok input_ms=20" in first and "segments=1" in first
    assert "first_frame_ms=-" not in first and "SecretName" not in first
    assert "outcome=error" in second and "first_frame_ms=-" in second
    assert "private" not in second
