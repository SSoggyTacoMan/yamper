"""The robot itself: one loop for the button, dial, battery, timers, sleep and eyes.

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

from . import config, errors, menu, network, persona, resources, update, wake
from .apps import Apps
from .battery import CRITICAL_BATTERY_LINE, LOW_BATTERY_LINE, BatteryWatcher
from .clock import Clock
from .conversation import CALLED, MIC_LINE, PRESS, Conversation
from .dial import VOLUME_STEP, Dial
from .eyes import DIM, OFF, ON, Eyes
from .hardware import ButtonInput, DialInput, FakeDial, Led, Microphone, Speaker
from .light import WAITING, Light
from .memory import Memory
from .mood import GRUMPY, SLEEPY, Mood
from .providers import AI
from .service import RESTART_EXIT_CODE, Watchdog
from .settings import Settings
from .skills import Reply, Skills
from .stats import Stats
from .timers import REMINDER, Timer, Timers
from .toolbox import Reports, own_tools
from .voice import Voice

LOOP_SECONDS = 0.2
RING_SECONDS = 60.0
IDLE_WARNING_SECONDS = 30.0
PREPARE_AFTER_SECONDS = 20.0
GREETING_WAIT_SECONDS = 15.0
RECENTLY_SEEN_SECONDS = 900.0
# How Yamper feels about a change; turning something off leaves it neutral.
REACTIONS = {
    "robot_name": "proud",
    "playful": "excited",
    "moods": "love",
    "learn_from_chat": "curious",
    "brain": "happy",
    "case_color": "proud",
    "dial_color": "proud",
}
LEVEL_SECONDS = 1.3  # how long the eyes show a new volume
UPDATE_HOURS = (3, 5)  # at night, when nobody needs Yamper
UPDATE_IDLE_SECONDS = 1800.0
UPDATE_LOOK_SECONDS = 6 * 3600.0  # how often it asks GitHub whether there is something newer
DOCKED_HOURS = (7, 23)  # a docked Yamper sleeps at night
CLOCK_AFTER_SECONDS = 20.0
SPIN_CLICKS, SPIN_SECONDS = 14, 1.2  # turning the dial like this makes anyone dizzy
IDLE_LINE = "I'm going to turn off soon. Press my button to keep me awake."
SHUTDOWN_FAILED_LINE = "I'm not allowed to turn myself off. Please check my setup."
WIFI_TELL_SECONDS = 120.0  # after starting; a router that fails at night gets no speech
FIRST_LINE = "Hi! I'm awake! First I need your WiFi."
ONLINE_LINE = "It works, I'm online! Now look at my website."
ONLINE_AGAIN_LINE = "It works, I'm online again!"
NO_INTERNET_LINE = "I'm on the WiFi, but it has no internet."
PRESS_LINE = "Found you! Press my dial."
# Why joining a network failed: what the eyes show, and what Yamper says.
WIFI_FAILED = {
    "password": ("wrong password", "That password is not right. Pick Yamper Setup once more."),
    "missing": ("WiFi not found", "I can't find that WiFi. Pick Yamper Setup once more."),
    "failed": ("that did not work", "That did not work. Pick Yamper Setup once more."),
}
OFFLINE_LINES = (
    *(errors.SPOKEN[kind] for kind in (errors.OFFLINE, errors.UNAVAILABLE, errors.TIMEOUT)),
    *(errors.SPOKEN[kind] for kind in (errors.NO_KEY, errors.AUTH, errors.NO_SPEECH)),
    LOW_BATTERY_LINE,
    CRITICAL_BATTERY_LINE,
    IDLE_LINE,
    MIC_LINE,
    "Time's up!",
    *(FIRST_LINE, ONLINE_LINE, ONLINE_AGAIN_LINE, NO_INTERNET_LINE, PRESS_LINE),
    *(line for _, line in WIFI_FAILED.values()),
    *menu.LINES,
)

# What the eyes show between conversations: (every so many seconds, for so long).
# A picture that never changes looks dead and wears the OLED out.
REMINDERS = {
    "wifi_error": (16.0, 4.0),
    "setup_needed": (20.0, 4.0),
    "low_battery": (30.0, 3.0),
    "charging": (60.0, 3.0),
    "timer": (30.0, 3.0),
}


def _times(number: int) -> str:
    return {0: "not once", 1: "once", 2: "twice"}.get(number, f"{number} times")


def _dollars(amount: float) -> str:
    cents = round(amount * 100)
    if cents < 100:
        if not cents:
            return "less than a cent" if amount > 0 else "nothing"
        return f"{cents} cent{'s' if cents != 1 else ''}"
    return f"${cents // 100}" if cents % 100 == 0 else f"${cents / 100:.2f}"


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
        dial: DialInput | None = None,
        updater: update.UpdateManager | None = None,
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
        self.apps = Apps()
        self.dial = Dial(dial or FakeDial(), self.clock)
        self.updater = updater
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
        self.reports = Reports(clock=self.clock)
        self.apps.own = own_tools(self)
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
            on_tick=self._pulse,
            apps=self.apps,
        )
        self.conversation.place = self._place
        # Also when it has to stop: otherwise it would first listen for another question.
        self.conversation.wanted = lambda: not (self.running and self._jobs.empty())
        self.ears = ears or wake.Ears(microphone)
        self.portal: Any = None  # the WiFi page, set by main; only open during WiFi setup
        self.link: Any = None  # the connection with the website, set by main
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
        self.wifi_told = False  # how to join the hotspot, once until it is online
        self._wifi_tries = 0
        self._came_from_setup = False
        self._pressed = False
        self._confirmed = False
        self._quiet = False
        self._hush = threading.Event()
        self.finding = False
        self._undone = bool(update.undone_update())
        self._hot = False
        self._busy = False  # in a conversation, an alarm or a menu: the eyes are taken
        self._own_words = False  # saying one of its own lines, outside a conversation
        self._menu_wanted = False
        self._updated_on = ""
        self._looked_at = float("-inf")  # for a new version
        self._spin: list[tuple[float, int]] = []
        self._pets: list[float] = []
        self._started = self.clock.monotonic()
        self.settings.on_change(self._setting_changed)
        eyes.set_brightness(self.settings.brightness)
        ai.brain = lambda: self.settings.brain
        ai.limit = lambda: self.settings.monthly_limit
        ai.gpt_model = lambda: self.settings.gpt_model
        ai.thinking = lambda: self.settings.thinking

    # --- What the skills and the website may ask (DeviceInfo) ---

    def battery(self) -> tuple[float, bool] | None:
        reading = self.battery_watcher.reading
        return (reading.percent, reading.plugged) if reading else None

    def wifi_name(self) -> str | None:
        return self.net.name

    def online(self) -> bool:
        return self.net.online

    def has_home(self) -> bool:
        return bool(self.link and self.link.paired)

    def ask_for_pairing(self) -> None:
        if self.link:
            self.link.ask_for_code()

    def usage_line(self) -> str:
        """What was used and what is allowed, in words to say."""
        ai, parts = self.ai, []
        if ai.gpt.connected:
            day, week = ai.gpt.used()
            if ai.plan_full:
                parts.append("I reached a limit of your ChatGPT plan.")
            parts.append(
                f"ChatGPT answered me {_times(day)} in the last day, and {_times(week)} this week. "
                "It doesn't tell me how much of your plan is left. You can see that at ChatGPT, "
                "under settings, usage."
            )
        if ai.account.connected:
            limit = self.settings.monthly_limit
            if ai.account.known:
                used, today = ai.account.used(), ai.account.today()
                left = max(limit - used, 0.0)
                parts.append(
                    f"On OpenRouter I used {_dollars(used)} of {_dollars(limit)} this month, "
                    f"and {_dollars(today)} today. "
                    + (f"So {_dollars(left)} is left." if left >= 0.005 else "So that's all of it.")
                )
            else:
                parts.append(
                    f"My OpenRouter limit is {_dollars(limit)} a month. I don't know yet how much "
                    "I used."
                )
        return " ".join(parts) or "I have no brain connected, so there is nothing to use up."

    def status_line(self) -> str:
        reading = self.battery()
        parts = [f"My battery is at {reading[0]:.0f} percent."] if reading else []
        parts.append("I'm online." if self.online() else "I have no internet.")
        if not self.ai.has_chat_key():
            parts.append("I have no brain yet.")
        return " ".join(parts)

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
        if name in ("brain", "gpt_model"):
            self.ai.unblock()
        if name in REACTIONS:
            self.react(REACTIONS[name] if value else "neutral", 1.6)
        if name in ("volume", "muted"):
            self._show_volume()
            if not self.settings.muted:
                self.voice.chirp("volume")

    def _show_volume(self) -> None:
        if self._busy:
            return
        if self.settings.muted:
            self.show("muted", LEVEL_SECONDS)
        else:
            self.show("level", LEVEL_SECONDS, percent=self.settings.volume)

    # --- The dial ---

    def _read_dial(self) -> None:
        """Turning is volume and pressing is mute, also in the middle of a conversation."""
        moved = self.dial.read()
        if not moved:
            return
        self.wake(quiet=True)
        if moved.held and (self._own_words or not self._busy):
            self._menu_wanted = True
            self._hush.set()  # its own sentence can wait, a conversation or an alarm cannot
        if moved.tapped:
            if self.link and self.link.asking:
                self.link.confirm()
            else:
                self.settings.set("muted", not self.settings.muted)
        if moved.clicks:
            now = self.clock.monotonic()
            self._spin = [s for s in self._spin if now - s[0] < SPIN_SECONDS]
            self._spin.append((now, abs(moved.clicks)))
            volume = min(max(self.settings.volume + moved.clicks * VOLUME_STEP, 0), 100)
            self.settings.update({"volume": volume, "muted": False})
            picking = self.link and self.link.face  # swirls would be a wrong answer now
            enough = sum(clicks for _, clicks in self._spin) >= SPIN_CLICKS
            if enough and not self._busy and not picking:
                self._spin.clear()
                self.react("dizzy", 2.4)

    def open_menu(self) -> None:
        self._menu_wanted = False
        self._busy = True
        self.ears.close()
        self.touch()
        try:
            action = menu.Menu(self).run()
        finally:
            self._busy = False
        self.touch()
        self.voice.release()
        self._screen_until = self.clock.monotonic()
        self.act(action)

    def _pulse(self) -> None:
        """Everything that must go on while the main loop waits for something slow."""
        self.watchdog.alive()
        self._read_dial()

    def _pause(self, seconds: float) -> None:
        """Leave a face on the eyes for a moment, without going deaf for the dial."""
        until = self.clock.monotonic() + seconds
        while self.clock.monotonic() < until and not self._menu_wanted:
            self._pulse()
            self.clock.sleep(0.02)

    # --- The loop ---

    def run(self) -> int:
        self.watchdog.ready()
        while self.running:
            self.tick()
            self._open_ears()
            pressed, self._pressed = self._pressed, False
            if self.running and (pressed or self._wait_for_press()):
                self.on_press()
            elif self.running and self._menu_wanted:
                self.open_menu()
            elif self.running and self.ears.called():
                self.on_call()
        self.close()
        return self.exit_code

    def _wait_for_press(self) -> bool:
        """Wait a moment for the button, but answer the dial and the website at once."""
        until = time.monotonic() + LOOP_SECONDS
        while time.monotonic() < until and self._jobs.empty() and not self._menu_wanted:
            if self.button.wait_for_press(0.02):
                return True
            self._read_dial()
        return False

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
        self.dial.cleanup()

    def save(self) -> None:
        self.mood.save()
        self.stats.save()

    def tick(self) -> None:
        now = self.clock.monotonic()
        self._pulse()
        self._run_jobs()
        self._check_battery(now)
        for timer in self.timers.tick():
            self._ring(timer)
        self._check_network()
        self._greet(now)
        self._feel(now)
        self._check_idle(now)
        self._check_update(now)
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
        self._hush = cancel = threading.Event()
        done = threading.Event()

        def run() -> None:
            try:
                work(cancel)
            except Exception as exc:
                print(f"background work failed: {type(exc).__name__}")
            finally:
                done.set()

        threading.Thread(target=run, daemon=True).start()
        while not done.wait(0.02):
            self._pulse()
            if self.button.wait_for_press(0):
                cancel.set()
                return True
        return False

    def speak(self, text: str, *, common: bool = True, quick: bool = False) -> bool:
        """Say one of Yamper's own lines. A press stops it and starts a conversation."""
        result = [True]

        def work(cancel: threading.Event) -> None:
            result[0] = self.voice.say(text, common=common, quick=quick, cancel=cancel)

        busy, self._busy = self._busy, True
        self._own_words = not busy
        try:
            if self._patiently(work):
                self._pressed = True
        finally:
            self._busy, self._own_words = busy, False
        return result[0]

    def say(self, text: str, emotion: str = "happy", *, common: bool = True) -> bool:
        self.eyes.set_emotion(emotion)
        self.eyes.set_state("speaking")
        self.skills.last_reply = text
        self.conversation.last_reply = text
        return self.speak(text, common=common)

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
        self._busy = True
        try:
            action = self.conversation.run(trigger)
        finally:
            self._busy = False
        self.touch()
        self.check_usage()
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

    def _place(self) -> str:
        """Where Yamper is, for the model: it changes what is useful."""
        reading = self.battery()
        if reading is None:
            return ""
        if reading[1]:
            return "You are docked and charging, probably at home or on a desk."
        return f"You are on the go, on your own battery, which is at {reading[0]:.0f} percent."

    def typed(self, text: str, aloud: bool) -> None:
        """Answer what someone typed on the website, aloud or only on the page."""
        self.ears.close()
        self._greeted = True
        self.wake(quiet=True)
        self._busy, self.voice.silent = True, not aloud
        action = ""
        try:
            self.eyes.set_state("thinking")
            action = self.conversation.answer(text)
        finally:
            self._busy = self.voice.silent = False
        self.touch()
        self.check_usage()
        self._screen_until = self.clock.monotonic() + self.conversation.linger
        self.act(action)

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
        self.speak(SHUTDOWN_FAILED_LINE)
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
        self.reports.clear()
        self.settings.update({"owner_name": "", "wishes": ""})

    def factory_reset(self) -> None:
        self.forget_everything()
        self.timers.cancel(everything=True)
        self.stats.reset()
        self.settings.reset()
        self.ai.account.forget()
        self.ai.gpt.forget()

    def give_away(self) -> None:
        """Become a new Yamper: nothing of this home stays.

        The WiFi goes last, in ``link.py``: the website still has to hear that it is done.
        """
        self.wake(quiet=True)  # the next owner has to see what to do
        self.eyes.set_emotion("sad")
        self.eyes.set_state("speaking")
        self.factory_reset()
        self.apps.connect(())

    # --- Money and updates ---

    def check_usage(self) -> None:
        """Ask in the background what this month has cost, and stay logged in to ChatGPT."""

        def look() -> None:
            self.ai.account.refresh()
            self.ai.gpt.refresh()

        threading.Thread(target=look, name="usage", daemon=True).start()

    @property
    def updating(self) -> bool:
        return bool(self.updater and self.updater.updating)

    def _check_update(self, now: float) -> None:
        """Look for a new version now and then, and install it once a night.

        That is while it charges and nobody has talked for a while. The website can do it sooner.
        """
        moment = self.skills.now()
        today = f"{moment:%Y-%m-%d}"
        if (
            self.updater is None
            or self._updated_on == today
            or not UPDATE_HOURS[0] <= moment.hour < UPDATE_HOURS[1]
            or not self.charging
            or not self.net.online
            or now - self._active_at < UPDATE_IDLE_SECONDS
        ):
            if self.updater and self.net.online and now - self._looked_at >= UPDATE_LOOK_SECONDS:
                self._looked_at = now
                self.updater.look_soon()
            return
        self._updated_on = today
        self.updater.install_and_restart(lambda: self.submit(self.restart))

    def update_state(self) -> str:
        if self.updater is None:
            return "ok"
        state = self.updater.state
        return "undone" if state == "ok" and self._undone else state

    # --- What people do with it on the website ---

    def announce(self, text: str) -> None:
        """Say something for someone else. Not kept, because it is not Yamper's own line."""
        self.wake(quiet=True)
        self.say(text, common=False)
        self.voice.release()

    def welcome(self) -> None:
        """Yamper has a home."""
        self.show("speaking", 2.5)
        self.eyes.set_emotion("excited")
        self.voice.effect("success")

    def cheer(self) -> None:
        """Something was chosen during the setup."""
        self.wake(quiet=True)
        self.react("excited", 1.6)
        self.voice.chirp("success")

    def pet(self) -> None:
        if self.asleep:
            self.wake()
            return
        now = self.clock.monotonic()
        self._pets = [*(p for p in self._pets if now - p < 20), now]
        self.react("surprised", 0.5)
        self.voice.chirp("bark" if self.settings.playful else "listen")
        self._pause(0.5)
        # More of it is too much of a good thing.
        self.react(("love", "shy", "laughing", "dizzy")[min(len(self._pets), 4) - 1], 1.8)

    def react(self, emotion: str, seconds: float) -> None:
        """Show a feeling for a moment, unless the eyes have something better to do."""
        if self._busy or self.asleep:
            return
        self.eyes.set_emotion(emotion)
        self.show("speaking", seconds)

    def find(self) -> None:
        """Make noise until someone presses the button."""
        self.finding = True
        try:
            self._make_noise("alarm", "timer", lambda: self.eyes.set_state("speaking"))
        finally:
            self.finding = False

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
                self.react("happy", 0.9)
                self.voice.effect("charging")
                self._pause(0.9)
                self.show("charging", 4.0, percent=reading.percent)
            elif not self.asleep:
                self.react("cool", 3.0)  # out into the world
                self.voice.chirp("success")
            self.touch()
        if status == "low":
            self.wake(quiet=True)
            self.show("low_battery", 4.0, percent=reading.percent)
            self.voice.effect("low_battery")
            self.speak(LOW_BATTERY_LINE)
        elif status == "critical":
            announced = self.battery_watcher.critical_announced
            self.battery_watcher.critical_announced = True
            self.eyes.set_power(ON)
            self.eyes.set_state("low_battery", percent=reading.percent)
            if not announced:
                self.speak(CRITICAL_BATTERY_LINE)
            if not self.power_off():
                self.battery_watcher.critical_handled = False  # try again at the next poll

    # --- Timers ---

    def _ring(self, timer: Timer) -> None:
        """Ring until someone presses the button, for at most a minute."""
        line = f"Reminder: {timer.label}." if timer.label else "Time's up!"
        if timer.label and timer.kind != REMINDER:
            line = f"Time's up for {timer.label}!"

        def show() -> None:
            self.eyes.set_state("alarm", label=timer.label)

        def announce(cancel: threading.Event) -> None:
            self.voice.effect("timer", cancel)
            self.voice.say(line, common=not timer.label, cancel=cancel)

        if not self._make_noise("alarm", "timer", show, announce):
            self.stats.count("missed_timers")

    def _make_noise(
        self,
        light: str,
        sound: str,
        show: Callable[[], None],
        first: Callable[[threading.Event], None] | None = None,
    ) -> bool:
        """Go on until the button, the website or a minute ends it. True when answered."""
        self.wake(quiet=True)
        self.ears.close()
        self.light.set(light)
        self.eyes.set_emotion("excited")
        show()
        self._busy, self._quiet = True, False
        until = self.clock.monotonic() + RING_SECONDS

        def ring(cancel: threading.Event) -> None:
            self.voice.effect(sound, cancel)
            cancel.wait(0.6)

        answered = self._patiently(first) if first else False
        while self.running and not answered and self.clock.monotonic() < until:
            answered = self._patiently(ring) or self._quiet
            self.clock.sleep(0.05)
        self._busy = False
        self.light.set("off")
        self.touch()
        self.show("idle", 0.0)
        if answered:
            self.voice.effect("success")
        return answered

    def hush(self) -> None:
        """Stop the noise or the sentence of this moment. May be called from any thread."""
        self._quiet = True
        self._hush.set()
        self.conversation.hush()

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
            self.check_usage()
            # Loading what talks to the AI takes seconds the first time; not after a question.
            threading.Thread(target=self.ai.prewarm, name="prewarm", daemon=True).start()
        self._was_online = online
        if self.net.state == network.SETUP:
            self.touch()
            if self.portal:
                self.portal.start()
        elif self.portal:
            self.portal.stop()
        self._tell_about_setup()
        if self.link and self.link.code:
            self.touch()  # stay awake while someone may be reading the code

    def _tell_about_setup(self) -> None:
        """Say what to do when the hotspot opens, and how joining a network ended."""
        net = self.net
        if net.state == network.SETUP:
            self._came_from_setup = True
            if net.tries != self._wifi_tries and net.failed:
                self._wifi_tries = net.tries
                self.wifi_told = True
                shown, line = WIFI_FAILED[net.failed]
                self._tell(line, "wifi_error", text=shown)
            elif not self.wifi_told and self._greeted:
                self.wifi_told = True
                if self.clock.monotonic() - self._started < WIFI_TELL_SECONDS:
                    self._tell(menu.WIFI_LINE, *self._hotspot())
        elif net.state == network.CONNECTING:
            self.touch()
        elif self._came_from_setup and net.state in (network.ONLINE, network.OFFLINE):
            self._came_from_setup = self.wifi_told = False
            if net.online:
                self.wake(quiet=True)
                self.say(ONLINE_AGAIN_LINE if self.has_home() else ONLINE_LINE, "excited")
            elif net.name:
                self._tell(NO_INTERNET_LINE, "wifi_error")

    def _tell(self, line: str, state: str, data: dict[str, Any] | None = None, **more: Any) -> None:
        """Say a line while the eyes show something else than a talking face."""
        self.wake(quiet=True)
        self.eyes.set_state(state, **(data or {}), **more)
        self.speak(line, quick=not self.net.online)

    @staticmethod
    def _hotspot() -> tuple[str, dict[str, Any]]:
        return "wifi_setup", {
            "ssid": config.WIFI_SETUP_AP_SSID,
            "password": config.WIFI_SETUP_AP_PASSWORD,
        }

    def ask_for_press(self) -> None:
        """Someone on the website found this Yamper, and wants to know that it is this one."""
        if self.link and self.link.show_question():
            self._tell(PRESS_LINE, "press_dial")

    def _greet(self, now: float) -> None:
        """Say hello once after starting, as soon as there is a voice to do it with."""
        if self._greeted or not (self.net.online or now - self._started >= GREETING_WAIT_SECONDS):
            return
        self._greeted = True
        last_seen = self.memory.export()["last_seen"]
        if 0 <= self.clock.time() - last_seen < RECENTLY_SEEN_SECONDS:
            return  # only a restart; nobody wants a speech for that
        first_time = self.skills.first_time
        if first_time and not self.net.online:
            self.say(FIRST_LINE, "excited")
            return  # the name comes later, on the website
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
            if (
                settings.idle_sleep_seconds
                and idle >= settings.idle_sleep_seconds
                and not self.on_duty
            ):
                self.sleep()
            elif settings.idle_dim_seconds and idle >= settings.idle_dim_seconds:
                self.eyes.set_power(DIM)
            else:
                self.eyes.set_power(ON)
        limit = settings.idle_shutdown_minutes * 60
        if limit and idle >= limit and not self.charging and not self.timers.pending:
            self._idle_shutdown()

    @property
    def on_duty(self) -> bool:
        """Docked at daytime: Yamper stays awake, with its eyes open or as a clock."""
        return (
            self.charging
            and self.settings.when_docked != "sleep"
            and DOCKED_HOURS[0] <= self.skills.now().hour < DOCKED_HOURS[1]
        )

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
        if self.updating:
            return "updating", {}
        if self.net.state == network.SETUP:
            if self.net.failed and now % 8 < 4:
                return "wifi_error", {"text": WIFI_FAILED[self.net.failed][0]}
            return self._hotspot()
        if self.net.state == network.CONNECTING:
            return "wifi_try", {}
        if self.link and self.link.asking:
            return "press_dial", {}
        if self.link and (seen := self.link.face):
            self.eyes.set_emotion(seen)
            return "speaking", {}
        if self.link and (code := self.link.code):
            return "words", {"left": code[:2], "right": code[2:]}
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
        # Now and then the eyes look around, also so that no digit burns in.
        if (
            self.on_duty
            and self.settings.when_docked == "clock"
            and now - self._active_at >= CLOCK_AFTER_SECONDS
            and now % 60 < 50
        ):
            return "clock", {"text": f"{self.skills.now():%H:%M}"}
        return "idle", {}


__all__ = ["Reply", "Robot"]
