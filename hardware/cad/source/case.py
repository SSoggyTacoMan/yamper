"""Yamper V1: the printed parts.

Two big pieces and six small ones, all held by the same M3 x 8 screw:

- body: face, walls, eyes, mouth, button. Printed on its face, without supports.
- back: back panel with a tray for the Pi, battery and amplifier. It slides out as one
  drawer, so everything can be reached without touching the face.
- eye clamp, speaker clamp, mic clamp, amp clamp: press the parts against foam tape.
- keeper: closes the front of the tray.
- knob: goes on the shaft of the dial, without a screw.
"""

from __future__ import annotations

from math import sqrt

from build123d import (
    Align,
    Axis,
    Box,
    Circle,
    Cone,
    Cylinder,
    FontStyle,
    Part,
    Plane,
    Polygon,
    Pos,
    Rectangle,
    RectangleRounded,
    Rot,
    SlotOverall,
    Text,
    chamfer,
    extrude,
    fillet,
)
from parts import (
    AMP_L,
    AMP_T,
    AMP_W,
    AMP_X,
    AMP_Z,
    BOARD_L,
    BOARD_W,
    BUTTON_Y,
    DIAL_X,
    DIAL_Y,
    EYE_X,
    EYE_Z,
    FACE,
    GLASS_ABOVE,
    GLASS_H,
    GLASS_W,
    MIC_D,
    MIC_T,
    MIC_X,
    MIC_Z,
    MOUTH_Z,
    OLED_H,
    OLED_PINS_TO_PICTURE,
    OLED_W,
    SHAFT,
    SHAFT_D,
    SHAFT_FLAT,
    SPEAKER,
    STACK_Y,
    STACK_Z,
    THREAD,
    box,
    rod,
)

W, H, D = 94.0, 90.0, 53.0
WALL = 2.6
RADIUS = 14.0
PANEL = 3.0
RIM = D - PANEL  # where the back panel starts
FIT = 0.3  # space around a part that has to slide in

SCREW = 2.5  # hole that an M3 self-tapping screw bites into
CLEAR = 3.4  # hole that an M3 screw falls through
HEAD = 6.4  # room for its head
BOSS = 7.0
SCREW_LENGTH = 8.0

WINDOW = (31.6, 16.8)
WINDOW_RADIUS = 1.2
EYE_CLAMP_Y = FACE + 3.6  # OLED of at most 3.2 mm plus squeezed foam
SPEAKER_CLAMP_Y = FACE + SPEAKER[2] + 0.5  # 6.2 to 6.5 mm plus squeezed foam
MIC_CLAMP_Y = FACE + 2.0 + MIC_T - 0.2

COLUMN_X, COLUMN_LOW, COLUMN_HIGH = W / 2 - WALL - 3.8, WALL + 3.8, H - WALL - 3.8
# Leave the sides of both boards free. Upper ears pass inside the dial well.
EYE_TOP = EYE_Z + OLED_PINS_TO_PICTURE
EYE_BOTTOM = EYE_TOP - OLED_H
EYE_SCREWS = tuple(
    (side * x, z)
    for side in (-1, 1)
    for x, z in ((EYE_X - 11.5, EYE_TOP + 5), (EYE_X + 3.5, EYE_BOTTOM - 5))
)
SPEAKER_SCREWS = ((-22.5, 19.0), (22.5, 19.0))
MIC_SCREW = (MIC_X, MIC_Z - 12.6)
KEEPER_SCREWS = ((-32.2, 12.0), (32.2, 12.0))
AMP_SCREW = (AMP_X + AMP_W / 2 + 5.4, AMP_Z - 0.2)

# The dial stands in a well, so that its nut and most of the knob are inside the case. The
# nut is wider than the part that you see, so the knob has a rim just under the surface that
# covers it.
KNOB_D, KNOB_TOP = 10.0, H + 3.5
RIM_D, RIM_TOP = 13.2, H - 0.6
WELL_D, WELL_WALL, WELL_FLOOR = 14.4, 1.6, 2.2
DIAL_PANEL = KNOB_TOP - 1.2 - SHAFT  # inner side of the floor, where the encoder is pressed
KNOB_LOW = DIAL_PANEL + THREAD + 1.0  # half a millimetre more than a press needs

