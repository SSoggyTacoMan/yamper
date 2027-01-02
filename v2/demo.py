"""Test V2 voice transport or try local skills in a text session."""

import argparse
import asyncio
import math
import secrets
from contextlib import ExitStack
from functools import partial
from time import monotonic

import numpy as np
from websockets.asyncio.client import connect

from . import bridge
from .companion import Companion, Levels
from .schedule import Slot, decode


def text_demo() -> None:
    """Run the same local skills without a microphone, provider or saved profile."""
    pup = Companion()
    levels = Levels(50, False, 80)
    pending: list[tuple[float, Slot]] = []
    print("Local skills only. Try 'my name is Alex', 'what is my name?' or 'volume up'.")
    while True:
        try:
            text = input("You > ").strip()
        except (EOFError, KeyboardInterrupt):
            return
        if not text or text == "/quit":
            return
        now = monotonic()
        pending = [(due, slot) for due, slot in pending if due > now]
        slots = tuple(Slot(s.kind, math.ceil(due - now), s.label) for due, s in pending)
        reply, command = pup.local(text, slots[0].seconds if slots else 0, levels, slots)
        if not reply:
            print("This would go to the chat provider in live mode.")
            continue
        if command:
            print(f"Device > {command.name} {command.value}")
            if command.name == "add":
                seconds = int(command.value.split(":")[0][1:])
                pending.append((now + seconds, decode(command.value, seconds)[0]))
                pending.sort(key=lambda pair: pair[0])
            elif command.name == "drop":
                pending = [
                    item for i, item in enumerate(pending) if not int(command.value) & (1 << i)
                ]
            levels = Levels(pup.settings.volume, pup.settings.muted, pup.settings.brightness)
        print(f"Yamper [{reply.emotion}] > {reply.speech or '(silent)'}")
        if reply.speech and not reply.listen:
            pup.finish(text, reply.speech, chat=False)


async def demo(mic: bool = False, live: bool = False, timings: bool = False) -> None:
    token = secrets.token_urlsafe(32)
    reply: bridge.Reply = partial(bridge.voice_reply, bridge.CloudAI()) if live else bridge.echo
    async with bridge.server("127.0.0.1", 0, token, reply, timings=timings) as listener:
        port = listener.sockets[0].getsockname()[1]
        headers = {"Authorization": f"Bearer {token}"}
        async with (
            asyncio.timeout(105),
            connect(f"ws://127.0.0.1:{port}/v2", additional_headers=headers) as client,
        ):
            if await client.recv() != "ready 1":
                raise RuntimeError("Unexpected bridge version")
            header = bridge.HEADER.pack(1)
            sent, received = bytearray(), bytearray()
            with ExitStack() as devices:
                if mic:
                    import sounddevice as sd

                    print("Recording four seconds now.", flush=True)
                    source = devices.enter_context(
                        sd.RawInputStream(samplerate=bridge.RATE, dtype="int16", channels=1)
                    )
                await client.send("start 1")
                for i in range(200 if mic else 10):
                    if mic:
                        data, overflow = await asyncio.to_thread(source.read, bridge.SAMPLES)
                        if overflow:
                            raise RuntimeError("Microphone overflow")
                        frame = bytes(data)
                    else:
                        frame = np.full(bridge.SAMPLES, i + 1, dtype="<i2").tobytes()
                        await asyncio.sleep(0.02)
                    sent.extend(frame)
                    await client.send(header + frame)
            await client.send("stop 1")
            stopped = monotonic()
            with ExitStack() as playback:
                while True:
                    message = await client.recv()
                    if message == "idle 1":
                        break
                    if message in ("thinking 1", "speaking 1"):
                        print(message)
                        continue
                    if not isinstance(message, bytes) or not message.startswith(header):
                        raise RuntimeError("Voice turn failed or received unexpected frame")
                    if not received:
                        print(f"First audio frame after {(monotonic() - stopped) * 1000:.0f} ms")
                        if mic:
                            sink = playback.enter_context(
                                sd.RawOutputStream(
                                    samplerate=bridge.RATE, dtype="int16", channels=1
                                )
                            )
                    received.extend(message[4:])
                    if mic:
                        await asyncio.to_thread(sink.write, message[4:])
            if not live and sent != received:
                raise RuntimeError("Missing or incorrect audio")
            print(f"Received {len(received) // 2} samples. Turn complete.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--mic", action="store_true", help="Record four seconds and play the reply")
    mode.add_argument("--text", action="store_true", help="Try local skills without cloud calls")
    parser.add_argument(
        "--live", action="store_true", help="Send recording to configured providers"
    )
    parser.add_argument("--timings", action="store_true", help="Print bridge timing counters")
    args = parser.parse_args()
    if args.live and not args.mic:
        parser.error("--live requires --mic")
    if args.text:
        text_demo()
    else:
        asyncio.run(demo(args.mic, args.live, args.timings))
