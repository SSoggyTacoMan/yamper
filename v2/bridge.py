"""Single-device Yamper bench bridge. Run with PYTHONPATH=software python -m v2.bridge."""

from __future__ import annotations

import argparse
import asyncio
import hmac
import os
import re
import ssl
import struct
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from threading import Event
from time import monotonic

import numpy as np
from websockets.asyncio.server import ServerConnection, serve
from websockets.exceptions import ConnectionClosed
from yamper import config, dsp, persona
from yamper.providers import AI, CloudAI
from yamper.reply_text import ReplyReader

from .companion import Command, Companion, Levels
from .countdown import LIMIT

RATE = 16000
SAMPLES = RATE // 50  # 20 ms per frame
HEADER = struct.Struct("!I")
FRAME_BYTES = 2 * SAMPLES
MAX_SECONDS = 15
MAX_BYTES = 2 * RATE * MAX_SECONDS


@dataclass
class Turn:
    # Legacy clients omit the countdown and cannot accept timer commands.
    remaining: int | None
    companion: Companion = field(default_factory=Companion)
    levels: Levels | None = None
    silent: bool = False
    stopped: float = field(default_factory=monotonic)
    cancelled: Event = field(default_factory=Event)

    def seconds_left(self) -> int | None:
        if self.remaining is None:
            return None
        return max(0, self.remaining - int(monotonic() - self.stopped))


Reply = Callable[[bytes, Turn], Iterator[bytes | Command]]


def echo(recording: bytes, context: Turn) -> Iterator[bytes]:
    yield recording


def pcm(clip: dsp.Clip) -> bytes:
    samples = dsp.normalise(clip).samples
    if not len(samples):
        return b""
    if clip.rate != RATE:
        positions = np.arange(round(clip.seconds * RATE)) * clip.rate / RATE
        samples = np.interp(positions, np.arange(len(samples)), samples)
    return samples.astype("<i2").tobytes()


def voice_reply(ai: AI, recording: bytes, context: Turn) -> Iterator[bytes | Command]:
    wav = dsp.encode_wav(np.frombuffer(recording, dtype="<i2"), RATE)
    text = ai.transcribe(wav).strip()
    if not text or context.cancelled.is_set():
        return
    pup = context.companion
    reply, change = pup.local(text, context.seconds_left(), context.levels)

    def speak(sentence: str, feeling: str | None) -> Iterator[bytes | Command]:
        if context.cancelled.is_set():
            return
        audio = pcm(ai.speak(sentence, config.TTS_VOICE, config.SPEECH_RATE, feeling or ""))
        if not audio:
            raise ValueError("Empty speech clip")
        if context.levels and feeling in persona.EMOTIONS:
            yield Command("face", str(persona.EMOTIONS.index(feeling)))
        yield audio

    if reply:
        arm = pup.defer_question() if reply.listen else None
        if change:
            yield change
        if reply.speech:
            yield from speak(reply.speech, reply.emotion)
        else:
            context.silent = True
        if reply.action == "sleep":
            yield Command("sleep")
        if (
            arm
            and not context.cancelled.is_set()
            and (not context.levels or (not context.levels.muted and context.levels.volume > 0))
        ):
            arm()
        if not context.cancelled.is_set() and reply.speech and not reply.listen:
            pup.finish(text, reply.speech, chat=False)
        return
    reader = ReplyReader()
    for piece in ai.stream(pup.messages(text)):
        if context.cancelled.is_set():
            return
        if isinstance(piece, str):
            for sentence, feeling in reader.feed(piece):
                yield from speak(sentence, feeling)
        if reader.full:
            break
    for sentence, feeling in reader.finish():
        yield from speak(sentence, feeling)
    if reader.text and not context.cancelled.is_set():
        pup.finish(text, reader.text, chat=True)


async def play(
    socket: ServerConnection, turn: int, reply: Reply, recording: bytes, context: Turn
) -> None:
    try:
        async with asyncio.timeout(90):
            await socket.send(f"thinking {turn}")
            clips = reply(recording, context)
            speaking = False
            while (chunk := await asyncio.to_thread(next, clips, None)) is not None:
                if isinstance(chunk, Command):
                    await socket.send(f"{chunk.name} {turn} {chunk.value}".rstrip())
                    continue
                if not chunk:
                    continue
                if not speaking:
                    await socket.send(f"speaking {turn}")
                    speaking = True
                deadline = asyncio.get_running_loop().time()
                for offset in range(0, len(chunk), FRAME_BYTES):
                    frame = chunk[offset : offset + FRAME_BYTES]
                    await socket.send(HEADER.pack(turn) + frame)
                    deadline += len(frame) / (2 * RATE)
                    await asyncio.sleep(max(0, deadline - asyncio.get_running_loop().time()))
            await socket.send(f"idle {turn}" if speaking or context.silent else f"error {turn}")
    except ConnectionClosed:
        return
    except Exception:
        # Provider exceptions can contain private text. Only report the failed turn.
        try:
            await socket.send(f"error {turn}")
        except ConnectionClosed:
            pass
    finally:
        # A provider call already running in a worker may outlive its asyncio task.
        context.cancelled.set()


