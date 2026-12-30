import random
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from yamper import config, persona
from yamper import skills as skills_module
from yamper.clock import VirtualClock
from yamper.memory import Memory
from yamper.mood import Mood
from yamper.settings import Settings
from yamper.state import JsonFile
from yamper.timers import ALARM, REMINDER, Timers


class FakeDevice:
    def __init__(self):
        self.battery_value = (86.0, False)
        self.wifi = "Home"
        self.is_online = True

    def usage_line(self):
        return "I used 41 cents of $5 this month."

    def battery(self):
        return self.battery_value

    def wifi_name(self):
        return self.wifi

    def online(self):
        return self.is_online


@pytest.fixture
def world(tmp_path):
    clock = VirtualClock(start=datetime(2026, 1, 1, 9, 30, tzinfo=UTC).timestamp())
    cfg = config.load_config({"LLM_PROVIDER": "mock", "AUDIO_PROVIDER": "free"})
    settings = Settings(store=JsonFile(tmp_path / "settings.json"), cfg=cfg)
    settings.set("timezone", "UTC")
    memory = Memory(store=JsonFile(tmp_path / "memory.json"), clock=clock)
    timers = Timers(store=JsonFile(tmp_path / "timers.json"), clock=clock)
    mood = Mood(store=JsonFile(tmp_path / "mood.json"), clock=clock)
    device = FakeDevice()
    skills = skills_module.Skills(
        settings=settings,
        memory=memory,
        timers=timers,
        mood=mood,
        device=device,
        clock=clock,
        rng=random.Random(7),
    )
    return SimpleNamespace(
        clock=clock,
        settings=settings,
        memory=memory,
        timers=timers,
        mood=mood,
        device=device,
        skills=skills,
    )


def say(world, text):
    return world.skills.handle(text)


def test_parsing_helpers():
    assert skills_module.parse_number("twenty-one") == 21
    assert skills_module.parse_number("half an") == 0.5
    assert skills_module.parse_number("a couple of") == 2
    assert skills_module.parse_number("blah") is None
    assert skills_module.parse_duration("5 minutes") == 300
    assert skills_module.parse_duration("an hour and a half") == 5400
    assert skills_module.parse_duration("2 minutes and 30 seconds") == 150
    assert skills_module.parse_duration("half a day") == 43200
    assert skills_module.parse_duration("half-an-hour") == 1800
    assert skills_module.parse_duration("nothing") is None
    now = datetime(2026, 1, 1, 15, 0)
    assert skills_module.parse_clock("4:30 pm", now) == datetime(2026, 1, 1, 16, 30)
    assert skills_module.parse_clock("half past eight", now) == datetime(2026, 1, 1, 20, 30)
    assert skills_module.parse_clock("quarter to nine", now) == datetime(2026, 1, 1, 20, 45)
    assert skills_module.parse_clock("noon tomorrow", now) == datetime(2026, 1, 2, 12, 0)
    assert skills_module.parse_clock("midnight", now) == datetime(2026, 1, 2, 0, 0)
    assert skills_module.parse_clock("at 7", now) == datetime(2026, 1, 1, 19, 0)
    assert skills_module.parse_clock("seven", now, morning=True) == datetime(2026, 1, 2, 7, 0)
    assert skills_module.parse_clock("not a time", now) is None
    assert skills_module.normalise("Hey Yamper, what's the time please?") == "what's the time"
    assert skills_module.normalise("PLEASE!!!") == "please"


def test_time_date_battery_wifi_and_help(world):
    reply = say(world, "what time is it?")
    assert reply.speech == "It's 9:30 AM."
    assert reply.show == "clock" and reply.data == {"text": "09:30"}
    assert say(world, "what day is it").speech == "It's Thursday, January 1."
    reply = say(world, "what's your battery level")
    assert "86 percent" in reply.speech and reply.show == "battery"
    world.device.battery_value = (15, True)
    assert "charging" in say(world, "battery status").speech
    world.device.battery_value = (15, False)
    assert "power" in say(world, "how much battery is left").speech
    world.device.battery_value = None
    assert "can't feel my battery" in say(world, "battery").speech
    assert "on the network Home" in say(world, "what's your wifi status").speech
    world.device.is_online = False
    assert "not connected" in say(world, "are you online").speech
    assert say(world, "what can you do").speech == persona.HELP
    assert "can you" not in say(world, "what can you do").speech  # help is fixed text
    assert say(world, "play chess") is None


