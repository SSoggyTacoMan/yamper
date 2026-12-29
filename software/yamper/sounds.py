"""Yamper's sound effects, calculated from a few taps. There are no audio files.

They should sound like small wooden things, not like a computer: every tap starts with a
soft knock, its overtones fade before the note does, and notes ring into each other.
Rising notes mean "I'm with you", falling notes mean "I'm done" or "that went wrong".
"""

from __future__ import annotations

from dataclasses import dataclass

from .dsp import FULL_SCALE, Clip

RATE = 24000


@dataclass(frozen=True)
class Tap:
    at: float  # seconds after the start
    pitch: float  # Hz
    ring: float  # seconds until it is silent
    level: float = 0.4
    end: float = 0.0  # Hz to slide to, like a drop of water; 0 keeps the pitch
    rough: float = 0.0  # adds noise, for barks


C4, E4, G4, A4, C5, D5, E5, G5 = 261.6, 329.6, 392.0, 440.0, 523.3, 587.3, 659.3, 784.0

# "listen" stays short: when Yamper listens by itself, the microphone opens after it.
VOCABULARY: dict[str, tuple[Tap, ...]] = {
    "boot": (
        *(Tap(0.0, C4, 0.9), Tap(0.13, G4, 0.9), Tap(0.26, D5, 0.9, 0.35)),
        Tap(0.44, E5, 1.1, 0.4),
    ),
    "listen": (Tap(0.0, 340, 0.12, 0.42, 620),),
    "listen_end": (Tap(0.0, 560, 0.13, 0.32, 330),),
    "thinking": (Tap(0.0, E4, 0.16, 0.16), Tap(0.17, G4, 0.2, 0.13)),
    "success": (Tap(0.0, G4, 0.4), Tap(0.1, D5, 0.6, 0.42)),
    "error": (Tap(0.0, E4, 0.3, 0.42, 318), Tap(0.19, C4, 0.5, 0.45, 246)),
    "low_battery": (Tap(0.0, A4, 0.4), Tap(0.2, E4, 0.4), Tap(0.4, C4, 0.6)),
    "charging": (Tap(0.0, 300, 0.12, 0.35, 520), Tap(0.11, G4, 0.4), Tap(0.22, E5, 0.7, 0.4)),
    "timer": (
        *(Tap(0.0, C5, 0.5, 0.6), Tap(0.14, E5, 0.5, 0.6), Tap(0.28, G5, 0.6, 0.65)),
        *(Tap(0.56, E5, 0.5, 0.55), Tap(0.7, G5, 0.7, 0.65)),
    ),
    "sleep": (Tap(0.0, G4, 0.6, 0.3), Tap(0.22, E4, 0.7, 0.26), Tap(0.48, C4, 1.0, 0.22)),
    "wake": (Tap(0.0, C4, 0.4, 0.35), Tap(0.12, G4, 0.4, 0.38), Tap(0.24, C5, 0.7, 0.4)),
    "volume": (Tap(0.0, G4, 0.09, 0.35),),
    "warning": (Tap(0.0, A4, 0.25, 0.45), Tap(0.18, A4, 0.35, 0.45)),
    "bark": (Tap(0.0, 430, 0.1, 0.5, 230, 0.7), Tap(0.18, 480, 0.13, 0.5, 210, 0.7)),
}
SILENCE_AFTER = {"timer": 0.35}  # it repeats
# How loud each overtone of a wooden bar is, and how much sooner it fades.
OVERTONES = ((1.0, 1.0, 1.0), (2.0, 0.12, 1.8), (3.93, 0.16, 4.0), (9.2, 0.04, 9.0))
ROOM = ((0.013, 0.16), (0.021, 0.12), (0.034, 0.08), (0.055, 0.05))  # (seconds, loudness)

_cache: dict[str, Clip] = {}


def render(name: str) -> Clip:
    if name not in _cache:
        import numpy as np

        taps = VOCABULARY[name]
        seconds = max(tap.at + tap.ring for tap in taps)
        dry = np.zeros(int(RATE * seconds))
        for tap in taps:
            wave, start = _tap(tap), int(RATE * tap.at)
            part = dry[start : start + len(wave)]
            part += wave[: len(part)]
        wet = dry.copy()
        for delay, loudness in ROOM:  # a hint of a room, inside the same length
            late = int(RATE * delay)
            wet[late:] += loudness * dry[:-late]
        fade = min(int(RATE * 0.02), len(wet))
        wet[-fade:] *= np.linspace(1, 0, fade)
        wet *= max(tap.level for tap in taps) / np.max(np.abs(wet))
        quiet = np.zeros(int(RATE * SILENCE_AFTER.get(name, 0.0)))
        samples = np.concatenate([wet, quiet]) * FULL_SCALE
        _cache[name] = Clip(samples.astype(np.int16), RATE)
    return _cache[name]


def _tap(tap: Tap):
    import numpy as np

    count = int(RATE * tap.ring)
    time = np.arange(count) / RATE
    noise = np.random.default_rng(7).uniform(-1, 1, count)
    pitch = np.full(count, tap.pitch)
    if tap.end:
        # Most of the slide happens at once, as with a drop.
        pitch = tap.end + (tap.pitch - tap.end) * np.exp(-5 * time / tap.ring)
    phase = 2 * np.pi * np.cumsum(pitch) / RATE
    if tap.rough:
        wave = sum(np.sin(n * phase) * loud for n, loud in ((1, 1.0), (2, 0.25), (3, 0.4)))
        wave = (wave + tap.rough * 0.5 * noise) * np.linspace(1, 0, count) ** 1.5
    else:
        fading = 5.0 / tap.ring
        wave = sum(
            loud * np.sin(times * phase) * np.exp(-fading * sooner * time)
            for times, loud, sooner in OVERTONES
        )
        soft = np.convolve(noise, np.ones(12) / 12, "same")  # felt, not a click
        wave = wave + 0.5 * soft * np.exp(-time / 0.004)
    attack = min(int(RATE * 0.003), count)
    wave[:attack] *= np.linspace(0, 1, attack)
    return tap.level * wave / np.max(np.abs(wave))
