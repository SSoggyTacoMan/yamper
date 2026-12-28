"""One conversation: listen, think, speak, and listen again.

The button always wins. While Yamper thinks or speaks, the slow work happens in other
threads and this one keeps watching the button:

- hold it to talk, or tap it once and just speak (``talk_mode`` "auto");
- press it while Yamper thinks or speaks to interrupt: a tap stops, holding talks again;
- hold it for ``SHUTDOWN_HOLD_SECONDS`` at any time to power off.

After a reply Yamper listens for a few more seconds, so the next question needs no
button. The light is on whenever the microphone is, and a recording in which nobody
spoke is thrown away without being sent anywhere.
"""

from __future__ import annotations

import queue
import threading
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, TypeVar

from . import config, errors, persona
from .apps import (
    MAX_ROUNDS,
    THINK,
    THINK_TOOL,
    Apps,
    ToolCall,
    assistant_message,
    tool_message,
)
from .clock import Clock
from .dsp import DONE, SILENT, Clip, VoiceDetector, decode, encode_wav, level, trim_silence
from .errors import ServiceError, classify
from .hardware import CHUNK_SECONDS, MicrophoneError
from .history import trim_history
from .reply_text import ReplyReader, sounds_like
from .skills import Reply

if TYPE_CHECKING:
    from .eyes import Eyes
    from .hardware import ButtonInput, Microphone
    from .light import Light
    from .memory import Memory
    from .mood import Mood
    from .providers import AI
    from .settings import Settings
    from .skills import Skills
    from .stats import Stats
    from .voice import Voice

T = TypeVar("T")

PRESS, FOLLOW_UP, INTERRUPT, CALLED = "press", "follow_up", "interrupt", "called"
POLL_SECONDS = 0.02
COUNTDOWN_SECONDS = 3.0
ECHO_PAUSE_SECONDS = 0.25  # let the room go quiet before listening again
THINKING_SOUND_SECONDS = 2.5
MIC_LINE = "I can't hear you. Something is wrong with my microphone."
SPEAKER_ERROR = "speaker"


class Interrupted(Exception):
    """The button was pressed while Yamper was busy."""


class Hushed(Exception):
    """Someone pressed Stop on the website."""


class ShutdownHeld(Exception):
    """The button was held long enough to power off."""


@dataclass
class Heard:
    wav: bytes | None = None
    result: str = "ok"  # ok, nothing, too_short, cancelled, again


@dataclass
class Turn:
    outcome: str = "ok"
    action: str = ""
    listen: bool = False  # may continue without the button
    must_listen: bool = False  # Yamper asked something