FRONT = Plane.XZ  # sketch x is X, sketch y is Z, extruding goes towards -Y


def slab(sketch, y) -> Part:
    """Extrude a sketch drawn in X and Z from y[0] to y[1]."""
    return Pos(0, y[1], 0) * extrude(FRONT * sketch, y[1] - y[0])


def outline(inset: float = 0.0):
    return Pos(0, H / 2) * RectangleRounded(W - 2 * inset, H - 2 * inset, max(RADIUS - inset, 0.5))


def pill(x: float, z: float, width: float, height: float):
    if height <= width + 0.05:
        return Pos(x, z) * Circle(width / 2)
    return Pos(x, z) * Rot(0, 0, 90) * SlotOverall(height, width)


def mouth():
    """A smile made of nine slots."""
    slots = None
    for index in range(-4, 5):
        x = index * 3.5
        height = 15.5 * sqrt(1 - (x / 16.5) ** 2)
        slot = pill(x, MOUTH_Z - 1.5 + 4.0 * (x / 14) ** 2, 1.9, height)
        slots = slot if slots is None else slots + slot
    return slots


def body(*, breakout=False) -> Part:
    shell = slab(outline(), (0, RIM))
    shell = chamfer(shell.faces().sort_by(Axis.Y)[0].edges(), 3.0)
    part = shell - slab(outline(WALL), (FACE, RIM + 1))

    # The screws of the back panel bite into four columns in the corners.
    inside = slab(outline(WALL - 0.01), (FACE - 0.01, RIM))
    for x in (-COLUMN_X, COLUMN_X):
        for z in (COLUMN_LOW, COLUMN_HIGH):
            side, end = (1 if x > 0 else -1), (1 if z > H / 2 else -1)
            corner = rod(7.6, (FACE, RIM), x, z)
            corner += box(
                sorted((x, x + side * 12)), (FACE, RIM), sorted((z - end * 3.8, z + end * 12))
            )
            corner += box(
                sorted((x - side * 3.8, x + side * 12)), (FACE, RIM), sorted((z, z + end * 12))
            )
            part += corner & inside
            part -= rod(SCREW, (RIM - 12, RIM + 1), x, z)

    for side in (-1, 1):
        part = _eye(part, side * EYE_X)
    for x, z in EYE_SCREWS:
        part += rod(BOSS, (FACE - 0.01, EYE_CLAMP_Y), x, z)
        part -= rod(SCREW, (1.4, EYE_CLAMP_Y + 1), x, z)

    # Mouth and speaker.
    w, h, _ = SPEAKER
    rim_w, rim_h = w + 2 * FIT, h + 2 * FIT
    pocket = Pos(0, MOUTH_Z) * (Rectangle(rim_w + 3, rim_h + 3) - Rectangle(rim_w, rim_h))
    pocket -= Pos(0, MOUTH_Z + rim_h / 2) * Rectangle(12, 6)  # for the wire
    # Recess the upper lip and both shoulders under the eye clamp.
    part += slab(pocket, (FACE - 0.01, FACE + 4)) - box(
        (-rim_w, rim_w), (EYE_CLAMP_Y - 0.6, FACE + 4.1), (EYE_BOTTOM - 10, MOUTH_Z + rim_h / 2 + 2)
    )
    for x, z in SPEAKER_SCREWS:
        part += rod(BOSS, (FACE - 0.01, SPEAKER_CLAMP_Y), x, z) - box(
            (-rim_w / 2, rim_w / 2), (0, 20), (0, H)
        )
        part -= rod(SCREW, (FACE + 0.6, SPEAKER_CLAMP_Y + 1), x, z)
    part -= slab(mouth(), (-1, FACE + 0.01))

    if not breakout:
        part = _microphone(part)

    # Button in the top, and four shallow places for rubber feet.
    part -= Pos(0, BUTTON_Y, H - WALL - 1) * extrude(Circle(8.15), WALL + 2)
    if not breakout:
        part = _dial(part)
    for x in (-29, 29):
        for y in (12, RIM - 9):
            part -= Pos(x, y, -0.01) * extrude(Circle(4.3), 0.7)
    return part


