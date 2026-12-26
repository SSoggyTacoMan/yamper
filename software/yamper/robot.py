"""The robot itself: one loop that brings the button, battery, timers, sleep and eyes together.

``tick`` does everything that has to happen regularly and never waits long. ``run``
calls it between looking at the button. All hardware comes in through the
constructor, so tests and the simulator run exactly this code.
"""

from __future__ import annotations

import queue
import threading
import time
from collections.abc import Callable
from concurrent.futures import Future
from typing import Any

from . import config, errors, network, persona, resources, update, wake
from .battery import CRITICAL_BATTERY_LINE, LOW_BATTERY_LINE, BatteryWatcher
from .clock import Clock
from .conversation import CALLED, MIC_LINE, PRESS, Conversation
from .eyes import DIM, OFF, ON, Eyes
from .hardware import ButtonInput, Led, Microphone, Speaker
from .light import WAITING, Light
from .memory import Memory
from .mood import GRUMPY, SLEEPY, Mood
from .providers import AI
from .service import RESTART_EXIT_CODE, Watchdog
from .settings import Settings
from .skills import Reply, Skills
from .stats import Stats
from .timers import REMINDER, Timer, Timers
from .voice import Voice

LOOP_SECONDS = 0.2
RING_SECONDS = 60.0
IDLE_WARNING_SECONDS = 30.0
PREPARE_AFTER_SECONDS = 20.0
GREETING_WAIT_SECONDS = 15.0
RECENTLY_SEEN_SECONDS = 900.0
IDLE_LINE = "I'm going to turn off soon. Press my button to keep me awake."
SHUTDOWN_FAILED_LINE = "I'm not allowed to turn myself off. Please check my setup."
OFFLINE_LINES = (
    *(errors.SPOKEN[kind] for kind in (errors.OFFLINE, errors.UNAVAILABLE, errors.TIMEOUT)),
    *(errors.SPOKEN[kind] for kind in (errors.NO_KEY, errors.AUTH, errors.NO_SPEECH)),
    LOW_BATTERY_LINE,
    CRITICAL_BATTERY_LINE,
    IDLE_LINE,
    MIC_LINE,
    "Time's up!",
)

# What the eyes show between conversations: (every so many seconds, for so long).
# A picture that never changes looks dead and wears the OLED out.
REMINDERS = {
    "wifi_error": (16.0, 4.0),
    "setup_needed": (20.0, 4.0),
    "portal": (20.0, 8.0),
    "low_battery": (30.0, 3.0),
    "charging": (60.0, 3.0),
    "timer": (30.0, 3.0),
}


