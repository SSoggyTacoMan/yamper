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
from threading import Event, Lock, RLock
from time import monotonic

import numpy as np
from websockets.asyncio.server import ServerConnection, serve
from websockets.exceptions import ConnectionClosed
from yamper import dsp, errors, persona
from yamper.providers import AI, CloudAI
from yamper.reply_text import ReplyReader, sounds_like
from yamper.skills import normalise

from .companion import Command, Companion, Levels
from .countdown import LIMIT
from .dashboard import READS, Dashboard, Prompt, Site
from .research import Research
from .schedule import Slot, decode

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
    mode: str = ""
    slots: tuple[Slot, ...] | None = None
    dashboard: Dashboard | None = None
    prompt: Prompt | None = None
    heard: str = ""
    answer: str = ""
    revision: int | None = None
    follow: bool = False
    delivered: Callable[[], None] | None = None

    timings: bool = False
    stt: float = 0
    tts: float = 0
    segments: int = 0
    first_frame: float | None = None
    captions: dict[int, tuple[bytes, str]] = field(default_factory=dict)

    def log_timing(self, outcome: str, recording: bytes) -> None:
        # Count audio samples, not time spent waiting for a follow-up.
        elapsed = monotonic() - self.stopped
        first = "-" if self.first_frame is None else str(round(self.first_frame * 1000))
        print(
            f"YAMPER_V2_TIMING outcome={outcome} input_ms={round(len(recording) * 500 / RATE)} "
            f"stt_ms={round(self.stt * 1000)} tts_ms={round(self.tts * 1000)} "
            f"segments={self.segments} first_frame_ms={first} reply_ms={round(elapsed * 1000)}",
            flush=True,
        )

    def seconds_left(self) -> int | None:
        if self.remaining is None:
            return None
        return max(0, self.remaining - int(monotonic() - self.stopped))

    def stale(self) -> bool:
        return self.cancelled.is_set() or (
            self.revision is not None and self.revision != self.companion.chat_revision
        )

    def caption(self, audio: bytes, sentence: str) -> None:
        if self.dashboard and not self.stale():
            # Keep the clip alive so its id cannot be reused while prefetched.
            self.captions[id(audio)] = (audio, sentence[:200])

    def publish_caption(self, chunk: bytes) -> None:
        caption = self.captions.pop(id(chunk), None)
        if self.stale() or not self.dashboard or not caption or caption[0] is not chunk:
            return
        self.dashboard.saying = caption[1]
        self.dashboard.saying_owner = self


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


def transcribe(ai: AI, recording: bytes, context: Turn) -> str:
    wav = dsp.encode_wav(np.frombuffer(recording, dtype="<i2"), RATE)
    started = monotonic()
    try:
        text = ai.transcribe(wav).strip()
    except errors.ServiceError as exc:
        if context.mode != "follow" or exc.kind != errors.NO_SPEECH:
            raise
        text = ""
    finally:
        context.stt = monotonic() - started
    return text