def _dial(part: Part) -> Part:
    at = Pos(DIAL_X, DIAL_Y, 0)
    # A block around the well. Its front slopes down from the top, so it needs no support.
    out = WELL_D / 2 + WELL_WALL
    depth = H - WALL - DIAL_PANEL
    side = Plane.YZ * Polygon(
        (DIAL_Y - out - depth, H - 1),
        (DIAL_Y - out - depth, H - WALL),
        (DIAL_Y - out, DIAL_PANEL),
        (DIAL_Y + out, DIAL_PANEL),
        (DIAL_Y + out, H - 1),
        align=None,
    )
    part += Pos(DIAL_X - out, 0, 0) * extrude(side, 2 * out)
    part -= at * Pos(0, 0, DIAL_PANEL + WELL_FLOOR) * extrude(Circle(WELL_D / 2), 20)
    part -= at * Pos(0, 0, DIAL_PANEL - 1) * extrude(Circle(3.65), 9)
    return part - at * Pos(0, 0, H - 0.4) * Cone(WELL_D / 2, WELL_D / 2 + 0.8, 0.81)


def knob(shaft=SHAFT, thread=THREAD, play=0.05) -> Part:
    at = Pos(DIAL_X, DIAL_Y, 0)
    low = DIAL_PANEL + thread + 1
    top = DIAL_PANEL + shaft + 1.2
    part = at * Pos(0, 0, low) * extrude(Circle(KNOB_D / 2), top - low)
    part = chamfer(part.faces().sort_by(Axis.Z)[-1].edges(), 0.7)
    for index in range(16):
        groove = Rot(0, 0, 22.5 * index) * Pos(KNOB_D / 2 + 0.45, 0) * Circle(0.8)
        part -= at * Pos(0, 0, RIM_TOP) * extrude(groove, top - RIM_TOP + 1)
    part += at * Pos(0, 0, low) * extrude(Circle(RIM_D / 2), RIM_TOP - low)
    # Round where the shaft is round, and D-shaped where it has its flat side.
    flat_from = DIAL_PANEL + shaft - SHAFT_FLAT
    bore = Circle(SHAFT_D / 2 + play + 0.05)
    part -= at * Pos(0, 0, low - 1) * extrude(bore, flat_from - low + 1.2)
    grip = Circle(SHAFT_D / 2 + play) - Pos(1.5 + play + 5, 0) * Rectangle(10, 10)
    return part - at * Pos(0, 0, flat_from) * extrude(grip, SHAFT_FLAT + 0.2)


def _eye(part: Part, x: float) -> Part:
    # Only the glass enters this shallow seat. Both PCB sizes overhang the rails.
    # Gaps clear the solder joints at the top and the folded ribbon at the bottom.
    top = EYE_Z + GLASS_ABOVE
    w, h = GLASS_W + 2 * FIT, GLASS_H + 2 * FIT
    frame = Pos(x, top - GLASS_H / 2) * (Rectangle(w + 3, h + 3) - Rectangle(w, h))
    frame -= Pos(x, top) * Rectangle(16, 8)
    frame -= Pos(x, top - GLASS_H) * Rectangle(18, 8)
    part += slab(frame, (FACE - 0.01, FACE + 1.0))
    # Solder joints of the pins stick out on the glass side.
    part -= box((x - 6.5, x + 6.5), (FACE - 0.8, FACE + 0.01), (EYE_TOP - 3.6, EYE_TOP + 0.5))
    # The window follows the picture. It opens up to the outside like an eye socket.
    window = slab(Pos(x, EYE_Z) * RectangleRounded(*WINDOW, WINDOW_RADIUS), (-1, FACE + 0.01))
    socket = extrude(
        FRONT * Pos(x, EYE_Z) * RectangleRounded(*WINDOW, WINDOW_RADIUS), 2.4, taper=-45
    )
    return part - window - Pos(0, 2.4, 0) * socket


