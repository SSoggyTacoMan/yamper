"""Short-term conversation memory with a hard size limit."""

from __future__ import annotations

from . import config


def estimate_tokens(text: str) -> int:
    """Cheap token estimate (about 4 characters per token)."""
    return (len(text) + 3) // 4


def trim_history(
    history: list[dict[str, str]],
    max_turns: int | None = None,
    max_chars: int | None = None,
    max_tokens: int | None = None,
) -> list[dict[str, str]]:
    """Drop the oldest question-and-answer pairs until every limit is met."""
    turns = config.MAX_HISTORY if max_turns is None else max_turns
    chars = config.MAX_HISTORY_CHARS if max_chars is None else max_chars
    tokens = config.MAX_HISTORY_TOKENS if max_tokens is None else max_tokens
    if turns <= 0:
        return []
    kept = list(history)[-turns * 2 :]
    while kept and (
        sum(len(m["content"]) for m in kept) > chars
        or sum(estimate_tokens(m["content"]) for m in kept) > tokens
    ):
        kept = kept[2:]
    return kept