def test_website_and_volume_and_brightness(world):
    reply = say(world, "open your settings page")
    assert reply.show == "words" and "".join(reply.data.values()) == "127.0.0.1:1"
    assert reply.ends is True and reply.linger == 20.0
    assert config.site_on_eyes("https://yamper.ssoggy.com") == ("yamper.", "ssoggy.com")
    assert say(world, "volume to 50").speech == "Volume 50 percent."
    assert world.settings.volume == 50
    assert "65" in say(world, "turn it up").speech
    assert "50" in say(world, "turn it down").speech
    assert "100" in say(world, "volume max").speech
    assert "70" in say(world, "volume seven").speech
    assert "55" in say(world, "turn the volume down").speech
    assert say(world, "volume 200") is None
    assert say(world, "mute").show == "muted" and world.settings.muted is True
    world.settings.set("volume", 5)
    assert say(world, "unmute").speech == "I can talk again!"
    assert world.settings.muted is False and world.settings.volume == 40
    assert "60" in say(world, "set brightness to 60").speech
    assert world.settings.brightness == 60
    assert "35" in say(world, "make your eyes dimmer").speech
    assert "60" in say(world, "brightness up").speech
    assert say(world, "brightness 500") is None


def test_sleep_shutdown_reboot_confirmation(world):
    reply = say(world, "go to sleep")
    assert reply.action == "sleep" and reply.ends is True
    assert "turn off" in say(world, "shut down").speech
    assert say(world, "yes").action == "shutdown"
    assert "turn off" in say(world, "power off").speech
    assert say(world, "no").speech == "Okay, I won't."
    assert "restart" in say(world, "reboot").speech
    assert say(world, "sure").action == "reboot"
    # An old question expires.
    say(world, "shutdown")
    world.clock.advance(31)
    assert say(world, "yes") is None


def test_timers_and_reminders_and_alarms(world):
    reply = say(world, "set a timer for 5 minutes")
    assert reply.speech == "Timer set: 5 minutes."
    assert reply.show == "timer" and reply.data == {"seconds": 300}
    assert len(world.timers.pending) == 1
    reply = say(world, "set a timer for 10 minutes for pasta")
    assert "for pasta" in reply.speech
    assert world.timers.pending[-1].label == "pasta"
    reply = say(world, "set a timer")
    assert reply.listen is True
    assert say(world, "for 2 minutes").speech == "Timer set: 2 minutes."
    assert say(world, "start a 30 second timer").speech == "Timer set: 30 seconds."
    assert say(world, "count down 5 seconds").speech == "Timer set: 5 seconds."
    listed = say(world, "list timers")
    assert "left on your timer" in listed.speech
    assert "more" in listed.speech
    assert say(world, "how long is left on the timer").speech
    assert say(world, "cancel that timer").speech == "Your timer is cancelled."
    assert say(world, "cancel all timers").speech.startswith("I cancelled")
    assert say(world, "cancel the timer").speech == "There is no timer to cancel."
    assert say(world, "set a timer for 0 seconds") is None
    reply = say(world, "wake me up at 7:30 am")
    assert "Alarm set" in reply.speech and "tomorrow" in reply.speech
    assert world.timers.pending[0].kind == ALARM
    reply = say(world, "remind me to call mum in 10 minutes")
    assert reply.speech == "Okay, I'll remind you in 10 minutes."
    assert world.timers.next(REMINDER).label == "call mum"
    reply = say(world, "remind me to take out the bins at 6 pm")
    assert "remind you at 6 PM" in reply.speech or "remind you" in reply.speech
    with pytest.raises(skills_module.TimerError):
        world.timers.add_countdown(0)


def test_timer_too_short_reply(world):
    assert say(world, "set a timer for 0 seconds") is None
    assert say(world, "set a timer for 999 days") is not None