def _microphone(part: Part) -> Part:
    seat = FACE + 1.5  # plus 1 mm of foam, squeezed to half
    ring = Pos(MIC_X, MIC_Z) * (Circle(MIC_D / 2 + FIT + 1.5) - Circle(MIC_D / 2 + FIT))
    ring -= Pos(MIC_X, MIC_Z - 8) * Rectangle(6, 8)
    part += slab(ring, (FACE - 0.01, FACE + 3.2))
    funnel = pill(MIC_X, MIC_Z, 5.0, 7.6)
    part += slab(funnel, (FACE - 0.01, seat))
    for z in (MIC_Z - 6.4, MIC_Z + 6.4):
        part += box((MIC_X - 2, MIC_X + 2), (FACE - 0.01, FACE + 2), (z - 0.6, z + 0.6))
    part -= slab(pill(MIC_X, MIC_Z, 3.0, 5.6), (FACE - 1.2, seat + 0.01))
    for z in (-1.9, 0, 1.9):
        part -= rod(1.3, (-1, FACE), MIC_X, MIC_Z + z)
    x, z = MIC_SCREW
    part += rod(BOSS, (FACE - 0.01, MIC_CLAMP_Y), x, z)
    part -= rod(SCREW, (1.4, MIC_CLAMP_Y + 1), x, z)
    return part


# --- The drawer ---

TRAY_IN = BOARD_L / 2 + FIT
TRAY_OUT = TRAY_IN + 2.6
SHELF = (WALL + 0.4, WALL + 2.8)
TRAY_FRONT = STACK_Y - 0.1  # the keeper touches this plane, just in front of the boards
USB_X, USB_Z = BOARD_L / 2 - 53.0, STACK_Z + 1.66
POWER_X, POWER_Z = BOARD_L / 2 - 10.55, STACK_Z + 2.0


def back() -> Part:
    panel = slab(outline(), (RIM, D))
    panel = chamfer(panel.faces().sort_by(Axis.Y)[-1].edges(), 1.6)
    part = panel
    for x in (-COLUMN_X, COLUMN_X):
        for z in (COLUMN_LOW, COLUMN_HIGH):
            part -= rod(CLEAR, (RIM - 1, D + 1), x, z)
            # A cone instead of a step: the head sinks in and it prints without support.
            cone = Rot(-90, 0, 0) * Cone(CLEAR / 2, HEAD / 2, 1.5)
            part -= Pos(x, D - 0.75 + 0.01, z) * cone

    # Edges that guide the panel into the body.
    inner_w, inner_h = W / 2 - WALL - FIT, H - WALL - FIT
    part += box((-25, -12.5), (RIM - 3, RIM + 0.01), (inner_h - 1.6, inner_h))
    for side in (-1, 1):
        part += box(
            sorted((side * inner_w, side * (inner_w - 1.6))), (RIM - 3, RIM + 0.01), (32, 68)
        )

    part = _tray(part)
    part = _power_side(part)
    part = _amplifier(part)

    # Warm air leaves at the top and cool air enters next to the battery.
    for x in range(-2, 39, 5):
        height = 26 if x < 34 else 20
        part -= slab(pill(x, 60, 2.2, height), (RIM - 5, D + 1))
    name = Plane((AMP_X, D - 0.4, AMP_Z), x_dir=(-1, 0, 0), z_dir=(0, 1, 0)) * Text(
        "yamper", font_size=9, font_style=FontStyle.BOLD
    )
    part -= extrude(name, 1)
    for x in range(-12, 13, 6):
        part -= slab(Pos(x, 10) * SlotOverall(4.6, 2.2), (RIM - 1, D + 1))
    return part


