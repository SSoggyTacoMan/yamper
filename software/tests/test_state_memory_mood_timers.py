import json
from datetime import datetime

import pytest
from yamper import state
from yamper.clock import VirtualClock
from yamper.memory import (
    MAX_FACTS,
    MAX_TOPICS,
    Memory,
    from_speaker,
    learnable_fact,
    normalise,
    spoken_list,
    tidy,
    topic_of,
)
from yamper.mood import EXCITED, GRUMPY, HAPPY, SLEEPY, Mood
from yamper.state import JsonFile, clear_directory, state_dir, write_atomic
from yamper.timers import (
    ALARM,
    REMINDER,
    TIMER,
    Timer,
    TimerError,
    Timers,
    spoken_duration,
    spoken_time,
)


def test_state_dir_uses_environment(tmp_path, monkeypatch):
    target = tmp_path / "custom"
    monkeypatch.setenv("YAMPER_STATE_DIR", str(target))
    assert state_dir() == target
    assert target.is_dir()


def test_write_atomic_and_clear_directory(tmp_path):
    path = tmp_path / "a" / "file.bin"
    write_atomic(path, b"hello")
    assert path.read_bytes() == b"hello"
    assert oct(path.stat().st_mode & 0o777) == "0o600"
    (tmp_path / "a" / "folder").mkdir()
    (tmp_path / "a" / "folder" / "x").write_text("x")
    clear_directory(tmp_path / "a")
    assert list((tmp_path / "a").iterdir()) == []
    clear_directory(tmp_path / "missing")


def test_json_file_roundtrip_and_corrupt_file_is_set_aside(tmp_path, capsys):
    path = tmp_path / "data.json"
    store = JsonFile(path)
    assert store.load() == {}
    assert store.save({"a": 1}) is True
    assert store.load() == {"a": 1}
    path.write_text("{broken")
    assert store.load() == {}
    assert "unreadable" in capsys.readouterr().out
    assert path.with_suffix(".corrupt").is_file()
    path.write_text(json.dumps([1, 2]))
    assert store.load() == {}
    store.delete()
    assert not path.exists()
    assert not path.with_suffix(".corrupt").exists()


def test_json_file_save_failure_does_not_raise(tmp_path, capsys, monkeypatch):
    store = JsonFile(tmp_path / "x.json")

    def broken(*args, **kwargs):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(state, "write_atomic", broken)
    assert store.save({"a": 1}) is False
    assert "could not save" in capsys.readouterr().out


def test_memory_remembers_dedupes_and_limits(tmp_path):
    clock = VirtualClock()
    memory = Memory(store=JsonFile(tmp_path / "memory.json"), clock=clock)
    assert memory.remember("My cat is called Tom") is True
    assert memory.remember("my cat is called tom") is False
    assert memory.remember("My cat is called Tom") is False
    assert memory.facts == ["My cat is called Tom"]
    assert memory.remember("my favorite color is blue") is True
    assert memory.remember("my favourite colour is green") is True
    assert memory.facts == ["My cat is called Tom", "my favourite colour is green"]
    assert memory.remember("   ") is False
    for number in range(MAX_FACTS + 5):
        memory.remember(f"unique fact number {number}")
    assert len(memory.facts) == MAX_FACTS
    assert memory.facts[-1] == f"unique fact number {MAX_FACTS + 4}"
    notes = memory.prompt_notes()
    assert len(notes) <= 1100
    assert "unique fact number" in notes


def test_memory_notes_topics_and_forget(tmp_path):
    clock = VirtualClock()
    memory = Memory(store=JsonFile(tmp_path / "memory.json"), clock=clock)
    memory.remember("I like dinosaurs")
    memory.remember("I live near the park")
    memory.remember("my dog is called Rex")
    for index in range(MAX_TOPICS + 4):
        memory.note_interaction(f"tell me about topic{index} please")
    assert len(memory.topics) == MAX_TOPICS
    assert memory.interactions == MAX_TOPICS + 4
    assert memory.export()["last_seen"] == clock.time()
    assert memory.forget_matching("dinosaurs") == ["I like dinosaurs"]
    assert memory.forget_matching("nothing here") == []
    assert memory.forget_matching("") == []
    assert memory.forget_last() == "my dog is called Rex"
    memory.forget_everything()
    assert memory.facts == []
    assert memory.interactions == 0
    exported = memory.export()
    exported["facts"].append({"text": "mutated", "added": 0})
    assert "mutated" not in memory.facts