def voice_reply(
    ai: AI, recording: bytes, context: Turn, *, web: bool = False, think: bool = False
) -> Iterator[bytes | Command]:
    pup = context.companion
    prompt = context.prompt
    text = prompt.text if prompt else transcribe(ai, recording, context)
    if context.mode == "follow" and (not text or sounds_like(text, pup.last_reply)):
        context.silent = True
        return
    if not text or context.cancelled.is_set():
        return
    with pup.lock:
        # A dashboard reset can finish while transcription is still in flight.
        if context.stale():
            return
        if prompt and prompt.repeat:
            reply, change = None, None
        else:
            reply, change = pup.local(
                text,
                context.seconds_left(),
                context.levels,
                context.slots,
                monotonic() - context.stopped,
            )
            if not normalise(text).startswith("forget ") and not (
                reply and reply.action == "forget_everything"
            ):
                context.heard = text
            if context.revision is not None:
                # Only this turn changed chat while holding the lock. Later edits
                # still invalidate delivery; its own forget must not cancel itself.
                context.revision = pup.chat_revision
        arm = pup.defer_question() if reply and reply.listen else None

    audible = not context.levels or (not pup.settings.muted and pup.settings.volume > 0)
    if prompt and prompt.repeat and context.levels:
        audible = not context.levels.muted and context.levels.volume > 0
    if prompt and (not prompt.aloud or not audible):
        context.silent = True

    def speak(sentence: str, feeling: str | None) -> Iterator[bytes | Command]:
        if context.stale() or context.silent:
            return
        began = monotonic()
        try:
            audio = pcm(
                ai.speak(sentence, pup.settings.tts_voice, pup.settings.speech_rate, feeling or "")
            )
        finally:
            context.tts += monotonic() - began
        if context.stale():
            return
        context.segments += 1
        if not audio:
            raise ValueError("Empty speech clip")
        context.caption(audio, sentence)
        if context.levels and feeling in persona.EMOTIONS:
            yield Command("face", str(persona.EMOTIONS.index(feeling)))
        yield audio

    if prompt and prompt.repeat:
        yield from speak(text, None)
        return
    if reply:
        if change:
            yield change
        if reply.speech:
            context.answer = reply.speech
            yield from speak(reply.speech, reply.emotion)
        else:
            context.answer = "Done."
            context.silent = True
        if reply.action == "sleep":
            yield Command("sleep")
        if (audible or prompt) and reply.speech and not context.stale():
            context.follow = bool(
                context.mode and not reply.ends and not reply.action and not reply.listen
            )

            # A confirmation question is still the last delivered reply: arm it
            # and record it, so "repeat that" repeats the question itself.
            def deliver() -> None:
                with pup.lock:
                    if context.stale():
                        return
                    if arm:
                        arm()
                    pup.finish(text, reply.speech, chat=False)

            context.delivered = deliver
        return
    reader = ReplyReader()
    research = Research(ai, web, think, context.dashboard)
    for piece in research.stream(pup, text, context.cancelled):
        if context.stale():
            return
        if isinstance(piece, Command):
            if context.levels:
                yield piece
        else:
            for sentence, feeling in reader.feed(piece):
                yield from speak(sentence, feeling)
        if reader.full:
            break
    for sentence, feeling in reader.finish():
        yield from speak(sentence, feeling)
    if reader.text and not context.stale():
        context.answer = reader.text

        def finish() -> None:
            with pup.lock:
                if context.stale():
                    return
                pup.finish(text, reader.text, chat=True)
                for report in research.reports:
                    pup.reports.add(*report)

        context.delivered = finish
        context.follow = bool(audible and context.mode)