def _tray(part: Part) -> Part:
    length = (TRAY_FRONT, RIM + 0.01)
    part += box((-TRAY_OUT, TRAY_OUT), length, SHELF)
    under, over = STACK_Z + 3.0, STACK_Z + 4.0  # the PiSugar circuit board
    for side in (-1, 1):

        def span(a: float, b: float, side: int = side):
            return sorted((side * a, side * b))

        part += box(span(TRAY_IN, TRAY_OUT), length, (SHELF[0], STACK_Z + 5.2))
        # A narrow lip above the board; between the boards there is only 1.5 mm.
        part += box(span(31.9, TRAY_OUT), (STACK_Y + 8, STACK_Y + 22), (over + 0.2, STACK_Z + 5.2))
        # Ledges below it, with sloping undersides and a gap for the battery wires.
        for low, high in ((0.4, 9.0), (19.0, 30.7)):
            ledge = Polygon(
                (side * TRAY_OUT, STACK_Y + low),
                (side * 30.2, STACK_Y + low),
                (side * 30.2, STACK_Y + high - 2.6),
                (side * TRAY_IN, STACK_Y + high),
                (side * TRAY_OUT, STACK_Y + high),
                align=None,
            )
            part += Pos(0, 0, under - 2.2) * extrude(ledge, 2.1, dir=(0, 0, 1))
    for x, z in KEEPER_SCREWS:
        side = 1 if x > 0 else -1
        boss = box(
            sorted((x - side * 2.9, side * TRAY_OUT)),
            (TRAY_FRONT, TRAY_FRONT + 9),
            (z - 3.5, z + 3.5),
        )
        end = TRAY_FRONT + 8.99  # below it a slope, so the printer needs no support
        slope = Polygon(
            (side * TRAY_OUT, end), (x - side * 2.9, end), (side * TRAY_OUT, end + 6), align=None
        )
        part += boss + extrude(Pos(0, 0, z - 3.5) * slope, 7, dir=(0, 0, 1))
        part -= rod(SCREW, (TRAY_FRONT - 1, TRAY_FRONT + 8), x, z)
    # The board rests against two ribs, and a hook between both boards keeps it down.
    for x in (-28.5, 28.5):
        part += box((x - 1.5, x + 1.5), (RIM - 0.5, RIM + 0.01), (under - 0.4, over))
    part += box((-2.5, 3.5), (RIM - 2.4, RIM + 0.01), (over + 0.15, STACK_Z + 5.3))
    # Cable tie around the wire bundle.
    for z in (15, 20):
        part -= box((TRAY_OUT - 4, TRAY_OUT + 1), (STACK_Y + 11, STACK_Y + 14.5), (z - 1, z + 1))
    return part


def _power_side(part: Part) -> Part:
    # Charging port: the whole plug fits in, so it always clicks home.
    port = Pos(USB_X, USB_Z) * RectangleRounded(13.0, 7.2, 3.0)
    part -= slab(port, (RIM - 0.6, D + 1))
    part -= Pos(0, D - 1.0, 0) * extrude(FRONT * port, -1.01, taper=-45)
    # The unused USB ports of the Pi stick out a little.
    part -= box((-26, -4.8), (RIM - 1, RIM + 1.2), (STACK_Z + 6.7, STACK_Z + 9.9))

    # Power button: a springy tongue cut out of the panel, with a nub that reaches the switch.
    free, root, half = POWER_X - 2.9, TRAY_IN - 1.0, 4.2
    tongue = box((free, root), (RIM - 1, RIM + 1.8), (POWER_Z - half, POWER_Z + half))
    part -= tongue
    gap = 0.6
    for low, high in ((-half - gap, -half), (half, half + gap)):
        part -= box((free - gap, root), (RIM - 1, D + 1), (POWER_Z + low, POWER_Z + high))
    part -= box((free - gap, free), (RIM - 1, D + 1), (POWER_Z - half - gap, POWER_Z + half + gap))
    part += rod(3.6, (STACK_Y + BOARD_W + 0.35, RIM + 1.9), POWER_X, POWER_Z)
    symbol = Circle(2.3) - Circle(1.6) - Pos(0, 2) * Rectangle(2.0, 2.4)
    symbol += Pos(0, 1.7) * Rectangle(0.7, 2.6)
    part -= slab(Pos(POWER_X, POWER_Z) * symbol, (D - 0.4, D + 1))
    # The four charge lights.
    for b in (15.4, 17.3, 19.3, 21.5):
        part -= rod(1.4, (RIM - 1, D + 1), BOARD_L / 2 - b, STACK_Z + 2.7)
    return part