class Robot:
    def __init__(
        self,
        *,
        eyes: Eyes,
        button: ButtonInput,
        led: Led,
        microphone: Microphone,
        speaker: Speaker,
        ai: AI,
        net: network.Network,
        battery: BatteryWatcher | None = None,
        settings: Settings | None = None,
        clock: Clock | None = None,
        shutdown: Callable[[], bool] = lambda: False,
        reboot: Callable[[], bool] = lambda: False,
        watchdog: Watchdog | None = None,
        rng: Any = None,
        ears: wake.Ears | None = None,
    ):
        self.clock = clock or Clock()
        self.settings = settings or Settings()
        self.eyes = eyes
        self.button = button
        self.light = Light(led, self.settings.led_effects)
        self.ai = ai
        self.net = net
        self.battery_watcher = battery or BatteryWatcher()
        self.voice = Voice(ai, speaker, self.settings)
        self.voice.on_level = eyes.set_level
        self.memory = Memory(clock=self.clock)
        self.mood = Mood(clock=self.clock)
        self.timers = Timers(clock=self.clock)
        self.stats = Stats(clock=self.clock)
        self.watchdog = watchdog or Watchdog()
        self.skills = Skills(
            settings=self.settings,
            memory=self.memory,
            timers=self.timers,
            mood=self.mood,
            device=self,
            clock=self.clock,
            rng=rng,
        )
        self.conversation = Conversation(
            button=button,
            light=self.light,
            microphone=microphone,
            voice=self.voice,
            eyes=eyes,
            ai=ai,
            skills=self.skills,
            memory=self.memory,
            mood=self.mood,
            settings=self.settings,
            stats=self.stats,
            clock=self.clock,
            on_tick=self.watchdog.alive,
        )
        self.ears = ears or wake.Ears(microphone)
        self.portal: Any = None  # set by main when the settings page runs
        self.running = True
        self.asleep = False
        self.exit_code = 0
        self._shutdown = shutdown
        self._reboot = reboot
        self._jobs: queue.Queue[tuple[Callable[[], Any], Future[Any]]] = queue.Queue()
        self._active_at = self.clock.monotonic()
        self._screen_until = 0.0
        self._was_plugged: bool | None = None
        self._was_online = False
        self._mood_at = 0.0
        self._resources_at = self.clock.monotonic()
        self._greeted = False
        self._pressed = False
        self._confirmed = False
        self._hot = False
        self._started = self.clock.monotonic()
        self.settings.on_change(self._setting_changed)
        eyes.set_brightness(self.settings.brightness)

    # --- What the skills and the portal may ask (DeviceInfo) ---

    def battery(self) -> tuple[float, bool] | None:
        reading = self.battery_watcher.reading
        return (reading.percent, reading.plugged) if reading else None

    def wifi_name(self) -> str | None:
        return self.net.name

    def online(self) -> bool:
        return self.net.online

    def portal_address(self) -> str | None:
        return self.portal.address() if self.portal else None

    def portal_pin(self) -> str:
        return self.portal.pin if self.portal else ""

    @property
    def charging(self) -> bool:
        reading = self.battery_watcher.reading
        return bool(reading and reading.plugged)

    # --- Work for the main loop from other threads ---

    def submit(self, work: Callable[[], Any]) -> Future[Any]:
        """Let the main loop do something, so it never clashes with a conversation."""
        future: Future[Any] = Future()
        self._jobs.put((work, future))
        return future

    def _run_jobs(self) -> None:
        while True:
            try:
                work, future = self._jobs.get_nowait()
            except queue.Empty:
                return
            self.touch()
            if not future.set_running_or_notify_cancel():
                continue
            try:
                future.set_result(work())
            except Exception as exc:
                future.set_exception(exc)

    def _setting_changed(self, name: str, value: Any) -> None:
        if name == "brightness":
            self.eyes.set_brightness(value)
        elif name == "led_effects":
            self.light.enabled = value
        elif name in ("tts_voice", "speech_rate"):
            self.voice.drop_memory()
        elif name == "wake_word":
            self.ears.retry()
        elif name == "volume" and not self.settings.muted:
            self.voice.effect("volume")

    # --- The loop ---

    def run(self) -> int:
        self.watchdog.ready()
        while self.running:
            self.tick()
            self._open_ears()
            pressed, self._pressed = self._pressed, False
            if self.running and (pressed or self.button.wait_for_press(LOOP_SECONDS)):
                self.on_press()
            elif self.running and self.ears.called():
                self.on_call()
        self.close()
        return self.exit_code

    def stop(self) -> None:
        self.running = False

    def close(self) -> None:
        """Say goodbye with the eyes and store everything."""
        self.watchdog.stopping()
        self.ears.close()
        self.save()
        self.eyes.set_power(ON)
        self.eyes.set_state("goodbye")
        self.clock.sleep(0.7)
        self.eyes.stop()
        self.light.close()
        self.button.cleanup()

    def save(self) -> None:
        self.mood.save()
        self.stats.save()

    def tick(self) -> None:
        now = self.clock.monotonic()
        self.watchdog.alive()
        self._run_jobs()
        self._check_battery(now)
        for timer in self.timers.tick():
            self._ring(timer)
        self._check_network()
        self._greet(now)
        self._feel(now)
        self._check_idle(now)
        self._rest(now)
        self.stats.tick()
        if not self._confirmed and now - self._started >= update.HEALTHY_SECONDS:
            self._confirmed = True
            update.confirm_start()
        if now - self._resources_at >= resources.CHECK_SECONDS:
            self._resources_at = now
            resources.relieve(self.voice.drop_memory)
            self._hot = resources.is_hot()

    def touch(self) -> None:
        """Something happened, so Yamper is not idle."""
        self._active_at = self.clock.monotonic()

    def show(self, state: str, seconds: float, **data: Any) -> None:
        self.eyes.set_state(state, **data)
        self._screen_until = self.clock.monotonic() + seconds

    def _open_ears(self) -> None:
        """Listen for the wake word, but only when all of these are true.

        The owner turned it on, the charger is connected, and Yamper is not hot. A
        conversation, an alarm or Yamper's own voice closes the ears until it is over.
        """
        phrase = self.settings.wake_word
        if phrase != wake.OFF and self.charging and self.net.online and not self._hot:
            if self.ears.ready:
                self.light.set(WAITING)  # before the microphone opens, never after
                self.ears.open(phrase)
        else:
            self.ears.close()
        if self.ears.listening:
            self.light.set(WAITING)
        elif self.light.pattern == WAITING:
            self.light.set("off")

    def _patiently(self, work: Callable[[threading.Event], Any]) -> bool:
        """Do something slow in another thread while this one keeps an eye on the button.

        Speaking can mean waiting for a slow server. Without this the watchdog would think
        that Yamper hangs, and the button would seem dead. Returns True when it was pressed;
        ``work`` gets an event that is set in that case.
        """
        self.ears.close()
        cancel, done = threading.Event(), threading.Event()

        def run() -> None:
            try:
                work(cancel)
            except Exception as exc:
                print(f"background work failed: {type(exc).__name__}")
            finally:
                done.set()

        threading.Thread(target=run, daemon=True).start()
        while not done.wait(0.02):
            self.watchdog.alive()
            if self.button.wait_for_press(0):
                cancel.set()
                return True
        return False

    def _speak(self, text: str, *, common: bool = True) -> bool:
        """Say one of Yamper's own lines. A press stops it and starts a conversation."""
        result = [True]

        def work(cancel: threading.Event) -> None:
            result[0] = self.voice.say(text, common=common, cancel=cancel)

        if self._patiently(work):
            self._pressed = True
        return result[0]

    def say(self, text: str, emotion: str = "happy", *, common: bool = True) -> bool:
        self.eyes.set_emotion(emotion)
        self.eyes.set_state("speaking")
        self.skills.last_reply = text
        self.conversation.last_reply = text
        return self._speak(text, common=common)

    # --- The button ---

    def on_press(self) -> None:
        self._greeted = True
        if self.asleep:
            self.wake()
            if not self._still_held(config.TAP_SECONDS):
                return  # a tap only wakes, holding starts to talk at once
        self._talk(PRESS)

    def on_call(self) -> None:
        """Someone said the wake word. A false alarm ends by itself, without a word."""
        self.stats.count("wake_words")
        self._greeted = True
        self.wake(quiet=True)
        self._talk(CALLED)

    def _talk(self, trigger: str) -> None:
        self.ears.close()  # there is only one microphone
        self.touch()
        action = self.conversation.run(trigger)
        self.touch()
        self.voice.release()
        self._screen_until = self.clock.monotonic() + self.conversation.linger
        self.act(action)

    def _still_held(self, seconds: float) -> bool:
        until = self.clock.monotonic() + seconds
        while self.clock.monotonic() < until:
            if not self.button.is_pressed():
                return False
            self.clock.sleep(0.02)
        return True

    def act(self, action: str) -> None:
        if action == "shutdown":
            self.power_off()
        elif action == "reboot":
            self.power_off(self._reboot)
        elif action == "sleep":
            self.sleep()
        elif action == "forget_everything":
            self.forget_everything()

    def power_off(self, command: Callable[[], bool] | None = None) -> bool:
        """Say goodbye and power off. When that is refused, Yamper keeps working."""
        self.save()
        self.eyes.set_power(ON)
        self.eyes.set_state("goodbye")
        self.voice.effect("sleep")
        self.clock.sleep(0.5)
        if (command or self._shutdown)():
            self.running = False
            return True
        self.stats.note_error("shutdown", "refused")
        self.show("error", 3.0)
        self.voice.effect("error")
        self._speak(SHUTDOWN_FAILED_LINE)
        return False

    def restart(self) -> None:
        """Stop with the exit code that makes systemd start Yamper again."""
        self.exit_code = RESTART_EXIT_CODE
        self.running = False

    def forget_everything(self) -> None:
        """Remove every trace of a person: facts, name, mood, conversation and cached speech."""
        self.memory.forget_everything()
        self.mood.reset()
        self.conversation.forget()
        self.voice.clear_cache()
        self.timers.cancel(REMINDER, everything=True)
        self.settings.set("owner_name", "")

    def factory_reset(self) -> None:
        self.forget_everything()
        self.timers.cancel(everything=True)
        self.stats.reset()
        self.settings.reset()
        config.reset_services()

    # --- Battery ---

    def _check_battery(self, now: float) -> None:
        status = self.battery_watcher.check(now)
        reading = self.battery_watcher.reading
        if reading is None:
            return
        if status is not None:
            self.stats.note_battery(reading.percent, reading.plugged)
        plugged, before = reading.plugged, self._was_plugged
        self._was_plugged = plugged
        if before is not None and plugged != before:
            if plugged:
                self.mood.on_charging()
                if self.asleep:
                    self.wake(quiet=True)
                self.show("charging", 5.0, percent=reading.percent)
                self.voice.effect("charging")
            self.touch()
        if status == "low":
            self.wake(quiet=True)
            self.show("low_battery", 4.0, percent=reading.percent)
            self.voice.effect("low_battery")
            self._speak(LOW_BATTERY_LINE)
        elif status == "critical":
            announced = self.battery_watcher.critical_announced
            self.battery_watcher.critical_announced = True
            self.eyes.set_power(ON)
            self.eyes.set_state("low_battery", percent=reading.percent)
            if not announced:
                self._speak(CRITICAL_BATTERY_LINE)
            if not self.power_off():
                self.battery_watcher.critical_handled = False  # try again at the next poll

    # --- Timers ---

    def _ring(self, timer: Timer) -> None:
        """Ring until someone presses the button, for at most a minute."""
        self.wake(quiet=True)
        line = f"Reminder: {timer.label}." if timer.label else "Time's up!"
        if timer.label and timer.kind != REMINDER:
            line = f"Time's up for {timer.label}!"
        self.ears.close()
        self.light.set("alarm")
        self.eyes.set_state("alarm", label=timer.label)
        until = self.clock.monotonic() + RING_SECONDS

        def announce(cancel: threading.Event) -> None:
            self.voice.effect("timer", cancel)
            self.voice.say(line, common=not timer.label, cancel=cancel)

        def ring(cancel: threading.Event) -> None:
            self.voice.effect("timer", cancel)
            cancel.wait(0.6)

        answered = self._patiently(announce)
        while self.running and not answered and self.clock.monotonic() < until:
            answered = self._patiently(ring)
            self.clock.sleep(0.05)
        self.light.set("off")
        self.touch()
        self.show("idle", 0.0)
        if answered:
            self.voice.effect("success")
        else:
            self.stats.count("missed_timers")

    # --- Network ---

    def _check_network(self) -> None:
        online = self.net.online
        if online and not self._was_online:
            unblock = getattr(self.ai, "unblock", None)
            if unblock:
                unblock()
            # Not at once: the greeting goes first.
            prepare = threading.Timer(PREPARE_AFTER_SECONDS, self.voice.prepare, [OFFLINE_LINES])
            prepare.daemon = True
            prepare.start()
        self._was_online = online
        if self.net.state == network.SETUP:
            self.touch()

    def _greet(self, now: float) -> None:
        """Say hello once after starting, as soon as there is a voice to do it with."""
        if self._greeted or not (self.net.online or now - self._started >= GREETING_WAIT_SECONDS):
            return
        self._greeted = True
        last_seen = self.memory.export()["last_seen"]
        if 0 <= self.clock.time() - last_seen < RECENTLY_SEEN_SECONDS:
            return  # only a restart; nobody wants a speech for that
        first_time = self.skills.first_time
        owner = self.settings.owner_name
        line = persona.greeting(
            owner,
            self.skills.now(),
            name=self.settings.robot_name,
            first_time=first_time,
            sleepy=self.settings.moods and self.mood.label == SLEEPY,
        )
        self.say(line, "excited" if first_time else "happy", common=not owner)
        if first_time:
            self.skills.expect_name()
        self.touch()

    # --- Mood ---

    def _feel(self, now: float) -> None:
        if now < self._mood_at:
            return
        self._mood_at = now + 60
        moment = self.skills.now()
        reading = self.battery()
        self.mood.tick(
            hour=moment.hour + moment.minute / 60,
            battery=reading[0] if reading else None,
            charging=reading[1] if reading else None,
        )
        label = self.mood.label if self.settings.moods else "happy"
        self.eyes.set_resting(label if label in (SLEEPY, GRUMPY) else "neutral")

    # --- Idle, sleeping and waking ---

    def _check_idle(self, now: float) -> None:
        settings = self.settings
        idle = now - self._active_at
        if not self.asleep:
            if settings.idle_sleep_seconds and idle >= settings.idle_sleep_seconds:
                self.sleep()
            elif settings.idle_dim_seconds and idle >= settings.idle_dim_seconds:
                self.eyes.set_power(DIM)
            else:
                self.eyes.set_power(ON)
        limit = settings.idle_shutdown_minutes * 60
        if limit and idle >= limit and not self.charging and not self.timers.pending:
            self._idle_shutdown()

    def _idle_shutdown(self) -> None:
        self.wake(quiet=True)
        self.voice.effect("warning")
        self.eyes.set_state("power_off", seconds=IDLE_WARNING_SECONDS)
        speaking = threading.Thread(target=self.voice.say, args=(IDLE_LINE,), daemon=True)
        speaking.start()
        until = self.clock.monotonic() + IDLE_WARNING_SECONDS
        while (left := until - self.clock.monotonic()) > 0 and self.running:
            self.watchdog.alive()
            self.eyes.set_state("power_off", seconds=left)
            if self.button.wait_for_press(0):
                self.touch()
                self.show("idle", 0.0)
                self.voice.effect("wake")
                return
            self.clock.sleep(0.1)
        self.touch()
        self.power_off()

    def sleep(self) -> None:
        self.ears.close()  # opens again when the good night sound is over
        self.asleep = True
        self.save()
        self.eyes.set_power(ON)
        self.eyes.set_state("asleep")
        self.light.set("off")
        self.voice.effect("sleep")
        # Show the closing eyes and a few z's before the displays turn off.
        self._screen_until = self.clock.monotonic() + 6.0

    def wake(self, quiet: bool = False) -> None:
        self.touch()
        self.eyes.set_power(ON)
        if not self.asleep:
            return
        self.asleep = False
        self.mood.on_woken(self.skills.now().hour)
        self._mood_at = 0.0
        self.show("waking", 1.0)
        if not quiet:
            self.voice.effect("wake")

    # --- The eyes between conversations ---

    def _rest(self, now: float) -> None:
        if now < self._screen_until:
            return
        if self.asleep:
            self.eyes.set_power(OFF)
            return
        state, data = self._resting_state(now)
        self.eyes.set_state(state, **data)
        if self.light.pattern != WAITING:
            self.light.set("charging" if self.charging else "off")

    def _resting_state(self, now: float) -> tuple[str, dict[str, Any]]:
        if self.net.state == network.SETUP:
            return "wifi_setup", {
                "ssid": config.WIFI_SETUP_AP_SSID,
                "password": config.WIFI_SETUP_AP_PASSWORD,
                "address": self.portal_address() or "",
                "pin": self.portal_pin(),
            }
        if self.net.state == network.STARTING and not self._greeted:
            return "boot", {}
        timer = self.timers.next()
        left = self.timers.remaining(timer) if timer and timer.countdown else None
        if left is not None and left <= 60:
            if self.eyes.state == "timer":
                return "timer", self.eyes.face.data  # it counts down by itself
            return "timer", {"seconds": left}

        wanted: dict[str, dict[str, Any]] = {}
        reading = self.battery()
        if self.net.state == network.OFFLINE:
            wanted["wifi_error"] = {}
        elif not self.ai.has_chat_key():
            wanted["setup_needed"] = {}
            if self.portal:  # where to type the key
                wanted["portal"] = {"address": self.portal_address(), "pin": self.portal_pin()}
        if reading and reading[1]:
            wanted["charging"] = {"percent": round(reading[0])}
        elif reading and reading[0] <= self.battery_watcher.low_percent:
            wanted["low_battery"] = {"percent": round(reading[0])}
        if left is not None:
            wanted["timer"] = {"seconds": left}
        for index, (state, data) in enumerate(wanted.items()):
            period, duration = REMINDERS[state]
            # Shifted, so two reminders do not take turns without eyes in between.
            if (now + index * 7) % period < duration:
                if state == self.eyes.state:
                    return state, self.eyes.face.data
                return state, data
        return "idle", {}

    # --- Checks the portal can start ---

    def test_eyes(self) -> None:
        for emotion in ("happy", "love", "surprised", "sad", "grumpy", "excited"):
            self.eyes.set_emotion(emotion)
            self.eyes.set_state("speaking")
            self.watchdog.alive()
            self.clock.sleep(0.9)

    def test_speaker(self) -> bool:
        self.voice.effect("boot")
        ok = self.say("This is how I sound.", "happy")
        self.voice.release()
        return ok

    def test_button(self, seconds: float = 10.0) -> bool:
        """Wait for a press, with a blinking light so it is clear what to do."""
        self.ears.close()
        self.light.set("alarm")
        self.eyes.set_state("listening")
        until = time.monotonic() + seconds
        try:
            while time.monotonic() < until:
                self.watchdog.alive()
                if self.button.wait_for_press(0.05):
                    self.voice.effect("success")
                    return True
            return False
        finally:
            self.light.set("off")


__all__ = ["Reply", "Robot"]