async def play(
    socket: ServerConnection, turn: int, reply: Reply, recording: bytes, context: Turn
) -> None:
    pending = None
    outcome = "interrupted"
    try:
        async with asyncio.timeout(150):
            await socket.send(f"thinking {turn}")
            clips = reply(recording, context)
            speaking = False
            # Keep at most one clip ahead. Never advance the generator concurrently.
            pending = asyncio.create_task(asyncio.to_thread(next, clips, None))
            while (chunk := await pending) is not None:
                pending = asyncio.create_task(asyncio.to_thread(next, clips, None))
                if isinstance(chunk, Command):
                    await socket.send(f"{chunk.name} {turn} {chunk.value}".rstrip())
                    if chunk.name == "work" and context.dashboard:
                        context.dashboard.work(chunk.value)
                    continue
                if not chunk:
                    continue
                if not speaking:
                    await socket.send(f"speaking {turn}")
                    speaking = True
                context.publish_caption(chunk)
                deadline = asyncio.get_running_loop().time()
                for offset in range(0, len(chunk), FRAME_BYTES):
                    frame = chunk[offset : offset + FRAME_BYTES]
                    await socket.send(HEADER.pack(turn) + frame)
                    if context.first_frame is None:
                        context.first_frame = monotonic() - context.stopped
                    deadline += len(frame) / (2 * RATE)
                    await asyncio.sleep(max(0, deadline - asyncio.get_running_loop().time()))
            if context.prompt and not context.prompt.repeat and not context.answer:
                raise ValueError("Empty answer")
            fresh = False
            with context.companion.lock:
                fresh = not context.stale()
                if fresh:
                    if (speaking or context.prompt) and context.delivered:
                        context.delivered()
                    if context.dashboard and context.answer:
                        if context.heard:
                            context.dashboard.line(
                                "you", context.heard, context.prompt.token if context.prompt else ""
                            )
                        context.dashboard.line("yamper", context.answer)
            if speaking and context.follow and fresh:
                await socket.send(f"follow {turn}")
            await socket.send(
                f"idle {turn}" if not fresh or speaking or context.silent else f"error {turn}"
            )
            if fresh:
                outcome = "ok" if speaking else "silent" if context.silent else "empty"
    except ConnectionClosed:
        return
    except Exception:
        outcome = "error"
        if context.prompt and context.dashboard:
            context.dashboard.line("yamper", "I couldn't finish that reply. Please try again.")
        # Provider exceptions can contain private text. Only report the failed turn.
        try:
            await socket.send(f"error {turn}")
        except ConnectionClosed:
            pass
    finally:
        # A provider call already running in a worker may outlive its asyncio task.
        context.cancelled.set()
        context.captions.clear()
        if context.dashboard:
            context.dashboard.done(context)
        if pending:
            pending.cancel()
            await asyncio.gather(pending, return_exceptions=True)
        if context.timings:
            context.log_timing(outcome, recording)


