"""Simulated ESP32 turns over real loopback WebSockets, without cloud calls."""

import asyncio
import io
import wave
from contextlib import asynccontextmanager
from functools import partial
from threading import Event
from unittest.mock import Mock

import numpy as np
import pytest
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosedError

from . import bridge
from .countdown import timer_request

TOKEN = "test" * 10
AUTH = {"Authorization": f"Bearer {TOKEN}"}


@asynccontextmanager
async def bench(reply=bridge.echo):
    async with (
        asyncio.timeout(5),
        bridge.server("127.0.0.1", 0, TOKEN, reply) as listener,
    ):
        port = listener.sockets[0].getsockname()[1]
        yield f"ws://127.0.0.1:{port}/v2"


def test_audio_round_trip():
    async def run():
        async with bench() as url, connect(url, additional_headers=AUTH) as client:
            assert await client.recv() == "ready 1"
            await client.send("start 257")
            header = b"\x00\x00\x01\x01"
            full = header + b"\x34\x12" * 320
            tail = header + b"\xff\xff"
            await client.send(full)
            await client.send(tail)
            await client.send("stop 257")
            assert [await client.recv() for _ in range(5)] == [
                "thinking 257",
                "speaking 257",
                full,
                tail,
                "idle 257",
            ]

    asyncio.run(run())


def test_authentication_and_exclusive_access():
    async def run():
        async with bench() as url, connect(url, additional_headers=AUTH) as client:
            assert await client.recv() == "ready 1"
            for headers, code in [({}, 1008), (AUTH, 1013)]:
                async with connect(url, additional_headers=headers) as other:
                    with pytest.raises(ConnectionClosedError):
                        await other.recv()
                    assert other.close_code == code

    asyncio.run(run())


@pytest.mark.parametrize(
    "bad",
    [
        "start 1",
        "stop 2",
        "start 4294967296",
        "start 2 0",
        "start 2 unexpected",
        "start 2 follow 0",
        "cancel 1 follow",
        "stop 1 chat",
        "stop 1 86401",
        "stop 1 0 101 0 80",
        "stop 1 0 50 2 80",
        "stop 1 0 50 0 0",
        "stop 1 0 50 0 101",
        "stop 1 -1",
        "cancel 1 0",
        b"\x00\x00\x00\x01\xff",
        b"\x00\x00\x00\x02\x00\x00",
        b"\x00\x00\x00\x01",
    ],
)
def test_bad_input_closes_session(bad):
    async def run():
        async with bench() as url, connect(url, additional_headers=AUTH) as client:
            assert await client.recv() == "ready 1"
            await client.send("start 1")
            await client.send(bad)
            with pytest.raises(ConnectionClosedError):
                await client.recv()
            assert client.close_code == 1008

    asyncio.run(run())


def test_cancel_and_interrupt_in_flight_provider():
    entered = Event()
    exited = Event()

    def slow(recording, context):
        entered.set()
        if context.cancelled.wait(timeout=2):
            exited.set()
        yield recording

    async def run():
        async with bench(slow) as url, connect(url, additional_headers=AUTH) as client:
            assert await client.recv() == "ready 1"
            await client.send("start 1")
            await client.send(b"\x00\x00\x00\x01\x42\x00")
            await client.send("stop 1")
            assert await client.recv() == "thinking 1"
            assert await asyncio.to_thread(entered.wait, 1)
            await client.send("start 2")
            await client.send("cancel 2")
            assert await client.recv() == "idle 2"
            assert await asyncio.to_thread(exited.wait, 1)
            await client.send("start 3")
            await client.send("stop 3")
            assert await client.recv() == "idle 3"

    asyncio.run(run())


def test_voice_uses_v1_providers_and_returns_mono_at_16khz():
    ai = Mock()
    ai.transcribe.return_value = "Hello"
    ai.stream.return_value = iter(["<think>private</think>Hi ", "there!"])
    ai.speak.return_value = bridge.dsp.Clip(np.ones(240, dtype=np.int16), 24000)

    async def run():
        async with (
            bench(partial(bridge.voice_reply, ai)) as url,
            connect(url, additional_headers=AUTH) as client,
        ):
            assert await client.recv() == "ready 1"
            await client.send("start 1")
            await client.send(b"\x00\x00\x00\x01\x42\x00")
            await client.send("stop 1")
            assert await client.recv() == "thinking 1"
            assert await client.recv() == "speaking 1"
            audio = await client.recv()
            assert isinstance(audio, bytes)
            assert audio[:4] == b"\x00\x00\x00\x01"
            assert len(audio[4:]) == 160 * 2
            assert await client.recv() == "idle 1"

    asyncio.run(run())
    with wave.open(io.BytesIO(ai.transcribe.call_args.args[0])) as wav:
        assert (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) == (16000, 1, 2)
        assert wav.readframes(1) == b"\x42\x00"
    assert ai.stream.call_args.args[0][-1] == {"role": "user", "content": "Hello"}
    assert ai.speak.call_args.args[0] == "Hi there!"