def test_memory_name_and_forgetting(world):
    assert "Sam" in say(world, "my name is Sam").speech
    assert world.settings.owner_name == "Sam"
    assert "You are Sam" in say(world, "what's my name").speech
    reply = say(world, "remember that my cat is called Tom")
    assert "your cat is called Tom" in reply.speech
    assert "my cat is called Tom" in world.memory.facts
    assert "already knew" in say(world, "remember that my cat is called Tom").speech
    assert "Tom" in say(world, "what do you remember").speech
    assert say(world, "remember that") is None
    assert "forgot" in say(world, "forget that").speech
    assert world.memory.facts == []
    assert "nothing to forget" in say(world, "forget that").speech
    world.memory.remember("my dog is called Rex")
    assert "forgot" in say(world, "forget about dog").speech
    assert world.memory.facts == []
    assert say(world, "forget my name").speech == "Okay, I forgot your name."
    assert world.settings.owner_name == ""
    assert "Do you want me to forget" in say(world, "forget everything").speech
    assert say(world, "yes").action == "forget_everything"
    world.memory.remember("I like trains")
    assert "you like trains" in say(world, "what do you remember").speech
    assert say(world, "forget that").speech
    assert (
        say(world, "what do you remember").speech
        == "Nothing yet! Say: remember that, and then a fact."
    )
    # Ordinary sentences teach simple preferences when learning is on.
    assert say(world, "I really like dinosaurs") is None
    assert "I like dinosaurs" in world.memory.facts
    world.settings.set("learn_from_chat", False)
    assert say(world, "I really like rockets") is None
    assert "I like rockets" not in world.memory.facts


def test_ask_and_confirmation_persistence(world):
    world.skills.ask(
        "Yes?", lambda sentence: skills_module.Reply("yes!") if sentence == "yes" else None
    )
    assert say(world, "yes").speech == "yes!"
    assert say(world, "yes") is None
    world.skills.ask("?", lambda sentence: skills_module.Reply("late"))
    world.clock.advance(31)
    assert say(world, "anything") is None


def test_fun_repeat_stop_and_feelings(world, monkeypatch):
    joke = say(world, "tell me a joke")
    assert joke.speech in persona.JOKES and joke.emotion == "silly"
    assert say(world, "tell me another joke").speech != joke.speech
    assert say(world, "tell me a story") is None  # the language model makes up a new one
    monkeypatch.setattr(world.device, "online", lambda: False)
    assert say(world, "tell me a story").speech in persona.STORIES
    assert say(world, "heads or tails").speech in ("Heads!", "Tails!")
    assert "rolled" in say(world, "roll a dice").speech
    assert "makes" in say(world, "roll 2 six sided dice").speech
    assert say(world, "roll 100 dice") is None
    world.skills.last_reply = "Hello there."
    assert say(world, "say that again").speech == "Hello there."
    assert say(world, "stop").ends is True
    assert say(world, "never mind").ends is True
    assert say(world, "bye").speech == "Bye bye!"
    assert say(world, "how are you").speech
    assert "Yamper" in say(world, "who are you").speech
    world.settings.set("robot_name", "Pip")
    assert "Pip" in say(world, "who are you").speech


def test_as_heard_keeps_original_case(world, tmp_path):
    world.skills._heard = "Remind me to Call Mum"
    assert world.skills.as_heard("call mum") == "Call Mum"
    assert world.skills.as_heard("missing words") == "missing words"


@pytest.mark.parametrize(
    ("said", "name"),
    [
        ("Sam", "Sam"),
        ("I'm Sam", "Sam"),
        ("Hi, I'm Anna-Lena.", "Anna-Lena"),
        ("My name is Mary Jane", "Mary Jane"),
        ("Stop", ""),
        ("Tell stories", ""),
        ("I'm hungry", ""),
        ("What time is it", ""),
        ("I don't know", ""),
    ],
)
def test_only_a_name_is_taken_as_a_name(world, said, name):
    world.skills.expect_name()
    say(world, said)
    assert world.settings.owner_name == name


def test_greeting_first_asks_for_the_name_again(world):
    world.skills.expect_name()
    reply = say(world, "Hello!")
    assert reply.listen and "your name" in reply.speech
    assert "Sam" in say(world, "Sam").speech


@pytest.mark.parametrize(
    "words",
    [
        "What are my limits?",
        "what's my usage",
        "how much have I used this month",
        "Hey Yamper, how much did you spend today?",
        "how much did you cost me this month",
        "What is my ChatGPT limit?",
        "what's the OpenRouter usage",
        "how much ChatGPT usage do I have left",
        "am I close to my limit",
        "show me your monthly spending",
    ],
)
def test_limits_are_told_without_the_model(world, words):
    assert "41 cents" in say(world, words).speech


@pytest.mark.parametrize(
    "words",
    ["what is the speed limit", "what are the limits of knowledge", "how much do you cost"],
)
def test_other_limits_are_for_the_model(world, words):
    reply = say(world, words)
    assert reply is None or "41 cents" not in reply.speech
