from datetime import datetime

import pytest
from yamper import config, history, persona, reply_text
from yamper.settings import SettingError, Settings
from yamper.state import JsonFile


def _settings(tmp_path):
    cfg = config.load_config({"LLM_PROVIDER": "mock", "AUDIO_PROVIDER": "free"})
    return Settings(store=JsonFile(tmp_path / "settings.json"), cfg=cfg)


def test_settings_defaults_validation_update_and_listeners(tmp_path):
    settings = _settings(tmp_path)
    assert settings.robot_name == "Yamper"
    assert settings.volume == 70
    assert settings.muted is False
    seen = []
    settings.on_change(lambda name, value: seen.append((name, value)))
    changed = settings.update({"owner_name": "  Sam   Lee ", "volume": 55.4, "moods": False})
    assert changed == {"owner_name": "Sam Lee", "volume": 55, "moods": False}
    assert seen[-3:] == [("owner_name", "Sam Lee"), ("volume", 55), ("moods", False)]
    assert _settings(tmp_path).owner_name == "Sam Lee"
    assert settings.update({"volume": 55}) == {}
    with pytest.raises(SettingError, match="Unknown setting"):
        settings.update({"nope": 1})
    with pytest.raises(SettingError, match="between"):
        settings.update({"volume": 120})
    with pytest.raises(SettingError, match="on or off"):
        settings.update({"muted": 1})
    with pytest.raises(SettingError, match="number"):
        settings.update({"volume": "loud"})
    with pytest.raises(SettingError, match="number"):
        settings.update({"volume": True})
    with pytest.raises(SettingError, match="one of"):
        settings.update({"talk_mode": "shout"})
    with pytest.raises(SettingError, match="Unknown timezone"):
        settings.update({"timezone": "Mars/Olympus"})
    with pytest.raises(SettingError, match="needs a name"):
        settings.update({"robot_name": ""})
    settings.update({"timezone": "Europe/Amsterdam"})
    assert settings.timezone == "Europe/Amsterdam"
    # A failed batch changes nothing.
    with pytest.raises(SettingError):
        settings.update({"owner_name": "Other", "volume": 999})
    assert settings.owner_name == "Sam Lee"
    assert settings.as_dict()["volume"] == 55
    settings.reset()
    assert settings.owner_name == ""
    assert settings.volume == 70
    assert not (tmp_path / "settings.json").exists()


def test_settings_ignores_invalid_saved_values(tmp_path):
    path = JsonFile(tmp_path / "settings.json")
    path.save({"volume": 999, "owner_name": "Kim", "unknown": 1})
    settings = Settings(store=path, cfg=config.load_config({"LLM_PROVIDER": "mock"}))
    assert settings.owner_name == "Kim"
    assert settings.volume == 70


def test_build_prompt_bounded_and_contains_context():
    now = datetime(2026, 1, 1, 14, 30)
    prompt = persona.build_prompt(
        "Pip",
        owner="Sam",
        now=now,
        mood_hint="Right now you feel extra energetic.",
        memory_notes='- Someone said: "I like trains"',
        playful=False,
    )
    assert "Pip" in prompt
    assert "Sam" in prompt
    assert "Thursday afternoon" in prompt
    assert "14:30" in prompt
    assert "extra energetic" in prompt
    assert "I like trains" in prompt
    assert "Be calm" in prompt
    assert len(prompt) < 6000
    plain = persona.build_prompt("Yamper")
    assert "personal assistant" in plain and "One to three" in plain
    assert "vegetarian" in persona.build_prompt("Yamper", wishes="I am vegetarian")
    assert "one or two short" in persona.build_prompt("Yamper", length="short")


def test_greeting_variants():
    assert persona.part_of_day(6) == "morning"
    assert persona.part_of_day(13) == "afternoon"
    assert persona.part_of_day(19) == "evening"
    assert persona.part_of_day(23) == "night"
    first = persona.greeting("", datetime(2026, 1, 1, 9), name="Pip", first_time=True)
    assert "Pip" in first and "What's your name?" in first
    night = persona.greeting("", datetime(2026, 1, 1, 23))
    assert "late" in night
    sleepy = persona.greeting("Sam", datetime(2026, 1, 1, 9), sleepy=True)
    assert "Sam" in sleepy and "sleepy" in sleepy
    hello = persona.greeting("Sam", datetime(2026, 1, 1, 9))
    assert "Good morning Sam" in hello


def test_clean_for_speech_and_emotion():
    text = "[happy] **Hello** there [calm] *waves* [link](https://x.test) https://y.test 😀"
    cleaned = persona.clean_for_speech(text)
    assert cleaned == "Hello there link"
    assert persona.clean_for_speech("I *really* mean it. *wags tail*") == "I really mean it."
    assert persona.find_emotion("Hello [curious]") == "curious"
    assert persona.find_emotion("[unknown] hi") is None
    assert persona.find_emotion("plain") is None


def test_reply_reader_splits_sentences_and_feelings():
    reader = reply_text.ReplyReader()
    assert reader.feed("Hello there. How are") == [("Hello there.", None)]
    assert reader.feed(" you? [happy] Yes! Fine.") == [("How are you?", None)]
    assert reader.finish() == [("Yes! Fine.", "happy")]
    everything = reader.text
    assert "Hello there." in everything
    assert not reader.full


def test_reply_reader_keeps_numbers_abbreviations_and_limits_long_text():
    reader = reply_text.ReplyReader()
    assert reader.feed("The value is 3.") == []
    assert reader.feed("5 degrees. ") == [("The value is 3.5 degrees.", None)]
    assert reader.feed("Mr. Smith is here. ") == [("Mr. Smith is here.", None)]
    long_reader = reply_text.ReplyReader()
    chunks = long_reader.feed("word " * 60)
    assert chunks
    assert all(len(text) <= 200 for text, _ in chunks)
    for _ in range(20):
        long_reader.feed("This is a fairly long sentence that keeps going for a while. ")
    assert long_reader.full
    assert long_reader.finish() == []


def test_reply_reader_short_sentence_joining_and_emotion_carry():
    reader = reply_text.ReplyReader()
    assert reader.feed("[love] Yes. ") == [("Yes.", "love")]
    assert reader.feed("I really like that idea. ") == [("I really like that idea.", None)]


def test_reply_reader_joins_short_follow_up_sentence():
    reader = reply_text.ReplyReader()
    assert reader.feed("Hello there. Short. ") == [("Hello there.", None)]
    assert reader.finish() == [("Short.", None)]


def test_sounds_like_detects_yamper_own_voice():
    assert reply_text.sounds_like("my battery is at 60", "My battery is at 60 percent.")
    assert not reply_text.sounds_like("what time is it", "It's 9:30 AM.")
    assert not reply_text.sounds_like("yes", "yes yes yes")
    assert not reply_text.sounds_like("", "")


def test_trim_history_limits_turns_chars_and_tokens():
    turns = []
    for i in range(6):
        turns += [
            {"role": "user", "content": f"question {i}"},
            {"role": "assistant", "content": f"answer {i} " + "x" * 80},
        ]
    assert len(history.trim_history(turns, max_turns=2)) == 4
    assert history.trim_history(turns, max_turns=0) == []
    trimmed = history.trim_history(turns, max_chars=200, max_tokens=1000)
    assert trimmed and sum(len(m["content"]) for m in trimmed) <= 200
    token_trimmed = history.trim_history(turns, max_chars=99999, max_tokens=40)
    assert token_trimmed and sum(history.estimate_tokens(m["content"]) for m in token_trimmed) <= 40
    assert history.trim_history(turns, max_tokens=1) == []
