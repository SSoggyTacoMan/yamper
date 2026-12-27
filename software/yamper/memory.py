"""What Yamper remembers about its people. Stored only on the robot, in ``memory.json``.

Only short facts are kept, never conversations. Facts are added to the model prompt,
so they do reach the chosen AI provider while chatting.
"""

from __future__ import annotations

import re
import threading
from collections.abc import Iterable
from typing import Any

from .clock import Clock
from .state import JsonFile, as_list, as_number, state_dir

VERSION = 1
MAX_FACTS = 50
MAX_FACT_LENGTH = 160
MAX_TOPICS = 5
PROMPT_CHARS = 900

_STOPWORDS = frozenset(
    """a about am an and any are be been but by can could did do does for from get give go had has
    have he her him his how i if in is it its just know let like make me more my no not of on or our
    please say she should so some tell than that the their them then there they thing things think
    this to too up us want was we were what when where which who why will with would you your yamper
    really very much many yes okay hey hello""".split()
)

# Only a sentence that starts with the fact itself: "my sister thinks I like trains" and
# "what if I hate school" say nothing about the speaker.
_LEAD = (
    r"^(?:(?:hey|hi|hello|oh|well|so|yes|yeah|no|and|but|also|actually|yamper|by the way|"
    r"guess what|you know(?: what)?|i think|because),? )*"
)
_LIKE = re.compile(
    _LEAD + r"i (?:really |absolutely |also )*(like|love|hate|don't like|do not like) "
    r"([a-z][a-z' -]{1,40}?)(?: (?:and i|but|because|so|very much|a lot)\b.*)?$"
)
_FAVOURITE = re.compile(_LEAD + r"my favou?rite ([a-z ]{2,24}?) is ([a-z0-9][a-z0-9' -]{0,40})$")
# To tell "I like Alice and you" from "I am seven and you have two eyes".
_CLAUSE = frozenset({"", "that", "because", "if", "when", "so"})
_JOINING = frozenset({"and", "or", "but"})
_AFTER_OBJECT = frozenset(
    """and or but because so if when that too both all most best more a the very to for with in on
    at from""".split()
)
_BETWEEN = frozenset(
    """really also always still never just only often usually sometimes actually probably
    definitely""".split()
)
_VAGUE = frozenset({"it", "that", "this", "you", "them", "him", "her", "to", "when", "what", "how"})


def normalise(text: str) -> str:
    text = text.lower().replace("favorite", "favourite").replace("color", "colour")
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def tidy(text: str) -> str:
    """One line, printable characters only, limited length."""
    text = "".join(ch for ch in " ".join(text.split()) if ch.isprintable())
    return text[:MAX_FACT_LENGTH].strip(" .,!?")


def from_speaker(text: str) -> str:
    """Turn "my cat is called Tom" into a note that still makes sense later."""
    swaps = {
        "i": "you",
        "i'm": "you're",
        "i've": "you've",
        "i'll": "you'll",
        "my": "your",
        "mine": "yours",
        "yours": "mine",
        "yourself": "myself",
        "you're": "I'm",
        "you've": "I've",
        "you'll": "I'll",
        "me": "you",
        "myself": "yourself",
        "your": "my",
        "you": "me",
    }
    verbs = {("i", "am"): "are", ("i", "was"): "were", ("you", "are"): "am", ("you", "were"): "was"}
    said = text.split()
    words = []
    before = subject = ""
    for word, after in zip(said, [*said[1:], "and"], strict=False):
        lowered = word.lower()
        starts = before in _CLAUSE or (before in _JOINING and after.lower() not in _AFTER_OBJECT)
        if lowered == "you" and starts:
            words.append("I")  # "you have two eyes", but "I like you"
        else:
            words.append(verbs.get((subject, lowered)) or swaps.get(lowered, word))
        if lowered not in _BETWEEN:
            subject = lowered  # "I really am" is still about "I"
        before = lowered
    return " ".join(words)


def learnable_fact(text: str) -> str | None:
    """Find a simple, lasting preference in an ordinary sentence."""
    lowered = text.lower().replace("’", "'").strip(" .!")
    if "?" in text:
        return None
    for sentence in re.split(r"[.!;] +", lowered):
        if match := _FAVOURITE.search(sentence):
            return f"my favourite {match.group(1)} is {match.group(2)}"
        if match := _LIKE.search(sentence):
            thing = match.group(2).strip()
            if thing.split()[0] not in _VAGUE:
                return f"I {match.group(1)} {thing}"
    return None


def topic_of(text: str) -> str | None:
    """A few keywords instead of the sentence itself."""
    words = [w for w in normalise(text).split() if w not in _STOPWORDS and len(w) > 2]
    return " ".join(words[:4]) or None