class Conversation:
    def __init__(
        self,
        *,
        button: ButtonInput,
        light: Light,
        microphone: Microphone,
        voice: Voice,
        eyes: Eyes,
        ai: AI,
        skills: Skills,
        memory: Memory,
        mood: Mood,
        settings: Settings,
        stats: Stats,
        clock: Clock | None = None,
        on_tick: Callable[[], None] = lambda: None,
        apps: Apps | None = None,
    ):
        self.apps = apps or Apps()
        self.button = button
        self.light = light
        self.microphone = microphone
        self.voice = voice
        self.eyes = eyes
        self.ai = ai
        self.skills = skills
        self.memory = memory
        self.mood = mood
        self.settings = settings
        self.stats = stats
        self.clock = clock or Clock()
        self.on_tick = on_tick
        self.history: list[dict[str, str]] = []
        # What was said, for the page of the household. Only in memory, never on the card.
        self.lines: deque[list[Any]] = deque(maxlen=40)
        self._line = 0
        self.wanted: Callable[[], bool] = lambda: False  # does something else wait for Yamper?
        self.place: Callable[[], str] = lambda: ""  # where Yamper is: docked or on the go
        self.linger = 0.0  # how long the last screen should stay visible
        self.last_reply = ""  # last answer, for the simulator's transcript
        self._last_used = self.clock.monotonic()
        self._down_since: float | None = None
        self._cancel = threading.Event()
        self._hushed = threading.Event()
        self._timings: dict[str, float] = {}

    # --- The whole conversation ---

    def run(self, trigger: str = PRESS) -> str:
        """Handle one button press, or a call by name, and everything that follows from it.

        Returns an action for the robot ("shutdown", "sleep", ...) or an empty string.
        """
        follow_ups = 0
        self.linger = 0.0
        self._hushed.clear()
        self._down_since = self.clock.monotonic() if trigger == PRESS else None
        try:
            while True:
                try:
                    turn = self._turn(trigger)
                except Interrupted:
                    trigger, follow_ups = INTERRUPT, 0
                    self._down_since = self.clock.monotonic()
                    continue
                if turn.outcome == "again":
                    trigger, follow_ups = PRESS, 0
                    self._down_since = self.clock.monotonic()
                    continue
                if turn.action:
                    return turn.action
                wanted = turn.listen and self.settings.follow_up_seconds > 0
                if not turn.must_listen and (not wanted or follow_ups >= config.MAX_FOLLOW_UPS):
                    return ""
                if self.wanted():
                    return ""
                follow_ups += 1
                trigger = FOLLOW_UP
        except ShutdownHeld:
            return "shutdown"
        except Hushed:
            return ""
        finally:
            self._cancel.set()
            self.light.set("off")
            self._down_since = None
            self._last_used = self.clock.monotonic()

    def hush(self) -> None:
        """Stop this conversation. May be called from another thread."""
        self._hushed.set()

    def note(self, who: str, text: str) -> list[Any]:
        """Add a line to the conversation on the page. It can still grow afterwards."""
        self._line += 1
        line = [self._line, who, text, round(self.clock.time())]
        self.lines.append(line)
        return line

    def forget(self) -> None:
        self.history.clear()
        self.lines.clear()
        self.skills.last_reply = ""
        self.last_reply = ""

    def answer(self, text: str) -> str:
        """The same for the website: the button and Stop can end it."""
        self._hushed.clear()
        try:
            return self.run_text(text)
        except ShutdownHeld:
            return "shutdown"
        except (Interrupted, Hushed):
            return ""
        finally:
            self._cancel.set()
            self.light.set("off")
            self._last_used = self.clock.monotonic()

    def run_text(self, text: str) -> str:
        """Answer one typed sentence, as the simulator does. Returns an action or ""."""
        text = " ".join(text.split())
        if not text:
            return ""
        self.linger = 0.0
        self._timings = {}
        self._cancel = threading.Event()
        self.last_reply = ""
        started = self.clock.monotonic()
        outcome = "local"
        action = ""
        try:
            self._log_transcript("user said:", text)
            self.note("you", text)
            self.stats.note_conversation()
            self.mood.on_talk(text)
            reply = self.skills.handle(text)
            self.memory.note_interaction("" if reply else text)
            if reply is not None:
                turn = self._perform(reply)
                action = turn.action
            else:
                outcome = "ok"
                self._chat(text)
        except ServiceError as error:
            outcome = f"{error.service.split('/')[0]}_{error.kind}"
            self._explain(error)
        finally:
            self.voice.release()
            self._timings["total_ms"] = (self.clock.monotonic() - started) * 1000
            self._log_timing(outcome)
        return action

    def _turn(self, trigger: str) -> Turn:
        started = self.clock.monotonic()
        self._timings = {}
        self._cancel = threading.Event()
        turn = Turn("error")
        try:
            turn = self._listen_and_answer(trigger)
            return turn
        except ServiceError as error:
            turn.outcome = f"{error.service.split('/')[0]}_{error.kind}"
            self._explain(error)
            return turn
        except (Interrupted, Hushed):
            turn.outcome = "interrupted"
            raise
        except ShutdownHeld:
            turn.outcome = "shutdown"
            raise
        finally:
            self._timings["total_ms"] = (self.clock.monotonic() - started) * 1000
            self._log_timing(turn.outcome)

    def _listen_and_answer(self, trigger: str) -> Turn:
        try:
            with self._timed("record_ms"):
                heard = self._listen(trigger)
        except MicrophoneError as exc:
            print("microphone problem:", exc)
            self.stats.note_error("microphone", "unavailable")
            self.eyes.set_state("error")
            self._say(MIC_LINE)
            return Turn("mic_failed")
        finally:
            self.light.set("off")

        if heard.result != "ok" or heard.wav is None:
            if heard.result == "nothing" and trigger == PRESS:
                self.eyes.set_emotion("confused")
                self.eyes.set_state("speaking")
                self._say(errors.SPOKEN[errors.NO_SPEECH])
            return Turn(heard.result)

        wav = heard.wav
        finished = self.clock.monotonic()
        self._timings["_finished"] = finished
        self.eyes.set_state("thinking")
        self.light.set("thinking")
        self._in_background(lambda: self.voice.effect("listen_end"))
        with self._timed("stt_ms"):
            try:
                text = self._watched(lambda: self.ai.transcribe(wav))
            except ServiceError as error:
                if error.kind == errors.NO_SPEECH and trigger in (FOLLOW_UP, CALLED):
                    return Turn("nothing")
                raise
        if not text:
            raise ServiceError(errors.NO_SPEECH, "stt")
        if trigger == FOLLOW_UP and sounds_like(text, self.skills.last_reply):
            return Turn("echo")
        self._log_transcript("user said:", text)
        self.note("you", text)
        self.stats.note_conversation()
        self.mood.on_talk(text)

        reply = self.skills.handle(text)
        self.memory.note_interaction("" if reply else text)
        if reply is not None:
            try:
                return self._perform(reply)
            except Interrupted:
                # Yamper already promised it, so a press may only cut the sentence short.
                if reply.action != "forget_everything":
                    raise
                return Turn("local", reply.action)
        self._chat(text)
        return Turn("ok", listen=True)

    # --- Listening ---

    def _listen(self, trigger: str) -> Heard:
        settings = self.settings
        hands_free = trigger in (FOLLOW_UP, CALLED)
        wait = config.SPEECH_WAIT_SECONDS
        if trigger == FOLLOW_UP:
            wait = settings.follow_up_seconds
            self.clock.sleep(ECHO_PAUSE_SECONDS)
            wait = wait or config.SPEECH_WAIT_SECONDS
        detector = VoiceDetector(
            threshold=config.SILENCE_THRESHOLD,
            silence_seconds=config.SILENCE_DURATION,
            wait_seconds=wait,
            chunk_seconds=CHUNK_SECONDS,
        )
        started = self.clock.monotonic()
        state: dict[str, Any] = {
            "held": not hands_free,
            "result": "ok",
            "loudest": 0.0,
            "ignore": 0,
        }

        self.eyes.set_state("listening")
        if hands_free:
            self.voice.effect("listen")  # before the light and the microphone
            self.light.set("recording")
        else:
            # People start talking the moment they press, so do not wait for the sound.
            # The first chunks do not count as speech, because they contain it.
            self.light.set("recording")
            state["ignore"] = 3
            self._in_background(lambda: self.voice.effect("listen"))
        self._in_background(self.ai.prewarm)

        def keep_going(chunk: Any | None) -> bool:
            self.on_tick()
            if self._hushed.is_set():
                return False
            if hands_free and not detector.heard_speech and self.wanted():
                state["result"] = "cancelled"  # someone types; nobody was saying anything
                return False
            if state["held"]:
                duration = self.clock.monotonic() - started
                if self.button.is_pressed():
                    self._check_hold()
                    if chunk is not None:
                        state["loudest"] = max(state["loudest"], level(chunk))
                    return True
                state["held"] = False
                self._down_since = None
                tapped = duration < config.TAP_SECONDS
                if tapped and trigger == INTERRUPT:
                    state["result"] = "cancelled"
                    return False
                if settings.talk_mode == "hold" or (settings.talk_mode == "auto" and not tapped):
                    if tapped:
                        state["result"] = "too_short"
                    elif state["loudest"] < config.SILENCE_THRESHOLD / 4:
                        state["result"] = "nothing"
                    return False
                self.eyes.set_state("listening")  # remove a power-off countdown
            if self.button.wait_for_press(0):
                self._down_since = self.clock.monotonic()
                if not detector.heard_speech:
                    state["result"] = "again"
                return False
            if chunk is None:
                return True
            if state["ignore"]:
                state["ignore"] -= 1
                return True
            result = detector.feed(chunk)
            if result == SILENT:
                state["result"] = "nothing"
            return result not in (DONE, SILENT)

        try:
            wav = self.microphone.record(keep_going, config.MAX_RECORD_SECONDS)
        except MicrophoneError:
            # A broken microphone must not take the long-press shutdown with it.
            while state["held"] and self.button.is_pressed():
                self._check_hold()
                self.on_tick()
                self.clock.sleep(0.05)
            raise
        if self._hushed.is_set():
            raise Hushed
        if wav is None and state["result"] == "ok":
            state["result"] = "too_short"
        if wav is not None and state["result"] == "ok":
            clip = decode(wav)
            samples = trim_silence(clip.samples, clip.rate, config.SILENCE_THRESHOLD * 0.6)
            wav = encode_wav(samples, clip.rate)
        return Heard(wav, state["result"])

    def _check_hold(self) -> None:
        """Power off when the button is held long enough, with a visible countdown."""
        if self._down_since is None:
            return
        left = config.SHUTDOWN_HOLD_SECONDS - (self.clock.monotonic() - self._down_since)
        if left <= 0:
            self._cancel.set()
            raise ShutdownHeld
        if left <= COUNTDOWN_SECONDS:
            self.eyes.set_state("power_off", seconds=left)

    # --- Watching the button during slow work ---

    def _in_background(self, work: Callable[[], Any]) -> None:
        threading.Thread(target=work, daemon=True).start()

    def _wait_watched(self, done: threading.Event, idle: Callable[[], None] | None = None) -> None:
        cancel = self._cancel
        while not done.wait(POLL_SECONDS):
            self.on_tick()
            if self._hushed.is_set():
                cancel.set()
                raise Hushed
            if self.button.wait_for_press(0):
                cancel.set()
                raise Interrupted
            if self._down_since is not None:
                if self.button.is_pressed():
                    self._check_hold()
                else:
                    self._down_since = None
            if idle:
                idle()

    def _watched(self, work: Callable[[], T]) -> T:
        """Run something slow. When interrupted, its result is simply ignored."""
        done = threading.Event()
        box: dict[str, Any] = {}

        def run() -> None:
            try:
                box["value"] = work()
            except BaseException as exc:
                box["error"] = exc
            finally:
                done.set()

        self._in_background(run)
        self._wait_watched(done)
        if "error" in box:
            raise classify(box["error"], "service")
        return box["value"]

    # --- Answering ---

    def _say(self, text: str, common: bool = True) -> None:
        """Say a line of Yamper's own; the button can interrupt it."""
        cancel = self._cancel
        ok = self._watched(lambda: self.voice.say(text, common=common, cancel=cancel))
        if not ok:
            self.stats.note_error("speaker", "unavailable")

    def _explain(self, error: ServiceError) -> None:
        self.stats.note_error(error.service, error.kind)
        self.light.set("off")
        self._cancel = threading.Event()  # the failed answer may have cancelled itself
        if error.kind == errors.NO_SPEECH:
            self.eyes.set_emotion("confused")
            self.eyes.set_state("speaking")
        else:
            self.eyes.set_state(error.eyes)
            self.voice.effect("error")
        self.last_reply = error.spoken
        self.note("yamper", error.spoken)
        try:
            self._say(error.spoken)
        except ServiceError:
            pass
        if error.kind != errors.NO_SPEECH:
            self.clock.sleep(0.8)

    def _perform(self, reply: Reply) -> Turn:
        self.light.set("off")
        if reply.show:
            self.eyes.set_state(reply.show, **reply.data)
        elif reply.speech:
            self.eyes.set_emotion(reply.emotion)
            self.eyes.set_state("speaking")
        if reply.speech:
            self._log_transcript("yamper says:", reply.speech)
            if not reply.listen:
                self.skills.last_reply = reply.speech
            self.last_reply = reply.speech
            self.note("yamper", reply.speech)
            self._say(reply.speech, common=reply.common)
        elif reply.show:
            self.clock.sleep(1.0)
        else:
            self.voice.effect("listen_end")
        self.linger = reply.linger
        return Turn("local", reply.action, listen=not reply.ends, must_listen=reply.listen)

    def _messages(self, text: str) -> list[dict[str, Any]]:
        idle = self.clock.monotonic() - self._last_used
        if self.history and idle > config.CONVERSATION_TIMEOUT:
            self.history.clear()
        settings = self.settings
        prompt = persona.build_prompt(
            settings.robot_name,
            owner=settings.owner_name,
            now=self.skills.now(),
            mood_hint=self.mood.prompt_hint if settings.moods else "",
            memory_notes=self.memory.prompt_notes(),
            playful=settings.playful,
            apps=self.apps.prompt(),
            length=settings.talk_length,
            wishes=settings.wishes,
            place=self.place(),
        )
        self.history = trim_history(self.history)
        return [
            {"role": "system", "content": prompt},
            *self.history,
            {"role": "user", "content": text},
        ]

    def _chat(self, text: str) -> None:
        """Speak the first sentence while the rest is still being written."""
        cancel = self._cancel
        messages = self._messages(text)
        reader = ReplyReader()
        sentences: queue.Queue[tuple[str, str | None] | None] = queue.Queue()
        clips: queue.Queue[tuple[Clip, str, str | None] | None] = queue.Queue(maxsize=2)
        finished = threading.Event()
        problems: list[Exception] = []
        started = self.clock.monotonic()
        first_sound = threading.Event()
        line: list[Any] = []

        def put(sentence: tuple[str, str | None]) -> None:
            if line:
                line[0][2] += f" {sentence[0]}"
            else:
                line.append(self.note("yamper", sentence[0]))
            sentences.put(sentence)

        def use(call: ToolCall) -> str:
            if not first_sound.is_set() and not cancel.is_set():
                self.eyes.set_state(self.apps.look(call))
            try:
                return self.apps.use(call)
            finally:
                if not first_sound.is_set() and not cancel.is_set():
                    self.eyes.set_state("thinking")

        def write() -> None:
            begin = self.clock.monotonic()
            try:
                able = self.settings.thinking != "quick" and self.ai.can_think()
                deep = able and self.settings.thinking == "deep"
                number = 0
                while True:
                    calls: list[ToolCall] = []
                    tools = self.apps.schemas()
                    if able and not deep:
                        tools.append(THINK_TOOL.schema(THINK))
                    for piece in self.ai.stream(messages, tools or None, deep=deep):
                        if cancel.is_set() or reader.full:
                            break
                        if isinstance(piece, ToolCall):
                            calls.append(piece)
                            continue
                        for sentence in reader.feed(piece):
                            put(sentence)
                    if able and not deep and any(call.name == THINK for call in calls):
                        # The smarter one starts fresh, and does not see that it was asked for.
                        deep = True
                        calls = [call for call in calls if call.name != THINK]
                        self.stats.count("deep")
                        if not first_sound.is_set() and not cancel.is_set():
                            self.eyes.set_emotion("determined")
                        if not calls and not cancel.is_set() and not reader.full:
                            continue
                    if not calls or number == MAX_ROUNDS or cancel.is_set() or reader.full:
                        break
                    number += 1
                    messages.append(assistant_message(calls))
                    messages.extend(tool_message(call, use(call)) for call in calls)
                for sentence in reader.finish():
                    put(sentence)
            except Exception as exc:
                problems.append(exc)
            finally:
                self._add_time("llm_ms", begin)
                sentences.put(None)

        def synthesize() -> None:
            try:
                while (item := sentences.get()) is not None and not cancel.is_set():
                    if self.settings.muted or self.voice.silent:
                        continue
                    begin = self.clock.monotonic()
                    clip = self.voice.synthesize(item[0], feeling=item[1] or "")
                    self._add_time("tts_ms", begin)
                    self._timings["segments"] = self._timings.get("segments", 0) + 1
                    while not cancel.is_set():
                        try:
                            clips.put((clip, *item), timeout=0.1)
                            break
                        except queue.Full:
                            continue
            except Exception as exc:
                problems.append(exc)
            finally:
                # The queue can be full when speaking was interrupted; nobody reads it then.
                while True:
                    try:
                        clips.put(None, timeout=0.1)
                        break
                    except queue.Full:
                        if cancel.is_set():
                            break

        def speak() -> None:
            try:
                while (item := clips.get()) is not None and not cancel.is_set():
                    clip, words, emotion = item
                    if emotion:
                        self.eyes.set_emotion(emotion)
                    if not first_sound.is_set():
                        first_sound.set()
                        self._note_first_sound()
                        self.light.set("off")
                        self.eyes.set_state("speaking")
                    begin = self.clock.monotonic()
                    ok = self.voice.play(clip, cancel, words)
                    self._add_time("play_ms", begin)
                    if not ok:
                        self.stats.note_error(SPEAKER_ERROR, "unavailable")
                        cancel.set()
                        problems.append(RuntimeError("playback failed"))
                        break
            finally:
                finished.set()

        next_sound = started + THINKING_SOUND_SECONDS

        def reassure() -> None:
            """A quiet tick now and then shows that Yamper is still busy."""
            nonlocal next_sound
            if not first_sound.is_set() and self.clock.monotonic() >= next_sound:
                next_sound = self.clock.monotonic() + THINKING_SOUND_SECONDS
                self._in_background(lambda: self.voice.effect("thinking", cancel))

        self.eyes.set_emotion("happy")
        for work in (write, synthesize, speak):
            self._in_background(work)
        try:
            self._wait_watched(finished, reassure)
        finally:
            self._remember_exchange(text, reader.text)
        if problems and not reader.spoken:
            raise classify(problems[0], "llm")
        if not reader.spoken:
            raise ServiceError(errors.EMPTY, "llm")
        if problems and not first_sound.is_set():
            raise classify(problems[0], "tts")
        if problems:
            # Part of the answer was heard; stopping is better than a second voice.
            print(f"reply was cut short: {classify(problems[0], 'reply')}")
        if self.settings.muted:
            self.eyes.set_state("muted")
            self.clock.sleep(1.0)

    def _remember_exchange(self, text: str, reply: str) -> None:
        if not reply:
            return
        self._log_transcript("yamper says:", reply)
        self.skills.last_reply = reply
        self.last_reply = reply
        self.history += [
            {"role": "user", "content": text},
            {"role": "assistant", "content": reply},
        ]
        self.history = trim_history(self.history)

    # --- Logging ---

    def _timed(self, name: str) -> _Timed:
        return _Timed(self, name)

    def _add_time(self, name: str, begin: float) -> None:
        elapsed = (self.clock.monotonic() - begin) * 1000
        self._timings[name] = self._timings.get(name, 0.0) + elapsed

    def _note_first_sound(self) -> None:
        finished = self._timings.get("_finished")
        if finished is not None and "first_sound_ms" not in self._timings:
            self._timings["first_sound_ms"] = (self.clock.monotonic() - finished) * 1000

    def _log_timing(self, outcome: str) -> None:
        """One line per turn for the journal; it never contains words from the conversation."""
        names = ("record_ms", "stt_ms", "llm_ms", "tts_ms", "play_ms", "first_sound_ms", "total_ms")
        fields = [f"{name}={self._timings.get(name, 0.0):.0f}" for name in names]
        segments = int(self._timings.get("segments", 0))
        print(f"YAMPER_TIMING outcome={outcome} {' '.join(fields)} segments={segments}", flush=True)
        self.stats.note_timing(outcome, self._timings)

    def _log_transcript(self, prefix: str, text: str) -> None:
        """Transcripts are private by default; opt in with DEBUG_LOG_TRANSCRIPTS=1."""
        if config.DEBUG_LOG_TRANSCRIPTS:
            print(prefix, text)


class _Timed:
    def __init__(self, conversation: Conversation, name: str):
        self._conversation = conversation
        self._name = name

    def __enter__(self) -> None:
        self._begin = self._conversation.clock.monotonic()

    def __exit__(self, *_exc: object) -> None:
        self._conversation._add_time(self._name, self._begin)