async def session(socket: ServerConnection, reply: Reply, memory_dir: Path | None) -> None:
    companion = Companion(memory_dir)
    await socket.send("ready 1")
    turn = 0
    recording: bytearray | None = None
    deadline = None
    playback: asyncio.Task[None] | None = None
    try:
        while True:
            async with asyncio.timeout_at(deadline):
                message = await socket.recv()
            if isinstance(message, bytes):
                if (
                    recording is None
                    or not HEADER.size < len(message) <= HEADER.size + FRAME_BYTES
                    or len(message) % 2
                    or HEADER.unpack_from(message)[0] != turn
                    or len(recording) + len(message) - HEADER.size > MAX_BYTES
                ):
                    raise ValueError
                recording.extend(message[HEADER.size :])
                continue
            command = re.fullmatch(
                r"(start|stop|cancel) ([1-9][0-9]{0,9})"
                r"(?: ([0-9]{1,5})(?: ([0-9]{1,3}) ([01]) ([0-9]{1,3}))?)?",
                message,
            )
            if not command:
                raise ValueError
            action, number, seconds, volume, muted, brightness = command.groups()
            levels = None
            if volume is not None:
                if int(volume) > 100 or not 1 <= int(brightness) <= 100:
                    raise ValueError
                levels = Levels(int(volume), muted == "1", int(brightness))
            if seconds is not None and (action != "stop" or int(seconds) > LIMIT):
                raise ValueError
            if action == "start" and turn < int(number) <= 0xFFFFFFFF:
                if playback:
                    playback.cancel()
                turn = int(number)
                recording = bytearray()
                deadline = asyncio.get_running_loop().time() + MAX_SECONDS + 2
            elif int(number) == turn and action == "cancel":
                if playback:
                    playback.cancel()
                recording = None
                deadline = None
                await socket.send(f"idle {turn}")
            elif int(number) == turn and action == "stop" and recording is not None:
                deadline = None
                if recording:
                    context = Turn(int(seconds) if seconds is not None else None, companion, levels)
                    playback = asyncio.create_task(
                        play(socket, turn, reply, bytes(recording), context)
                    )
                else:
                    await socket.send(f"idle {turn}")
                recording = None
            else:
                raise ValueError
    except (TimeoutError, ValueError):
        await socket.close(1008, "Invalid or expired turn")
    except ConnectionClosed:
        pass
    finally:
        if playback:
            playback.cancel()
            await asyncio.gather(playback, return_exceptions=True)


def server(
    host: str,
    port: int,
    token: str,
    reply: Reply,
    tls: ssl.SSLContext | None = None,
    *,
    memory_dir: Path | None = None,
):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{32,128}", token):
        raise ValueError("Set YAMPER_DEVICE_TOKEN to a random URL-safe token (32–128 characters).")
    if tls is None and host not in ("127.0.0.1", "::1"):
        raise ValueError("Supply --cert and --key for a network listener.")
    busy = False

    async def connect(socket: ServerConnection) -> None:
        nonlocal busy
        request = socket.request
        assert request is not None
        credentials = request.headers.get_all("Authorization")
        if (
            request.path != "/v2"
            or len(credentials) != 1
            or not hmac.compare_digest(credentials[0].encode(), f"Bearer {token}".encode())
        ):
            await socket.close(1008, "Unauthorized")
            return
        if busy:
            await socket.close(1013, "Device already connected")
            return
        busy = True
        try:
            await session(socket, reply, memory_dir)
        finally:
            busy = False

    return serve(
        connect,
        host,
        port,
        ssl=tls,
        compression=None,
        max_size=HEADER.size + FRAME_BYTES,
        max_queue=8,
        ping_interval=15,
        ping_timeout=10,
    )


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--cert")
    parser.add_argument("--key")
    parser.add_argument("--live", action="store_true", help="Send turns to configured AI providers")
    parser.add_argument("--memory-dir", type=Path, help="Save explicit names and facts here")
    args = parser.parse_args()
    if args.memory_dir:
        if not args.live:
            parser.error("--memory-dir requires --live")
        args.memory_dir = args.memory_dir.expanduser()
        args.memory_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    tls = None
    if args.cert or args.key:
        if not (args.cert and args.key):
            parser.error("--cert and --key go together")
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(args.cert, args.key)
    reply: Reply = partial(voice_reply, CloudAI()) if args.live else echo
    try:
        listener = server(
            args.host,
            args.port,
            os.getenv("YAMPER_DEVICE_TOKEN", ""),
            reply,
            tls,
            memory_dir=args.memory_dir,
        )
    except ValueError as exc:
        parser.error(str(exc))
    async with listener:
        print(f"Yamper {'voice' if args.live else 'echo'} bridge on {args.host}:{args.port}/v2")
        await asyncio.Future()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