class Memory:
    def __init__(self, store: JsonFile | None = None, clock: Clock | None = None):
        self._store = store or JsonFile(state_dir() / "memory.json")
        self._clock = clock or Clock()
        self._lock = threading.RLock()
        self._data = self._clean(self._store.load())
        if not self._data["first_met"]:
            self._data["first_met"] = self._clock.time()

    @staticmethod
    def _clean(raw: dict[str, Any]) -> dict[str, Any]:
        """Accept files from older versions and hand-edited files."""

        def number(value: Any) -> float:
            return max(as_number(value), 0)

        facts = []
        for item in as_list(raw.get("facts")):
            text = item.get("text") if isinstance(item, dict) else item
            if isinstance(text, str) and tidy(text):
                added = item.get("added") if isinstance(item, dict) else 0
                facts.append({"text": tidy(text), "added": number(added)})
        topics = [tidy(t) for t in as_list(raw.get("topics")) if isinstance(t, str) and tidy(t)]
        return {
            "version": VERSION,
            "first_met": number(raw.get("first_met")),
            "interactions": int(number(raw.get("interactions"))),
            "last_seen": number(raw.get("last_seen")),
            "facts": facts[-MAX_FACTS:],
            "topics": topics[-MAX_TOPICS:],
        }

    def _save(self) -> None:
        self._store.save(self._data)

    @property
    def facts(self) -> list[str]:
        with self._lock:
            return [fact["text"] for fact in self._data["facts"]]

    @property
    def topics(self) -> list[str]:
        with self._lock:
            return list(self._data["topics"])

    @property
    def interactions(self) -> int:
        return self._data["interactions"]

    def note_interaction(self, text: str) -> None:
        with self._lock:
            self._data["interactions"] += 1
            self._data["last_seen"] = self._clock.time()
            topic = topic_of(text)
            if topic:
                topics = [t for t in self._data["topics"] if t != topic]
                self._data["topics"] = [*topics, topic][-MAX_TOPICS:]
            self._save()

    def remember(self, text: str) -> bool:
        """Store a fact. Returns False when it was already known or empty."""
        fact = tidy(text)
        key = normalise(fact)
        if not key:
            return False
        with self._lock:
            facts = self._data["facts"]
            for index, known in enumerate(facts):
                known_key = normalise(known["text"])
                if _contains(known_key, key):
                    facts.append(facts.pop(index))
                    self._save()
                    return False
                if _contains(key, known_key) or _same_subject(known_key, key):
                    facts.pop(index)
                    break
            facts.append({"text": fact, "added": self._clock.time()})
            del facts[:-MAX_FACTS]
            self._save()
            return True

    def forget_last(self) -> str | None:
        with self._lock:
            if not self._data["facts"]:
                return None
            removed = self._data["facts"].pop()["text"]
            self._save()
            return removed

    def forget_matching(self, text: str) -> list[str]:
        """Remove facts that contain every meaningful word of the text."""
        wanted = {w for w in normalise(text).split() if w not in _STOPWORDS}
        if not wanted:
            return []
        with self._lock:
            removed = [f["text"] for f in self._data["facts"] if wanted <= _words(f["text"])]
            self._data["facts"] = [f for f in self._data["facts"] if f["text"] not in removed]
            self._data["topics"] = [t for t in self._data["topics"] if not wanted & _words(t)]
            self._save()
            return removed

    def forget_exactly(self, text: str) -> bool:
        with self._lock:
            kept = [fact for fact in self._data["facts"] if fact["text"] != text]
            found = len(kept) != len(self._data["facts"])
            self._data["facts"] = kept
            if found:
                self._save()
            return found

    def forget_everything(self) -> None:
        with self._lock:
            self._store.delete()
            self._data = self._clean({})
            self._data["first_met"] = self._clock.time()

    def prompt_notes(self) -> str:
        """The newest facts first, within a fixed budget for the small Pi and the model."""
        lines: list[str] = []
        used = 0
        for fact in reversed(self.facts):
            line = f'- Someone said: "{fact}"'
            if used + len(line) > PROMPT_CHARS:
                break
            lines.append(line)
            used += len(line) + 1
        if self.topics:
            lines.append(f"- Recent topics: {', '.join(self.topics)}")
        return "\n".join(lines)

    def export(self) -> dict[str, Any]:
        with self._lock:
            return {**self._data, "facts": [dict(f) for f in self._data["facts"]]}


def _contains(text: str, part: str) -> bool:
    return f" {part} " in f" {text} "


def _words(text: str) -> set[str]:
    return set(normalise(text).split())


def _same_subject(old: str, new: str) -> bool:
    """A new favourite colour replaces the old one, and "I hate peas" replaces "I like peas"."""
    for pattern in (
        r"(?:my|your) favourite ([a-z ]+?) is ",
        r"i (?:really |also )*(?:like|love|hate|don t like|do not like) (.+)$",
    ):
        before, after = re.match(pattern, old), re.match(pattern, new)
        if before and after and before.group(1) == after.group(1):
            return True
    return False


def spoken_list(items: Iterable[str]) -> str:
    items = list(items)
    if len(items) <= 1:
        return "".join(items)
    return f"{', '.join(items[:-1])} and {items[-1]}"