def _amplifier(part: Part) -> Part:
    w, length = AMP_W + 2 * FIT, AMP_L + 2 * FIT
    walls = Pos(AMP_X, AMP_Z) * (Rectangle(w + 3, length + 3) - Rectangle(w, length))
    walls -= Pos(AMP_X, AMP_Z + length / 2) * Rectangle(30, 9)
    walls -= Pos(AMP_X, AMP_Z - length / 2) * Rectangle(13, 6)
    part += slab(walls, (RIM - 2.5 - AMP_T, RIM + 0.01))
    for side in (-1, 1):
        x = AMP_X + side * (w / 2 - 0.6)
        part += box((x - 0.7, x + 0.7), (RIM - 2.5, RIM + 0.01), (AMP_Z - 9, AMP_Z + 5))
    x, z = AMP_SCREW
    boss_top = RIM - 2.5 - AMP_T + 0.2
    part += rod(BOSS, (boss_top, RIM + 0.01), x, z) - box(
        (AMP_X - w / 2, AMP_X + w / 2), (0, D), (0, H)
    )
    part -= rod(SCREW, (boss_top - 1, D - 1.4), x, z)
    return part


# --- Small parts ---


def eye_clamp() -> Part:
    y = (EYE_CLAMP_Y, EYE_CLAMP_Y + 2.4)
    # Side rails carry foam on the bare PCB edges. The lower bridge goes around
    # the ribbon, and the header opening lets the clamp come off over the plugs.
    middle = (EYE_TOP + EYE_BOTTOM) / 2
    sketch = Pos(0, middle) * RectangleRounded(2 * EYE_X + OLED_W, OLED_H - 1, 3)
    for x, z in EYE_SCREWS:
        sketch += Pos(x, z) * Circle(4.3)
        inward = 1 if z < middle else -1
        sketch += Pos(x, z + inward * 4) * Rectangle(8.6, 8)
    for side in (-1, 1):
        x = side * EYE_X
        sketch += Pos(x, EYE_BOTTOM) * RectangleRounded(30, 7, 2)
        sketch -= Pos(x, middle) * RectangleRounded(26, 27, 2)
        sketch -= Pos(x, EYE_TOP) * Rectangle(14, 12)
        sketch -= Pos(x, EYE_BOTTOM + 2) * Rectangle(17, 7)
    part = slab(sketch, y)
    # Thicker around the screws: otherwise an 8 mm screw would reach the face.
    for x, z in EYE_SCREWS:
        part += rod(8.6, (y[0], y[0] + 3.4), x, z)
        part -= rod(CLEAR, (0, 20), x, z)
    return part


def speaker_clamp() -> Part:
    sketch = Pos(0, 19) * RectangleRounded(53, 9, 4.4)
    sketch += Pos(0, 25) * RectangleRounded(22, 21, 3)
    part = slab(sketch, (SPEAKER_CLAMP_Y, SPEAKER_CLAMP_Y + 3))
    for x, z in SPEAKER_SCREWS:
        part -= rod(CLEAR, (0, 20), x, z)
    return part


def mic_clamp() -> Part:
    x, z = MIC_SCREW
    y = MIC_CLAMP_Y
    sketch = Pos(x, z) * Circle(4.3)
    sketch += Pos(x, (z + MIC_Z + 6.6) / 2) * Rectangle(4.2, MIC_Z + 6.6 - z)
    part = slab(sketch, (y, y + 3.6))
    part -= box((x - 5, x + 5), (y - 1, y + 1.4), (MIC_Z - 4.6, MIC_Z + 4.6))  # over the chip
    return part - rod(CLEAR, (0, 20), x, z)


