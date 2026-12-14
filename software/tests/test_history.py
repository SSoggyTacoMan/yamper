from yamper import audio, config


def _turn(n, size=8):
    return [
        {"role": "user", "content": f"u{n}-" + "x" * size},
        {"role": "assistant", "content": f"a{n}-" + "y" * size},
    ]


def _history(turns, size=8):
    result = []
    for i in range(turns):
        result.extend(_turn(i, size=size))
    return result


def test_trim_history_by_turns():
    history = _history(5)
    trimmed = audio.trim_history(history, max_turns=2, max_chars=10000, max_tokens=10000)
    assert len(trimmed) == 4
    assert trimmed[0]["content"].startswith("u3-")
    assert trimmed[-1]["content"].startswith("a4-")


def test_trim_history_by_chars_drops_oldest_turns():
    history = _history(4, size=10)  # ~14 chars per message, ~28 per turn
    trimmed = audio.trim_history(history, max_turns=10, max_chars=32, max_tokens=10000)
    total = sum(len(m["content"]) for m in trimmed)
    assert total <= 32
    assert trimmed[0]["content"].startswith("u3-")
    assert len(trimmed) == 2


def test_trim_history_by_tokens_drops_oldest_turns():
    # 4 chars/message -> 1 estimated token each; 4 turns = 8 tokens
    history = _history(4, size=0)
    trimmed = audio.trim_history(history, max_turns=10, max_chars=10000, max_tokens=2)
    assert len(trimmed) == 2
    assert trimmed[0]["content"].startswith("u3-")
    assert audio.estimate_tokens("abcd") == 1
    assert audio.estimate_tokens("abcde") == 2


def test_trim_history_zero_turns_and_empty():
    assert audio.trim_history([], max_turns=5, max_chars=100, max_tokens=100) == []
    assert audio.trim_history(_history(2), max_turns=0, max_chars=100, max_tokens=100) == []


def test_chat_trims_history_by_turns_using_config(monkeypatch):
    monkeypatch.setattr(config, "LLM_PROVIDER", "mock")
    monkeypatch.setattr(config, "MAX_HISTORY", 2)
    monkeypatch.setattr(config, "MAX_HISTORY_CHARS", 10000)
    monkeypatch.setattr(config, "MAX_HISTORY_TOKENS", 10000)

    history = []
    for i in range(5):
        _, history = audio.chat(f"message-{i}", history)

    assert len(history) == 4
    assert history[0]["content"] == "message-3"
    assert history[-1]["content"] == "Mock reply: message-4"


def test_chat_trims_history_by_chars_and_tokens(monkeypatch):
    monkeypatch.setattr(config, "LLM_PROVIDER", "mock")
    monkeypatch.setattr(config, "MAX_HISTORY", 10)
    monkeypatch.setattr(config, "MAX_HISTORY_CHARS", 100)
    monkeypatch.setattr(config, "MAX_HISTORY_TOKENS", 10000)

    history = []
    for i in range(5):
        _, history = audio.chat(f"long-message-{i}-" + "z" * 20, history)

    assert sum(len(m["content"]) for m in history) <= 100
    assert history[-1]["content"].startswith("Mock reply: long-message-4")

    monkeypatch.setattr(config, "MAX_HISTORY_CHARS", 10000)
    monkeypatch.setattr(config, "MAX_HISTORY_TOKENS", 4)
    _, history = audio.chat("abcd", [])
    assert sum(audio.estimate_tokens(m["content"]) for m in history) <= 4