async def session(
    socket: ServerConnection,
    reply: Reply,
    memory_dir: Path | None,
    timings: bool,
    site: Site | None,
    profile_lock: Lock | None = None,
    session_lock: RLock | None = None,
) -> None:
    companion = Companion(memory_dir, profile_lock=profile_lock, lock=session_lock)
    dashboard = Dashboard(site, socket, companion) if site else None
    if dashboard:
        dashboard.state["ai"] = getattr(reply, "func", None) is voice_reply
    await socket.send("ready 1")
    if dashboard:
        await socket.send("dashboard")
    relay = asyncio.create_task(dashboard.run()) if dashboard else None
    turn = 0
    capture_mode = ""
    recording: bytearray | None = None
    deadline = None
    playback: asyncio.Task[None] | None = None
    active: Turn | None = None

    def cancel_playback() -> None:
        # Provider workers can outlive their asyncio task; invalidate their turn too.
        if active:
            active.cancelled.set()
        if playback:
            playback.cancel()

    async def interrupt() -> None:
        # Don't wait for a blocked provider, or let its eventual reply restore history.
        if playback and not playback.done() and not playback.cancelling():
            cancel_playback()
            await socket.send(f"idle {turn}")

    if dashboard:
        dashboard.interrupt = interrupt
    try:
        while True:
            async with asyncio.timeout_at(deadline):
                message = await socket.recv()
            if dashboard and dashboard.identity.get("wiped"):
                continue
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
            if message.startswith("panel "):
                if dashboard:
                    dashboard.panel(message)
                continue
            if reading := re.fullmatch(r"battery (0|[1-9][0-9]{3})", message):
                mv = int(reading[1])
                if mv and not 2500 <= mv <= 4400:
                    raise ValueError
                companion.battery_mv = mv
                continue
            if message.startswith("agenda ") and dashboard:
                dashboard.agenda(message)
                continue
            opened = re.fullmatch(r"menu ([0-6]) ([0-2]) ([ -~]{1,7}) ([ -~]{1,11})", message)
            if message == "menu" or opened:
                if dashboard:
                    dashboard.menu(
                        None
                        if opened is None
                        else (int(opened[1]), int(opened[2]), opened[3], opened[4])
                    )
                continue
            if network := re.fullmatch(r"wifi ([ -~]{1,32})", message):
                if dashboard:
                    dashboard.wifi(network[1])
                continue
            if ringing := re.fullmatch(r"ring ([ -~]{1,30})", message):
                if dashboard:
                    dashboard.ring(ringing[1])
                continue
            if message in ("pair", "pair-close"):
                if dashboard:
                    await dashboard.pair(message == "pair")
                elif message == "pair":
                    await socket.send("link OFF")
                continue
            if dashboard and (ack := re.fullmatch(r"(applied|refused) ([1-9][0-9]{0,9})", message)):
                await dashboard.applied(int(ack[2]), ack[1] == "applied")
                continue
            if message == "wipe-v2" and dashboard:
                dashboard.ticketed = True
                continue
            confirmation = re.fullmatch(r"wipe-confirm ([0-9a-f]{32})", message)
            if dashboard and (message == "wiped" or confirmation):
                if playback:
                    cancel_playback()
                    await asyncio.gather(playback, return_exceptions=True)
                try:
                    await dashboard.wiped(confirmation[1] if confirmation else None)
                except OSError:
                    await socket.close(1011, "Could not save removal")
                    return
                if confirmation:
                    # A socket close flushes the board's packet queue. Let it read the
                    # receipt and reboot first, but never wait forever for a lost peer.
                    try:
                        await asyncio.wait_for(socket.wait_closed(), 5)
                    except TimeoutError:
                        pass
                    return
                continue
            typed = re.fullmatch(r"typed ([1-9][0-9]{0,9}) ([1-9][0-9]{0,9}) (.+)", message)
            prompt = None
            if typed:
                if not dashboard or recording is not None or not turn < int(typed[1]) <= 0xFFFFFFFF:
                    raise ValueError
                turn = int(typed[1])
                prompt = await dashboard.take_prompt(int(typed[2]))
                if not prompt:
                    await socket.send(f"idle {turn}")
                    continue
                capture_mode = ""
                recording = bytearray()
                message = f"stop {turn} {typed[3]}"
            command = re.fullmatch(
                r"(start|stop|cancel) ([1-9][0-9]{0,9})(?: (chat|follow))?"
                r"(?: ([0-9]{1,5})(?: ([0-9]{1,3}) ([01]) ([0-9]{1,3})(?: ([-a-f0-9tr:,]+))?)?)?",
                message,
            )
            if not command:
                raise ValueError
            action, number, mode, seconds, volume, muted, brightness, schedule = command.groups()
            if mode and action != "start":
                raise ValueError
            levels = None
            if volume is not None:
                if int(volume) > 100 or not 1 <= int(brightness) <= 100:
                    raise ValueError
                levels = Levels(int(volume), muted == "1", int(brightness))
            if seconds is not None and (action != "stop" or int(seconds) > LIMIT):
                raise ValueError
            slots = decode(schedule, int(seconds)) if schedule else None
            if action == "start" and turn < int(number) <= 0xFFFFFFFF:
                if playback:
                    cancel_playback()
                capture_mode = mode or ""
                turn = int(number)
                recording = bytearray()
                deadline = asyncio.get_running_loop().time() + MAX_SECONDS + 2
            elif int(number) == turn and action == "cancel":
                if playback:
                    cancel_playback()
                recording = None
                deadline = None
                await socket.send(f"idle {turn}")
            elif int(number) == turn and action == "stop" and recording is not None:
                deadline = None
                if recording or prompt:
                    context = Turn(
                        int(seconds) if seconds is not None else None,
                        companion,
                        levels,
                        mode=capture_mode,
                        slots=slots,
                        dashboard=dashboard,
                        prompt=prompt,
                        revision=companion.chat_revision,
                        timings=timings,
                    )
                    cancel_playback()
                    active = context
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
        if relay:
            relay.cancel()
            await asyncio.gather(relay, return_exceptions=True)
        if dashboard and dashboard.identity.get("wiped"):
            dashboard.site.removal.set()
        if playback:
            cancel_playback()
            await asyncio.gather(playback, return_exceptions=True)