def amp_clamp() -> Part:
    x, z = AMP_SCREW
    y = RIM - 2.5 - AMP_T
    left = AMP_X - AMP_W / 2
    sketch = Pos(x, z) * Circle(4.3)
    sketch += Pos((x + left) / 2, z) * Rectangle(x - left, 5)
    part = slab(sketch, (y - 3.4, y))
    part -= box((left + 1.6, AMP_X + AMP_W / 2 - 1.6), (y - 1.5, y + 1), (z - 5, z + 5))
    return part - rod(CLEAR, (0, D), x, z)


def keeper() -> Part:
    y = (TRAY_FRONT - 3.2, TRAY_FRONT)
    low, high = 8.4, STACK_Z + 6.8
    sketch = Pos(0, (low + high) / 2) * RectangleRounded(2 * TRAY_OUT, high - low, 3)
    sketch -= Pos(0, 13.2) * RectangleRounded(50, 5, 2)
    part = slab(sketch, y)
    for x, z in KEEPER_SCREWS:
        part -= rod(CLEAR, (0, 40), x, z)
    return part


def fit_test(shell: Part) -> Part:
    """The first 10 mm of the body: the whole face in a quarter of the time."""
    return shell & box((-W, W), (-1, 10), (-1, H + 1))


# Name, function, and how to turn it so that the flat side is on the printer.
FACE_DOWN = Rot(90, 0, 0)  # -Y becomes down
BACK_DOWN = Rot(-90, 0, 0)  # +Y becomes down
# The dock: Yamper slides backwards onto a USB-C plug that waits at the right place.
FEET = 2.0  # rubber feet under the case, so it stands this much higher
DOCK_SIDE, DOCK_LOW, DOCK_RIM = 4.0, 7.0, 12.0
DOCK_BACK = 20.0  # length of the block that holds the plug
MID, MIN = Align.CENTER, Align.MIN


def dock() -> Part:
    half = W / 2 + FIT + DOCK_SIDE
    floor = -FEET - DOCK_LOW
    base = Pos(0, (D - 4) / 2, floor + (DOCK_RIM - floor) / 2) * Box(
        2 * half, D + 4, DOCK_RIM - floor
    )
    base = fillet(base.edges().filter_by(Axis.Z), 9.0)
    base = chamfer(base.faces().sort_by(Axis.Z)[0].edges(), 1.0)
    # The room for Yamper, open at the front and at the back, a bit wider at the entrance.
    room = outline(-FIT) + Pos(0, RADIUS / 2 - FEET) * Rectangle(W - 2 * RADIUS + 2, RADIUS)
    base -= slab(room, (-20, D + 20))
    base -= box((-half - 1, half + 1), (-20, 4), (3.0, DOCK_RIM + 1))  # low at the front
    x, z = USB_X, USB_Z
    block = box((x - 13, x + 13), (D + 0.8, D + 0.8 + DOCK_BACK), (floor, z + 12))
    block += box((x - 13, x + 13), (D - 6, D + 2), (floor, -FEET - 1))
    block = fillet(block.faces().sort_by(Axis.Y)[-1].edges().filter_by(Axis.Z), 4.0)
    base += block
    # A pocket for the plug and a way out for its cable. One screw from above holds it.
    base -= slab(Pos(x, z) * RectangleRounded(12.9, 7.0, 2.7), (D, D + 1 + DOCK_BACK))
    base -= Pos(x, D + 0.8 + DOCK_BACK / 2, z) * Cylinder(SCREW / 2, 30, align=(MID, MID, MIN))
    # A roof instead of a flat ceiling, so the pocket needs no support.
    roof = Pos(x, z + 3.5) * Polygon((-5.2, -0.2), (5.2, -0.2), (1.0, 4.0), (-1.0, 4.0), align=None)
    return base - slab(roof, (D, D + 1 + DOCK_BACK))


PARTS = {
    "body": (body, FACE_DOWN),
    "back": (back, BACK_DOWN),
    "eye_clamp": (eye_clamp, FACE_DOWN),
    "speaker_clamp": (speaker_clamp, FACE_DOWN),
    "mic_clamp": (mic_clamp, BACK_DOWN),
    "amp_clamp": (amp_clamp, FACE_DOWN),
    "keeper": (keeper, FACE_DOWN),
    "knob": (knob, Rot(180, 0, 0)),
}
