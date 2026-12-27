"""Cut the model's streamed text into sentences that can be spoken one by one."""

from __future__ import annotations

import re
from difflib import SequenceMatcher

from .persona import clean_for_speech, find_emotion

MAX_CHARACTERS = 900
LONG_SENTENCE = 180
SHORT_SENTENCE = 12

_END = re.compile(r"[.!?…]+[\"')\]]*\s+|\n+")
_ABBREVIATION = re.compile(r"(?:^|[\s(])(?:mr|mrs|ms|dr|st|vs|e\.g|i\.e|etc|\d{1,2})\.$", re.I)


class ReplyReader:
    """Feed it pieces of text; it returns (sentence, feeling) as soon as one is complete.

    A sentence only counts as complete when something follows it, so "3.5" is never cut
    in two. Very short sentences after the first are joined with the next one: a
    separate request for "Yes!" takes longer than saying it.
    """

    def __init__(self) -> None:
        self._buffer = ""
        self._thinking = False
        self._maybe_tag = ""
        self._carried = ""
        self._emotion: str | None = None
        self._count = 0
        self.spoken: list[str] = []

    @property
    def full(self) -> bool:
        """Long enough; nobody wants to listen to an essay."""
        return sum(map(len, self.spoken)) >= MAX_CHARACTERS

    @property
    def text(self) -> str:
        return " ".join(self.spoken)

    def _visible(self, piece: str) -> str:
        """Leave out <think>...</think>, which some free models write before the answer."""
        text, self._maybe_tag = self._maybe_tag + piece, ""
        shown = ""
        while True:
            tag = "</think>" if self._thinking else "<think>"
            before, found, rest = text.partition(tag)
            if not found:
                break
            shown += "" if self._thinking else before
            self._thinking = not self._thinking
            text = rest
        # The end can be the first half of a tag; wait for the next piece to know.
        sizes = range(min(len(tag) - 1, len(text)), 0, -1)
        size = next((size for size in sizes if tag.startswith(text[-size:])), 0)
        self._maybe_tag = text[len(text) - size :]
        return shown if self._thinking else shown + text[: len(text) - size]

    def feed(self, piece: str) -> list[tuple[str, str | None]]:
        self._buffer += self._visible(piece)
        ready = []
        start = 0
        for match in _END.finditer(self._buffer):
            candidate = self._buffer[start : match.end()].strip()
            if _ABBREVIATION.search(candidate):
                continue
            ready += self._take(candidate)
            start = match.end()
        self._buffer = self._buffer[start:]
        while len(self._buffer) > LONG_SENTENCE:
            part = self._buffer[:LONG_SENTENCE]
            cut = max(part.rfind(", "), part.rfind("; ")) + 1
            if cut <= SHORT_SENTENCE:
                cut = part.rfind(" ")
            if cut <= 0:
                cut = LONG_SENTENCE
            ready += self._take(self._buffer[:cut])
            self._buffer = self._buffer[cut:].lstrip()
        return ready

    def finish(self) -> list[tuple[str, str | None]]:
        rest, self._buffer = self._buffer, ""
        if not self._thinking:
            rest += self._maybe_tag
        ready = self._take(rest, last=True)
        return ready

    def _take(self, raw: str, last: bool = False) -> list[tuple[str, str | None]]:
        self._emotion = find_emotion(raw) or self._emotion
        text = clean_for_speech(raw)
        if self._carried:
            text = f"{self._carried} {text}".strip()
            self._carried = ""
        if not any(ch.isalnum() for ch in text) or self.full:
            return []
        if not last and self._count and len(text) < SHORT_SENTENCE:
            self._carried = text
            return []
        self._count += 1
        self.spoken.append(text)
        emotion, self._emotion = self._emotion, None
        return [(text, emotion)]


def sounds_like(heard: str, spoken: str) -> bool:
    """True when the microphone probably picked up Yamper's own voice."""
    words = re.findall(r"[a-z0-9']+", heard.lower())
    own = re.findall(r"[a-z0-9']+", spoken.lower())
    # In the same order: an answer often uses the words of the question, but not like that.
    blocks = SequenceMatcher(None, words, own, autojunk=False).get_matching_blocks()
    return len(words) >= 3 and sum(block.size for block in blocks) / len(words) >= 0.8
