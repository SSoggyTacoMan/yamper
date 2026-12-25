"""Yamper's sound effects, calculated from a few notes. There are no audio files.

Rising notes mean "I'm with you", falling notes mean "I'm done" or "that went wrong".
"""

from __future__ import annotations

from dataclasses import dataclass

from .dsp import FULL_SCALE, Clip

RATE = 24000


@dataclass(frozen=True)
class Note:
    start: float  # Hz
    seconds: float
    end: float = 0.0  # Hz to glide to; 0 keeps the pitch
    level: float = 0.35
    gap: float = 0.0  # silence after the note
    rough: float = 0.0  # adds overtones and noise, for barks


C5, E5, G5, A5, C6, E6, G6 = 523.25, 659.25, 783.99, 880.0, 1046.5, 1318.5, 1568.0

VOCABULARY: dict[str, tuple[Note, ...]] = {
    "boot": (Note(C5, 0.12), Note(E5, 0.12), Note(G5, 0.12), Note(C6, 0.3, 1100)),
    "listen": (Note(A5, 0.07, C6, 0.3),),
    "listen_end": (Note(C6, 0.07, A5, 0.25),),
    "thinking": (Note(G5, 0.05, 0, 0.12, 0.12), Note(A5, 0.05, 0, 0.12)),
    "success": (Note(G5, 0.09), Note(C6, 0.18)),
    "error": (Note(E5, 0.14, 560, 0.3), Note(415, 0.28, 330, 0.3)),
    "low_battery": (Note(A5, 0.12, 0, 0.3, 0.08), Note(E5, 0.12, 0, 0.3, 0.08), Note(C5, 0.25)),
    "charging": (Note(C5, 0.08), Note(G5, 0.08), Note(E6, 0.16)),
    "timer": (
        Note(C6, 0.12, 0, 0.45, 0.05),
        Note(E6, 0.12, 0, 0.45, 0.05),
        Note(G6, 0.2, 0, 0.45, 0.45),
    ),
    "sleep": (Note(G5, 0.18, E5, 0.25), Note(E5, 0.18, C5, 0.2), Note(C5, 0.4, 390, 0.15)),
    "wake": (Note(C5, 0.1, E5), Note(G5, 0.16, C6)),
    "volume": (Note(C6, 0.08),),
    "warning": (Note(A5, 0.1, 0, 0.35, 0.1), Note(A5, 0.1, 0, 0.35)),
    "bark": (Note(430, 0.09, 230, 0.5, 0.09, 0.7), Note(480, 0.12, 210, 0.5, 0, 0.7)),
}

_cache: dict[str, Clip] = {}


def render(name: str) -> Clip:
    if name not in _cache:
        import numpy as np

        _cache[name] = Clip(np.concatenate([_note(note) for note in VOCABULARY[name]]), RATE)
    return _cache[name]


def _note(note: Note):
    import numpy as np

    count = int(RATE * note.seconds)
    pitch = np.linspace(note.start, note.end or note.start, count)
    phase = 2 * np.pi * np.cumsum(pitch) / RATE
    # A soft second harmonic sounds warmer than a plain sine on a small speaker.
    wave = np.sin(phase) + 0.25 * np.sin(2 * phase)
    if note.rough:
        noise = np.random.default_rng(7).uniform(-1, 1, count)
        wave += note.rough * (0.6 * np.sin(3 * phase) + 0.4 * np.sin(5 * phase) + 0.5 * noise)
    wave /= np.abs(wave).max()
    attack = min(int(RATE * 0.006), count // 2)
    envelope = np.ones(count)
    envelope[:attack] = np.linspace(0, 1, attack)
    release = count - attack
    envelope[attack:] = np.linspace(1, 0, release) ** 1.5
    samples = (wave * envelope * note.level * FULL_SCALE).astype(np.int16)
    return np.concatenate([samples, np.zeros(int(RATE * note.gap), dtype=np.int16)])