def server(
    host: str,
    port: int,
    token: str,
    reply: Reply,
    tls: ssl.SSLContext | None = None,
    *,
    memory_dir: Path | None = None,
    timings: bool = False,
    site: Site | None = None,
):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{32,128}", token):
        raise ValueError("Set YAMPER_DEVICE_TOKEN to a random URL-safe token (32–128 characters).")
    if tls is None and host not in ("127.0.0.1", "::1"):
        raise ValueError("Supply --cert and --key for a network listener.")
    if site:
        site.check_cleanup(site.identity(), memory_dir)
    # A reconnect must see the earlier session's finished profile writes. The
    # session lock makes the new load wait for an old worker's last edit.
    profile_lock, session_lock = Lock(), RLock()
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
            if site and site.removal.is_set():
                saved = site.identity()
                if (
                    saved.get("ticket")
                    and saved.get("wiped")
                    and (saved.get("cleaned") or "cleanup" not in saved)
                ):
                    # Receipt only, even when the household is unreachable. No new session.
                    try:
                        async with asyncio.timeout(5):
                            await socket.send("ready 1")
                            await socket.send("dashboard")
                            if await socket.recv() == "wipe-confirm " + saved["ticket"]:
                                await socket.send("wipe-saved " + saved["ticket"])
                                await socket.wait_closed()
                    except (TimeoutError, ConnectionClosed):
                        pass
                await socket.close(1013, "Removal pending")
                return
            await session(socket, reply, memory_dir, timings, site, profile_lock, session_lock)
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
    parser.add_argument("--web", action="store_true", help="Allow paid web search and research")
    parser.add_argument("--think", action="store_true", help="Allow escalation to deeper reasoning")
    parser.add_argument("--timings", action="store_true", help="Print timing counters per turn")
    parser.add_argument("--dashboard", help="Enable household pairing with this site origin")
    parser.add_argument(
        "--identity-dir", type=Path, help="Private directory for this board identity"
    )
    parser.add_argument(
        "--read-app",
        action="append",
        choices=READS,
        default=[],
        help="Allow a specific read-only household tool in live mode",
    )
    parser.add_argument(
        "--share-memory",
        action="store_true",
        help="Allow paired household members to view, export and edit memories",
    )
    parser.add_argument(
        "--household-chat",
        action="store_true",
        help="Share recent voice turns and accept typed questions and speech from the household",
    )
    parser.add_argument(
        "--share-timers",
        action="store_true",
        help="Allow household members to view and edit the board schedule (included with chat)",
    )
    args = parser.parse_args()
    if args.household_chat and not args.share_memory:
        parser.error("--household-chat requires --share-memory")
    if args.share_timers and not args.dashboard:
        parser.error("--share-timers requires --dashboard")
    if args.share_memory and not (args.live and args.dashboard):
        parser.error("--share-memory requires --live and --dashboard")
    if bool(args.dashboard) != bool(args.identity_dir):
        parser.error("--dashboard and --identity-dir go together")
    if args.read_app and not (args.live and args.dashboard):
        parser.error("--read-app requires --live and --dashboard")
    site = None
    if args.dashboard:
        try:
            site = Site(
                args.dashboard.rstrip("/"),
                args.identity_dir.expanduser(),
                tuple(args.read_app),
                args.share_memory,
                args.household_chat,
                args.share_timers,
            )
        except ValueError as exc:
            parser.error(str(exc))
    if (args.web or args.think) and not args.live:
        parser.error("--web and --think require --live")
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
    reply: Reply = (
        partial(voice_reply, CloudAI(), web=args.web, think=args.think) if args.live else echo
    )
    try:
        listener = server(
            args.host,
            args.port,
            os.getenv("YAMPER_DEVICE_TOKEN", ""),
            reply,
            tls,
            memory_dir=args.memory_dir,
            timings=args.timings,
            site=site,
        )
    except ValueError as exc:
        parser.error(str(exc))
    async with listener:
        print(f"Yamper {'voice' if args.live else 'echo'} bridge on {args.host}:{args.port}/v2")
        if site:
            await site.finish_removals(args.memory_dir)
        await asyncio.Future()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
