"""Yamper's face: what both eyes look like at any moment.

``Face`` is a plain calculation without threads, hardware or a clock of its own: the
same calls give the same pictures, which makes it easy to test and to render.

Every expression is a ``Pose`` for one eye. The face always moves smoothly from the
pose it has to the pose it wants, and adds life on top: breathing, blinking, glances
and small idle tricks.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field, fields, replace
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from . import config

W, H = config.OLED_WIDTH, config.OLED_HEIGHT
CX, CY = W // 2, H // 2
S = H / 64  # everything is designed for 64 pixels high


@dataclass(frozen=True)
class Pose:
    width: float = 27.0  # half the width of the eye
    height: float = 27.0
    pupil: float = 13.0
    x: float = 0.0  # gaze, -1 to 1
    y: float = 0.0
    top: float = 0.0  # how far the upper lid is closed, 0 to 1
    tilt: float = 0.0  # above 0 the inner corner is lower (cross), below 0 the outer (sad)
    bottom: float = 0.0  # lower lid pushed up, as in a smile


BASE = Pose()


@dataclass(frozen=True)
class Look:
    """An expression: a pose, how fast it is reached and what may happen on top."""

    pose: Pose = BASE
    right: dict[str, float] = field(default_factory=dict)  # differences for the right eye
    speed: float = 12.0
    blink: bool = True
    glance: float = 0.0  # how much the gaze wanders
    shape: str = "round"  # shape of the pupil
    bounce: float = 0.0
    over: str = ""  # drawn instead of or over the eyes: "joy", "shades", "glass", "blush"


EMOTIONS: dict[str, Look] = {
    "neutral": Look(glance=0.5),
    "happy": Look(replace(BASE, bottom=0.3, y=-0.35, height=26), glance=0.3),
    "excited": Look(replace(BASE, bottom=0.25, pupil=15), glance=0.6, shape="star", bounce=2),
    "love": Look(replace(BASE, bottom=0.12, pupil=16), glance=0.1, shape="heart", bounce=1),
    "curious": Look(replace(BASE, y=-0.25), {"height": 31, "width": 29, "pupil": 15}, glance=0.6),
    "confused": Look(replace(BASE, top=0.35, tilt=0.15), {"top": 0.0, "height": 29}, glance=0.8),
    "surprised": Look(replace(BASE, width=30, height=31, pupil=8), speed=25, blink=False),
    "sad": Look(replace(BASE, top=0.3, tilt=-0.4, y=0.45, pupil=14), speed=6, glance=0.1),
    "sleepy": Look(replace(BASE, top=0.55, y=0.35, height=24), speed=4, glance=0.1),
    "grumpy": Look(replace(BASE, top=0.32, tilt=0.45, pupil=11), glance=0.2),
    "angry": Look(replace(BASE, top=0.4, tilt=0.7, pupil=10), speed=16, glance=0.1),
    "proud": Look(replace(BASE, top=0.15, bottom=0.22, y=-0.1), glance=0.1),
    "silly": Look(replace(BASE, bottom=0.2, x=0.6, y=0.3), {"x": -0.6, "height": 22}, bounce=1),
    "laughing": Look(blink=False, bounce=4, over="joy"),
    "wink": Look(replace(BASE, bottom=0.2), {"top": 1.0}, blink=False),
    "cool": Look(blink=False, over="shades"),
    "shy": Look(replace(BASE, top=0.1, x=0.5, y=0.6, pupil=15), glance=0.1, over="blush"),
    "determined": Look(replace(BASE, top=0.22, tilt=0.3, bottom=0.12, pupil=12), glance=0.1),
    "bored": Look(replace(BASE, top=0.5, x=0.7, y=-0.1, height=25), speed=5, glance=0.2),
    "dizzy": Look(blink=False, shape="spiral", bounce=1),
}

STATES: dict[str, Look] = {
    "idle": Look(glance=1.0),
    "listening": Look(replace(BASE, width=29, height=29, pupil=16, y=-0.1), speed=20, glance=0.05),
    "thinking": Look(
        replace(BASE, top=0.15, x=0.45, y=-0.45, pupil=11), {"top": 0.25}, glance=0.15
    ),
    "speaking": Look(glance=0.35),
    "searching": Look(
        replace(BASE, pupil=11), {"width": 30, "height": 30, "pupil": 17}, over="glass"
    ),
    "reading": Look(replace(BASE, top=0.28, y=0.1, pupil=11), blink=True),
    "writing": Look(replace(BASE, top=0.35, y=0.6, pupil=12), speed=16),
    "grooving": Look(replace(BASE, bottom=0.25, pupil=14), bounce=5, shape="note"),
    "asleep": Look(replace(BASE, top=1.0, height=20), speed=3, blink=False),
    "waking": Look(replace(BASE, height=30, pupil=12), speed=7),
    "boot": Look(speed=5, blink=False),
    "goodbye": Look(replace(BASE, top=1.0, height=3, width=30), speed=6, blink=False),
}

# Screens with a picture or text instead of eyes.
SCREENS = frozenset(
    """wifi_error wifi_setup wifi_try press_dial setup_needed error low_battery battery charging
    clock timer alarm level muted words menu power_off updating""".split()
)

# One pixel of the picture is 0.17 mm. A capital of this size is 15 pixels, or 2.5 mm high,
# which can be read from across a table. No text on the eyes is ever smaller.
MIN_TEXT = 22
WIDEST = W - 2


def _font(size: int) -> Any:
    if size not in _fonts:
        _fonts[size] = ImageFont.load_default(size=int(size * S))
    return _fonts[size]


_fonts: dict[int, Any] = {}


def _wide(text: str, size: int = MIN_TEXT) -> float:
    return _font(size).getlength(text)


def _shorten(text: str) -> str:
    """Cut off what does not fit on one line of the smallest text."""
    if _wide(text) <= WIDEST:
        return text
    while text and _wide(text + "…") > WIDEST:
        text = text[:-1]
    return text.rstrip() + "…"


def short_lines(text: str) -> list[str]:
    """Break a text in at most two lines that can be read."""
    lines = [""]
    for word in text.split():
        longer = f"{lines[-1]} {word}".strip()
        if not lines[-1] or _wide(longer) <= WIDEST or len(lines) == 2:
            lines[-1] = longer
        else:
            lines.append(word)
    return [_shorten(line) for line in lines]


def _text(draw: ImageDraw.ImageDraw, text: str, y: float, size: int) -> None:
    """Centered text that shrinks until it fits, but never below ``MIN_TEXT``."""
    while size > MIN_TEXT and _wide(text, size) > WIDEST:
        size -= 1
    draw.text((CX, y * S), _shorten(text), font=_font(size), fill=1, anchor="mm")


def _lines(draw: ImageDraw.ImageDraw, text: str, size: int = 34) -> None:
    """One or two centered lines, as big as they fit."""
    lines = short_lines(text)
    if len(lines) == 1:
        _text(draw, lines[0], 32, size)
        return
    size = min(size, 26)
    while size > MIN_TEXT and max(_wide(line, size) for line in lines) > WIDEST:
        size -= 1
    for y, line in zip((18, 46), lines, strict=True):
        _text(draw, line, y, size)


def blank() -> Image.Image:
    return Image.new("1", (W, H), 0)


class Face:
    def __init__(self, seed: int | None = None):
        self._rng = random.Random(seed)
        self.state = "idle"
        self.emotion = "neutral"
        self.resting = "neutral"  # expression at rest, set by the mood
        self.data: dict[str, Any] = {}
        self.loudness = 0.0
        self._since = 0.0
        self._now: float | None = None
        self._poses = [replace(BASE, top=1.0, height=2), replace(BASE, top=1.0, height=2)]
        self._gaze = (0.0, 0.0)
        self._gaze_target = (0.0, 0.0)
        self._next_glance = 0.0
        self._next_blink = 1.5
        self._blink_start = -10.0
        self._next_trick = 12.0
        self._trick: tuple[str, float] | None = None

    def set_state(self, state: str, now: float, **data: Any) -> None:
        if state not in STATES and state not in SCREENS:
            raise ValueError(f"unknown face state: {state}")
        if state != self.state or data != self.data:
            if state != self.state:
                self._since = now
            self._trick = None
            self.state, self.data = state, data

    def set_emotion(self, emotion: str) -> None:
        self.emotion = emotion if emotion in EMOTIONS else "neutral"

    # --- Movement ---

    def _look(self) -> Look:
        if self.state in ("speaking", "idle"):
            emotion = self.emotion if self.state == "speaking" else self.resting
            look = EMOTIONS[emotion]
            if self.state == "idle":
                return replace(look, glance=max(look.glance, 0.6), bounce=0, shape="round")
            return look
        return STATES.get(self.state, STATES["idle"])

    def _move(self, look: Look, now: float, dt: float) -> None:
        step = 1 - math.exp(-look.speed * dt)
        for side in (0, 1):
            target = replace(look.pose, **look.right) if side else look.pose
            current = self._poses[side]
            values = {
                item.name: getattr(current, item.name)
                + (getattr(target, item.name) - getattr(current, item.name)) * step
                for item in fields(Pose)
            }
            self._poses[side] = Pose(**values)

        if look.glance and now >= self._next_glance:
            # Eyes rest most of the time near the middle and jump, they do not glide.
            reach = look.glance * self._rng.choice((0.0, 0.3, 0.7))
            self._gaze_target = (
                self._rng.uniform(-reach, reach),
                self._rng.uniform(-reach, reach) * 0.6,
            )
            self._next_glance = now + self._rng.uniform(0.8, 3.5)
        elif not look.glance:
            self._gaze_target = (0.0, 0.0)
        jump = 1 - math.exp(-30 * dt)
        self._gaze = (
            self._gaze[0] + (self._gaze_target[0] - self._gaze[0]) * jump,
            self._gaze[1] + (self._gaze_target[1] - self._gaze[1]) * jump,
        )

    def _blink(self, look: Look, now: float) -> float:
        """How far a blink closes the eyes right now."""
        if look.blink and now >= self._next_blink:
            self._blink_start = now
            again = 0.3 if self._rng.random() < 0.15 else self._rng.uniform(2.0, 6.0)
            self._next_blink = now + again
        age = now - self._blink_start
        if not 0 <= age < 0.2:
            return 0.0
        return age / 0.07 if age < 0.07 else 1 - (age - 0.07) / 0.13

    def _idle_trick(self, now: float) -> str:
        """Every now and then do something small, so resting does not look frozen."""
        if self.state != "idle":
            self._next_trick = max(self._next_trick, now + 8)
            return ""
        if self._trick and now >= self._trick[1]:
            self._trick = None
            self._next_trick = now + self._rng.uniform(10, 30)
        if self._trick is None and now >= self._next_trick:
            names = ["wink", "look_around", "squint", "twitch", "fly", "roll", "sneeze"]
            if self.resting == "sleepy":
                names += ["yawn", "yawn"]
            name = self._rng.choice(names)
            seconds = {
                "wink": 0.35,
                "look_around": 2.4,
                "twitch": 0.5,
                "fly": 3.6,
                "roll": 1.2,
                "sneeze": 1.0,
            }.get(name, 1.6)
            self._trick = (name, now + seconds)
        return self._trick[0] if self._trick else ""

    # --- Pictures ---

    def frame(self, now: float) -> tuple[Image.Image, Image.Image]:
        """Return the pictures for the left and right display."""
        dt = 0.05 if self._now is None else min(max(now - self._now, 0.0), 0.25)
        self._now = now
        age = now - self._since
        look = self._look()
        self._move(look, now, dt)
        if self.state in SCREENS:
            return self._screen(age)

        closed = self._blink(look, now)
        trick = self._idle_trick(now)
        left_ends = (self._trick[1] - now) if self._trick else 0.0
        fly = (math.sin(left_ends * 2.3), math.sin(left_ends * 5.1) * 0.8)
        pictures = []
        for side in (0, 1):
            pose = self._poses[side]
            breath = math.sin(now * 2 * math.pi / 4.5)
            height = pose.height + breath * 0.8
            y_shift = breath * 0.7
            x, y, lid = pose.x + self._gaze[0], pose.y + self._gaze[1], max(pose.top, closed)
            if self.state == "speaking":
                height += min(self.loudness / 2500, 1.0) * 3.5
            if look.bounce:
                y_shift += abs(math.sin(now * 7)) * -look.bounce
            if trick == "wink" and side == 1:
                lid = 1.0
            elif trick == "look_around":
                x = math.sin(left_ends * 2.6) * 0.9
            elif trick == "squint":
                lid, height = max(lid, 0.4), height - 3
            elif trick == "twitch" and side == int(left_ends * 10) % 2:
                y_shift -= 3
            elif trick == "yawn":
                lid = max(lid, 0.9)
            elif trick == "fly":
                x, y = fly[0] * 1.6 - (0.5 if side else -0.5), fly[1]
            elif trick == "roll":
                angle = left_ends / 1.2 * 2 * math.pi
                x, y = math.sin(angle) * 0.9, -abs(math.cos(angle / 2)) * 0.9
            elif trick == "sneeze":
                # Slowly closing, and then one big shake.
                lid = max(lid, min((1.0 - left_ends) * 1.6, 1.0) if left_ends > 0.3 else 0.0)
                y_shift += 6 if 0.2 < left_ends <= 0.35 else 0
            if self.state == "searching":
                x, y = math.sin(age * 2.1) * 0.9, math.sin(age * 1.3) * 0.35
            elif self.state == "reading":
                x, y = age * 1.1 % 2 - 1, 0.1 + (int(age * 0.55) % 3) * 0.3
            elif self.state == "writing":
                x, y = age * 0.8 % 1.6 - 0.8 + math.sin(age * 23) * 0.12, 0.6
            elif look.shape == "spiral":
                x, y = math.cos(age * 5) * 0.3, math.sin(age * 5) * 0.3
            moved = replace(pose, height=height, x=x, y=y, top=lid)
            if look.over in ("joy", "shades"):
                pictures.append(self._over(look.over, side, age, y_shift))
                continue
            pictures.append(self._eye(moved, side, look.shape, y_shift, age))
            self._extra(pictures[-1], look.over, trick, side, age, fly)
        if self.state == "asleep":
            self._zzz(pictures[1], age)
        elif self.state == "thinking":
            self._dots(pictures[1], age)
        return pictures[0], pictures[1]

    def _eye(
        self, pose: Pose, side: int, shape: str, y_shift: float, age: float = 0.0
    ) -> Image.Image:
        image = blank()
        draw = ImageDraw.Draw(image)
        cy = CY + y_shift * S
        half_w, half_h = pose.width * S, max(pose.height, 1.0) * S
        lid = min(max(pose.top, 0.0), 1.0)
        if lid > 0.93 or half_h < 3:
            # Closed: a gentle curve reads as asleep, a straight line as switched off.
            box = [CX - half_w * 0.8, cy - 8 * S, CX + half_w * 0.8, cy + 6 * S]
            draw.arc(box, 20, 160, fill=1, width=max(int(3 * S), 1))
            return image
        box = [CX - half_w, cy - half_h, CX + half_w, cy + half_h]
        draw.rounded_rectangle(box, radius=min(half_w, half_h) * 0.85, fill=1)

        reach_x = max(half_w - pose.pupil * S - 3, 0)
        reach_y = max(half_h - pose.pupil * S - 3, 0)
        px = CX + min(max(pose.x, -1), 1) * reach_x
        py = cy + min(max(pose.y, -1), 1) * reach_y
        self._pupil(draw, px, py, pose.pupil * S, shape, age)

        if lid > 0.01 or abs(pose.tilt) > 0.02:
            edge = cy - half_h + lid * 2 * half_h
            slope = pose.tilt * half_h * 0.8 * (1 if side == 0 else -1)
            left, right = CX - half_w - 2, CX + half_w + 2
            draw.polygon(
                [(left, -H), (right, -H), (right, edge + slope), (left, edge - slope)], fill=0
            )
        if pose.bottom > 0.02:
            rise = pose.bottom * 2 * half_h
            bottom = cy + half_h
            draw.ellipse(
                [CX - half_w * 1.35, bottom - rise, CX + half_w * 1.35, bottom + rise * 1.6], fill=0
            )
        return image

    @staticmethod
    def _pupil(
        draw: ImageDraw.ImageDraw, x: float, y: float, radius: float, shape: str, age: float = 0.0
    ) -> None:
        if shape == "spiral":
            points = []
            for number in range(34):
                angle, length = number * 0.45 - age * 6, number / 33 * radius * 1.5
                points.append((x + math.cos(angle) * length, y + math.sin(angle) * length))
            draw.line(points, fill=0, width=4)
            return
        if shape == "note":
            r = radius * 0.42
            for side in (-1, 1):
                cx, cy = x + side * radius * 0.55, y + radius * 0.6
                draw.ellipse([cx - r * 1.2, cy - r, cx + r * 1.2, cy + r], fill=0)
                draw.line([cx + r, cy, cx + r, y - radius * 0.8], fill=0, width=3)
            left, right = x - radius * 0.55 + r - 1, x + radius * 0.55 + r + 1
            draw.line([left, y - radius * 0.8, right, y - radius * 0.8], fill=0, width=5)
            return
        if shape == "heart":
            r = radius * 0.55
            draw.ellipse([x - 2 * r, y - 1.5 * r, x + 0.1 * r, y + 0.5 * r], fill=0)
            draw.ellipse([x - 0.1 * r, y - 1.5 * r, x + 2 * r, y + 0.5 * r], fill=0)
            draw.polygon([(x - 1.9 * r, y), (x + 1.9 * r, y), (x, y + 2 * r)], fill=0)
            return
        if shape == "star":
            points = []
            for corner in range(10):
                length = radius * (1.1 if corner % 2 == 0 else 0.5)
                angle = math.pi * corner / 5 - math.pi / 2
                points.append((x + length * math.cos(angle), y + length * math.sin(angle)))
            draw.polygon(points, fill=0)
            return
        draw.ellipse([x - radius, y - radius, x + radius, y + radius], fill=0)
        shine = radius * 0.33
        sx, sy = x - radius * 0.35, y - radius * 0.4
        draw.ellipse([sx - shine, sy - shine, sx + shine, sy + shine], fill=1)

    @staticmethod
    def _over(kind: str, side: int, age: float, y_shift: float) -> Image.Image:
        """Faces without an eyeball: squeezed shut from laughing, or behind sunglasses."""
        image = blank()
        draw = ImageDraw.Draw(image)
        if kind == "joy":
            y = CY + 10 + y_shift
            draw.line([(CX - 25, y), (CX, y - 24), (CX + 25, y)], fill=1, width=7, joint="curve")
            if side == 1 and age % 1.4 < 0.9:  # a tear of laughter
                x, y = CX + 36, 26 + age % 1.4 * 26
                draw.ellipse([x - 4, y, x + 4, y + 8], fill=1)
                draw.polygon([(x - 3, y + 3), (x + 3, y + 3), (x, y - 5)], fill=1)
            return image
        down = max(0.0, 1 - age * 2.2) * -44  # the glasses slide down over the eyes
        inner = (0, 26) if side == 1 else (102, 128)
        draw.rectangle([inner[0], 16 + down, inner[1], 22 + down], fill=1)
        draw.rounded_rectangle([20, 12 + down, 108, 52 + down], 14, fill=1)
        draw.rectangle([20, 12 + down, 108, 22 + down], fill=1)
        draw.rounded_rectangle([25, 17 + down, 103, 47 + down], 11, fill=0)
        shine = 34 + max(age % 4 - 0.6, 0) * 90
        for offset in (0, 12):
            x = shine + offset
            if x < 92:
                draw.line([x, 42 + down, x + 12, 22 + down], fill=1, width=4)
        return image

    @staticmethod
    def _extra(
        image: Image.Image, over: str, trick: str, side: int, age: float, fly: tuple[float, float]
    ) -> None:
        draw = ImageDraw.Draw(image)
        if over == "glass" and side == 1:
            draw.ellipse([CX - 32, CY - 32, CX + 32, CY + 32], outline=1, width=3)
            draw.line([CX + 23, CY + 22, CX + 44, 62], fill=1, width=7)
        elif over == "blush":
            for number in range(3):
                x = CX - 12 + number * 12
                draw.line([x - 3, 63, x + 3, 57], fill=1, width=2)
        if trick == "fly":  # it sits between the eyes, so each one sees half of its flight
            x, y = (CX + fly[0] * 90) - (64 if side else -64), 20 + fly[1] * 16
            wing = 3 if int(age * 24) % 2 else 1
            draw.ellipse([x - 5, y - 4, x + 5, y + 4], fill=0)
            draw.ellipse([x - 3, y - 2, x + 3, y + 2], fill=1)
            draw.line([x, y, x - 4, y - 2 - wing], fill=1, width=1)
            draw.line([x, y, x + 4, y - 2 - wing], fill=1, width=1)

    @staticmethod
    def _zzz(image: Image.Image, age: float) -> None:
        draw = ImageDraw.Draw(image)
        for number in range(int(age * 0.8) % 4):
            x, y = CX + (22 + number * 10) * S, (20 - number * 7) * S
            draw.text((x, y), "z", font=_font(10 + number * 3), fill=1, anchor="mm")

    @staticmethod
    def _dots(image: Image.Image, age: float) -> None:
        draw = ImageDraw.Draw(image)
        for number in range(3):
            y = 58 - 4 * max(math.sin(age * 5 - number * 0.8), 0)
            x = CX + (number * 9 - 9 + 44) * 1.0
            draw.ellipse([x - 2, y * S - 2, x + 2, y * S + 2], fill=1)

    # --- Screens ---

    def _screen(self, age: float) -> tuple[Image.Image, Image.Image]:
        left, right = blank(), blank()
        getattr(self, f"_draw_{self.state}")(ImageDraw.Draw(left), ImageDraw.Draw(right), age)
        return left, right

    def _draw_error(self, left: Any, right: Any, age: float) -> None:
        size = 17 * S
        for draw in (left, right):
            draw.line([CX - size, CY - size, CX + size, CY + size], fill=1, width=int(5 * S))
            draw.line([CX - size, CY + size, CX + size, CY - size], fill=1, width=int(5 * S))

    def _draw_wifi_error(self, left: Any, right: Any, age: float) -> None:
        self._wifi(left, crossed=True)
        _lines(right, str(self.data.get("text") or "no internet"))

    def _draw_wifi_try(self, left: Any, right: Any, age: float) -> None:
        """The sign fills up from below, over and over."""
        self._wifi(left, arcs=int(age * 2.5) % 4)
        _lines(right, "trying…")

    def _draw_press_dial(self, left: Any, right: Any, age: float) -> None:
        """The dial from the side, and an arrow that pushes it down."""
        down = max(math.sin(age * 5), 0.0) * 5
        left.rounded_rectangle(
            [38 * S, (38 + down) * S, 90 * S, 60 * S], 5 * S, outline=1, width=int(4 * S)
        )
        left.line([28 * S, 61 * S, 100 * S, 61 * S], fill=1, width=int(4 * S))
        left.line([CX, (3 + down) * S, CX, (20 + down) * S], fill=1, width=int(6 * S))
        tip = [(52, 18 + down), (76, 18 + down), (64, 32 + down)]
        left.polygon([(x * S, y * S) for x, y in tip], fill=1)
        _lines(right, "Press my dial")

    @staticmethod
    def _wifi(draw: Any, crossed: bool = False, arcs: int = 3) -> None:
        for radius in (12, 22, 32)[:arcs]:
            box = [CX - radius * S, (46 - radius) * S, CX + radius * S, (46 + radius) * S]
            draw.arc(box, 225, 315, fill=1, width=int(4 * S))
        draw.ellipse([CX - 3 * S, 43 * S, CX + 3 * S, 49 * S], fill=1)
        if crossed:
            draw.line([CX - 26 * S, 54 * S, CX + 26 * S, 8 * S], fill=0, width=int(9 * S))
            draw.line([CX - 26 * S, 54 * S, CX + 26 * S, 8 * S], fill=1, width=int(4 * S))

    def _draw_wifi_setup(self, left: Any, right: Any, age: float) -> None:
        """The phone finds the network by itself and opens the page by itself."""
        password = str(self.data.get("password") or "")
        if password and age % 8 >= 4:
            _lines(left, "Password")
            half = (len(password) + 1) // 2
            _lines(right, password if half < 5 else f"{password[:half]} {password[half:]}")
            return
        _lines(left, "Join WiFi")
        _lines(right, str(self.data.get("ssid", "")))

    def _draw_words(self, left: Any, right: Any, age: float) -> None:
        """A code or a short address, half on each eye."""
        _text(left, str(self.data.get("left", "")), 32, 46)
        _text(right, str(self.data.get("right", "")), 32, 46)

    def _draw_menu(self, left: Any, right: Any, age: float) -> None:
        """What is chosen, and next to it its value or the place in the menu."""
        _lines(left, str(self.data.get("left", "")))
        if self.data.get("right"):
            _lines(right, str(self.data["right"]))
            return
        count, at = int(self.data.get("count", 1)), int(self.data.get("at", 0))
        for number in range(count):
            x, radius = CX + (number - (count - 1) / 2) * 17, 6 if number == at else 2
            right.ellipse(
                [(x - radius) * S, (32 - radius) * S, (x + radius) * S, (32 + radius) * S], fill=1
            )

    def _draw_setup_needed(self, left: Any, right: Any, age: float) -> None:
        self._key(left)
        _lines(right, "No AI yet")

    @staticmethod
    def _key(draw: Any) -> None:
        draw.ellipse([22 * S, 18 * S, 50 * S, 46 * S], outline=1, width=int(5 * S))
        draw.line([50 * S, 32 * S, 100 * S, 32 * S], fill=1, width=int(5 * S))
        for x in (82, 96):
            draw.line([x * S, 32 * S, x * S, 45 * S], fill=1, width=int(5 * S))

    @staticmethod
    def _battery(draw: Any, percent: float, *, bolt: bool = False) -> None:
        draw.rounded_rectangle([20 * S, 14 * S, 100 * S, 50 * S], 6 * S, outline=1, width=3)
        draw.rectangle([101 * S, 25 * S, 107 * S, 39 * S], fill=1)
        width = 68 * min(max(percent, 0), 100) / 100
        if width >= 1:
            draw.rectangle([26 * S, 20 * S, (26 + width) * S, 44 * S], fill=1)
        if bolt:
            shape = [(66, 16), (50, 35), (60, 35), (54, 49), (72, 28), (61, 28)]
            points = [(x * S, y * S) for x, y in shape]
            draw.polygon(points, fill=1, outline=0)
            draw.line([*points, points[0]], fill=0, width=2)

    def _draw_battery(self, left: Any, right: Any, age: float) -> None:
        percent = float(self.data.get("percent", 0))
        self._battery(left, percent * min(age / 0.6, 1), bolt=bool(self.data.get("charging")))
        _text(right, f"{percent:.0f}%", 32, 40)

    def _draw_charging(self, left: Any, right: Any, age: float) -> None:
        percent = float(self.data.get("percent", 0))
        # The bar keeps filling up from the real level, like a phone.
        self._battery(left, percent + (100 - percent) * (age * 0.6 % 1), bolt=True)
        _text(right, f"{percent:.0f}%", 32, 40)

    def _draw_low_battery(self, left: Any, right: Any, age: float) -> None:
        percent = self.data.get("percent")
        if age % 1.2 < 0.8:
            self._battery(left, max(float(percent or 0), 8))
        else:
            self._battery(left, 0)
        _text(right, "hungry!" if percent is None else f"{percent:.0f}%", 32, 34)

    def _draw_clock(self, left: Any, right: Any, age: float) -> None:
        hours, _, minutes = str(self.data.get("text", "")).partition(":")
        # Every minute at another height, so that no digit burns into the screen.
        y = 32 + (int(minutes or 0) * 5 % 11 - 5)
        _text(left, hours, y, 54)
        _text(right, minutes, y, 54)

    def _draw_timer(self, left: Any, right: Any, age: float) -> None:
        seconds = max(int(math.ceil(float(self.data.get("seconds", 0)) - age)), 0)
        self._hourglass(left, age)
        if seconds >= 3600:
            _text(right, f"{seconds // 3600}h{seconds % 3600 // 60:02d}", 32, 40)
        else:
            _text(right, f"{seconds // 60}:{seconds % 60:02d}", 32, 44)

    @staticmethod
    def _hourglass(draw: Any, age: float) -> None:
        for y in (6, 56):
            draw.line([44 * S, y * S, 84 * S, y * S], fill=1, width=int(4 * S))
        draw.polygon([(48 * S, 9 * S), (80 * S, 9 * S), (64 * S, 32 * S)], outline=1)
        draw.polygon([(48 * S, 54 * S), (80 * S, 54 * S), (64 * S, 32 * S)], outline=1)
        done = age * 0.25 % 1
        top = 12 + 16 * done
        half = 13 * (1 - done)
        draw.polygon(
            [((64 - half) * S, top * S), ((64 + half) * S, top * S), (64 * S, 31 * S)], fill=1
        )
        half = 14 * done
        draw.polygon(
            [((64 - half) * S, 53 * S), ((64 + half) * S, 53 * S), (64 * S, (53 - 16 * done) * S)],
            fill=1,
        )
        draw.line([64 * S, 32 * S, 64 * S, 53 * S], fill=1)

    def _draw_alarm(self, left: Any, right: Any, age: float) -> None:
        swing = math.sin(age * 18) * 6
        x = CX + swing
        left.pieslice([x - 20 * S, 8 * S, x + 20 * S, 52 * S], 180, 360, fill=1)
        left.rectangle([x - 20 * S, 29 * S, x + 20 * S, 44 * S], fill=1)
        left.rectangle([x - 26 * S, 44 * S, x + 26 * S, 49 * S], fill=1)
        left.ellipse([x - 5 * S - swing, 50 * S, x + 5 * S - swing, 60 * S], fill=1)
        if age % 0.8 < 0.55:
            _lines(right, str(self.data.get("label") or "Time's up!"))

    def _draw_level(self, left: Any, right: Any, age: float) -> None:
        percent = int(self.data.get("percent", 0))
        for number in range(8):
            height = 6 + number * 6
            box = [(12 + number * 13) * S, (58 - height) * S, (21 + number * 13) * S, 58 * S]
            lit = percent > number * 12.5
            left.rectangle(box, fill=1 if lit else 0, outline=1)
        _text(right, f"{percent}%", 32, 40)

    def _draw_muted(self, left: Any, right: Any, age: float) -> None:
        for draw in (left, right):
            draw.polygon([(36, 24), (50, 24), (68, 10), (68, 54), (50, 40), (36, 40)], fill=1)
            draw.line([78, 22, 96, 42], fill=1, width=4)
            draw.line([78, 42, 96, 22], fill=1, width=4)

    def _draw_power_off(self, left: Any, right: Any, age: float) -> None:
        for draw in (left, right):
            draw.arc([40 * S, 10 * S, 88 * S, 58 * S], -50, 230, fill=1, width=int(5 * S))
            draw.line([CX, 5 * S, CX, 30 * S], fill=1, width=int(5 * S))
        seconds = self.data.get("seconds")
        if seconds is not None:
            right.rectangle([0, 0, W, H], fill=0)
            _text(right, str(max(int(math.ceil(float(seconds))), 0)), 32, 54)

    def _draw_updating(self, left: Any, right: Any, age: float) -> None:
        turn = age * 200
        for draw in (left, right):
            draw.arc([40 * S, 8 * S, 88 * S, 56 * S], turn, turn + 270, fill=1, width=int(6 * S))