def test_reject_weak_token_or_external_plaintext():
    with pytest.raises(ValueError, match="TOKEN"):
        bridge.server("127.0.0.1", 0, "", bridge.echo)
    with pytest.raises(ValueError, match="cert"):
        bridge.server("0.0.0.0", 0, TOKEN, bridge.echo)


@pytest.mark.parametrize(
    ("text", "left", "command", "spoken"),
    [
        ("Hey Yamper, set a timer for two minutes and 30 seconds.", 0, 150, "2 minutes"),
        ("Start a five-second timer", 0, 5, "5 seconds"),
        ("Timer for half an hour", 0, 1800, "30 minutes"),
        ("Timer for one hour and a half", 0, 5400, "1 hour"),
        ("Set a 2.5 minute timer", 0, 150, "2 minutes"),
        ("Timer for 25 hours", 0, None, "between"),
        ("Timer for zero minutes", 0, None, "between"),
        ("Timer for a second", 60, None, "already running"),
        ("How much time is left on my timer?", 70, None, "1 minute and 10 seconds"),
        ("Stop my timer", 52, 0, "cancelled"),
        ("Cancel timer", 0, None, "No timer"),
        ("Set a timer for 10 minutes", None, None, "doesn't support"),
    ],
)
def test_voice_timer(text, left, command, spoken):
    ai = Mock()
    ai.transcribe.return_value = text
    ai.speak.return_value = bridge.dsp.Clip(np.ones(160, dtype=np.int16), 16000)

    async def run():
        async with (
            bench(partial(bridge.voice_reply, ai)) as url,
            connect(url, additional_headers=AUTH) as client,
        ):
            assert await client.recv() == "ready 1"
            await client.send("start 7")
            await client.send(bridge.HEADER.pack(7) + bytes(8))
            await client.send("stop 7" if left is None else f"stop 7 {left}")
            assert await client.recv() == "thinking 7"
            if command is not None:
                assert await client.recv() == f"timer 7 {command}"
            assert await client.recv() == "speaking 7"
            assert isinstance(await client.recv(), bytes)
            assert await client.recv() == "idle 7"

    asyncio.run(run())
    ai.stream.assert_not_called()
    assert spoken in ai.speak.call_args.args[0]


def test_timer_starts_even_when_speech_provider_fails():
    ai = Mock()
    ai.transcribe.return_value = "Set a 10 second timer"
    ai.speak.side_effect = RuntimeError("private message")

    async def run():
        async with (
            bench(partial(bridge.voice_reply, ai)) as url,
            connect(url, additional_headers=AUTH) as client,
        ):
            assert await client.recv() == "ready 1"
            await client.send("start 1")
            await client.send(bridge.HEADER.pack(1) + bytes(2))
            await client.send("stop 1 0")
            assert await client.recv() == "thinking 1"
            assert await client.recv() == "timer 1 10"
            assert await client.recv() == "error 1"

    asyncio.run(run())


def test_timer_interrupts_playback_and_new_turn_can_start():
    async def run():
        async with bench() as url, connect(url, additional_headers=AUTH) as client:
            assert await client.recv() == "ready 1"
            await client.send("start 1")
            frame = bridge.HEADER.pack(1) + bytes(640)
            for _ in range(50):
                await client.send(frame)
            await client.send("stop 1 1")
            assert await client.recv() == "thinking 1"
            assert await client.recv() == "speaking 1"
            assert await client.recv() == frame
            await client.send("cancel 1")
            while (reply := await client.recv()) != "idle 1":
                assert reply == frame
            await client.send("start 3")
            await client.send("stop 3 0")
            assert await client.recv() == "idle 3"

    asyncio.run(run())


def test_only_explicit_commands_can_change_timer():
    for text in (
        "Don't set a five-minute timer",
        "What is a timer?",
        "Timer for 2 minutes or five minutes",
        "Explain how to set a timer for 10 minutes",
        "How long is a day?",
    ):
        result = timer_request(text, 0)
        assert result is None or result.seconds is None