def test_memory_accepts_old_files_and_bad_values(tmp_path):
    path = tmp_path / "memory.json"
    path.write_text(
        json.dumps(
            {
                "facts": ["old style fact", {"text": "new style", "added": 5}, {"text": ""}, 7],
                "topics": ["cats", "", 3],
                "interactions": "bad",
                "first_met": -10,
            }
        )
    )
    memory = Memory(store=JsonFile(path), clock=VirtualClock())
    assert memory.facts == ["old style fact", "new style"]
    assert memory.topics == ["cats"]
    assert memory.interactions == 0
    assert memory.export()["first_met"] > 0


def test_memory_helpers():
    assert tidy("  hello\nworld!! ") == "hello world"
    assert normalise("Favorite Color!") == "favourite colour"
    assert from_speaker("my cat is called Tom and I like him") == (
        "your cat is called Tom and you like him"
    )
    assert learnable_fact("I really like trains") == "I like trains"
    assert learnable_fact("My favorite color is blue.") == "my favourite color is blue"
    assert learnable_fact("Do I like trains?") is None
    assert learnable_fact("I like that") is None
    assert topic_of("Tell me about the big red bus") == "big red bus"
    assert topic_of("the and") is None
    assert spoken_list([]) == ""
    assert spoken_list(["a"]) == "a"
    assert spoken_list(["a", "b", "c"]) == "a, b and c"


def test_mood_drifts_with_time_battery_and_talk(tmp_path):
    clock = VirtualClock(start=1_767_260_000.0)
    mood = Mood(store=JsonFile(tmp_path / "mood.json"), clock=clock)
    assert mood.label in (HAPPY, EXCITED, SLEEPY, GRUMPY)
    mood.energy, mood.happiness = 0.7, 0.6
    clock.advance(3600)
    mood.tick(hour=12, battery=80, charging=False)
    assert mood.energy > 0.7
    clock.advance(3600 * 40)  # long absence is capped
    mood.happiness = 0.8
    clock.advance(3600 * 48)
    mood.tick(hour=12, battery=10, charging=False)
    assert mood.energy < 0.3
    assert mood.label == GRUMPY or mood.label == SLEEPY
    mood.happiness = 0.9
    mood.energy = 0.9
    assert mood.label == EXCITED
    mood.happiness = 0.2
    assert mood.label == GRUMPY
    mood.happiness = 0.6
    mood.energy = 0.1
    assert mood.label == SLEEPY
    mood.energy = 0.6
    assert mood.label == HAPPY
    assert mood.prompt_hint == ""


def test_mood_talk_charging_wake_persistence(tmp_path):
    clock = VirtualClock()
    store = JsonFile(tmp_path / "mood.json")
    mood = Mood(store=store, clock=clock)
    mood.happiness = mood.energy = 0.5
    mood.on_talk("good robot, thank you")
    assert mood.happiness > 0.5
    mood.on_talk("you are stupid and annoying")
    assert mood.happiness < 0.5
    mood.on_talk("what is the weather")
    mood.on_charging()
    mood.on_woken(2)
    assert mood.energy <= 0.25
    assert "sleepy" in mood.prompt_hint.lower() or "grumpy" in mood.prompt_hint.lower()
    mood.save()
    restored = Mood(store=store, clock=clock)
    assert restored.energy == mood.energy
    assert restored.happiness == mood.happiness
    restored.reset()
    assert restored.energy == 0.7
    assert not store.path.exists()


