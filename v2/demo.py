"""Run one simulated device turn against a temporary loopback bridge."""

import argparse
import asyncio
import secrets
from contextlib import ExitStack
from functools import partial
from time import monotonic

import numpy as np
from websockets.asyncio.client import connect

from . import bridge


async def demo(mic: bool = False, live: bool = False) -> None:
    token = secrets.token_urlsafe(32)
    reply: bridge.Reply = partial(bridge.voice_reply, bridge.CloudAI()) if live else bridge.echo
    async with bridge.server("127.0.0.1", 0, token, reply) as listener:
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
            if not received or (not live and sent != received):
                raise RuntimeError("Missing or incorrect audio")
            print(f"Received {len(received) // 2} samples. Turn complete.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mic", action="store_true", help="Record four seconds and play the reply")
    parser.add_argument(
        "--live", action="store_true", help="Send recording to configured providers"
    )
    args = parser.parse_args()
    if args.live and not args.mic:
        parser.error("--live requires --mic")
    asyncio.run(demo(args.mic, args.live))