def test_timers_countdown_persist_and_ring(tmp_path):
    clock = VirtualClock(start=1_767_260_000.0)
    store = JsonFile(tmp_path / "timers.json")
    timers = Timers(store=store, clock=clock)
    timer = timers.add_countdown(300, TIMER, "pasta")
    assert timer.id == 1
    assert timers.remaining(timer) == 300
    assert timers.tick() == []
    clock.advance(299)
    assert timers.tick() == []
    clock.advance(1)
    assert timers.tick() == [timer]
    assert timers.pending == []
    assert timers.tick() == []
    reloaded = Timers(store=store, clock=clock)
    assert reloaded.pending == []


def test_timers_countdown_survives_wall_clock_jump(tmp_path):
    clock = VirtualClock(start=1_767_260_000.0)
    timers = Timers(store=JsonFile(tmp_path / "timers.json"), clock=clock)
    timer = timers.add_countdown(600)
    clock.jump_wall(3600)
    assert timers.tick() == []
    assert timers.remaining(timer) == 600  # countdown follows monotonic time
    clock.advance(600)
    assert timers.tick() == [timer]


def test_timers_alarm_uses_wall_clock_and_missed_rules(tmp_path):
    clock = VirtualClock(start=1_767_260_000.0)
    store = JsonFile(tmp_path / "timers.json")
    timers = Timers(store=store, clock=clock)
    due = datetime.fromtimestamp(clock.time() + 120)
    alarm = timers.add_at(due)
    assert alarm.kind == ALARM
    assert timers.next() == alarm
    assert timers.cancel(ALARM, everything=True) == [alarm]
    later = timers.add_countdown(30, REMINDER, "call mum")
    clock.advance(3600)
    # countdown was adjusted on the first tick? no jump, so it fires now (within hour)
    assert timers.tick() == [later]
    old = Timer(5, TIMER, clock.time() - 7200, seconds=10)
    store.save({"timers": [old.__dict__]})
    reloaded = Timers(store=store, clock=clock)
    assert reloaded.pending == []


def test_timer_limits_cancel_snooze_and_persistence(tmp_path):
    clock = VirtualClock()
    store = JsonFile(tmp_path / "timers.json")
    timers = Timers(store=store, clock=clock)
    with pytest_raises(TimerError):
        timers.add_countdown(0)
    with pytest_raises(TimerError):
        timers.add_countdown(40 * 24 * 3600)
    for i in range(20):
        timers.add_countdown(100 + i)
    with pytest_raises(TimerError):
        timers.add_countdown(100)
    first = timers.pending[0]
    assert timers.cancel(TIMER) == [first]
    rest = timers.cancel(TIMER, everything=True)
    assert len(rest) == 19
    assert timers.cancel() == []
    one = timers.add_countdown(50, ALARM, "wake")
    snoozed = timers.snooze(one, 300)
    assert snoozed.kind == ALARM and snoozed.label == "wake"
    assert timers.cancel_id(one.id) and not timers.cancel_id(one.id)
    assert len(Timers(store=store, clock=clock).pending) == 1


def pytest_raises(exc):
    return pytest.raises(exc)


def test_spoken_duration_and_time():
    assert spoken_duration(0) == "0 seconds"
    assert spoken_duration(1) == "1 second"
    assert spoken_duration(65) == "1 minute and 5 seconds"
    assert spoken_duration(3665) == "1 hour and 1 minute"
    assert spoken_duration(90000) == "1 day and 1 hour"
    moment = datetime(2026, 1, 1, 0, 5)
    assert spoken_time(moment) == "12:05 AM"
    assert spoken_time(datetime(2026, 1, 1, 13, 0)) == "1 PM"
    assert spoken_time(datetime(2026, 1, 1, 12, 30)) == "12:30 PM"


def test_timer_corrupt_entries_are_skipped(tmp_path):
    store = JsonFile(tmp_path / "timers.json")
    store.save({"timers": [{"id": "x"}, {"id": 1, "kind": "nope", "due": 1}, "junk"]})
    assert Timers(store=store, clock=VirtualClock()).pending == []
