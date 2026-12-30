"""The bought parts, as simple solids at the place where they sit in Yamper.

Sizes are millimetres. Where they come from:

- PiSugar 3 and Pi Zero: measured in PiSugar's own 3D models (github.com/PiSugar/PiSugar,
  folder model3) and the Raspberry Pi mechanical drawing. Battery: 903052 cell, 10 mm with
  its wrap, held by a magnet.
- OLED: ZJY130I0400WG01 drawing, pp. 5–6 (linked in DESIGN.md). The active area starts
  2 mm below the glass edge. TinyTronics lists a larger PCB, so locate on the glass.
- Speaker: 35 x 25 x 6.2 to 6.5 mm in four shop listings.
- Microphone: 14 mm round, pin rows 7.62 mm apart, sound hole on the side with the text.
- Amplifier: Adafruit 3006 board file, 17.8 x 19.4 mm; clones are the same size.
- Button: Adafruit 481 drawing. 18 mm rim, 36.8 mm long including its contacts.
- Dial: Bourns PEC11L-4115F-S0020, datasheet PEC11L rev. 04/26. Shaft 15 mm from the surface
  it is mounted on, thread 5 mm, only 4.5 mm deep behind it, pins 3 mm. 20 clicks per turn.

Directions: X is right when you look Yamper in the eyes, Y goes from the face to the back,
Z is up. The face is at Y = 0 and the table at Z = 0.
"""

from __future__ import annotations

from build123d import Align, Box, Cylinder, Part, Plane, Pos, RectangleRounded, Rot, extrude

MIN, MID, MAX = Align.MIN, Align.CENTER, Align.MAX

DUPONT = 14.0  # length of the plastic on a jumper wire
HEADER = 2.5  # plastic of a pin header
PITCH = 2.54

# --- Where things are ---
FACE = 3.0  # thickness of the front wall
EYE_X, EYE_Z = 20.0, 62.0  # centre of the picture
MOUTH_Z = 26.0
MIC_X, MIC_Z = -35.0, 32.0
BUTTON_Y = DIAL_Y = 36.0  # behind the plugs of the eyes
DIAL_X = 24.0
AMP_X, AMP_Z = -27.0, 61.0
STACK_Y = 19.4  # front edge (GPIO side) of the Pi and PiSugar
STACK_Z = 18.4  # lowest point of the PiSugar board's own parts

# --- Sizes ---
OLED_W, OLED_H = 37.0, 34.0  # largest board envelope, pins up
OLED_NOMINAL = (35.4, 33.5)
GLASS_W, GLASS_H = 34.5, 23.0
PICTURE = (29.42, 14.7)
GLASS_ABOVE = 2.0 + PICTURE[1] / 2
OLED_PINS_TO_PICTURE = 5.25 + GLASS_ABOVE  # from the edge of the PCB, not the pin centres
OLED_THIN, OLED_THICK = 2.6, 3.2
SPEAKER = (35.0, 25.0, 6.3)
MIC_D, MIC_T, MIC_ROWS = 14.0, 1.6, 7.62
AMP_W, AMP_L, AMP_T = 17.8, 19.4, 1.6
BATTERY = (58.0, 28.5, 10.0)
BOARD_L, BOARD_W = 65.0, 30.0
ENCODER = (11.8, 12.0, 4.5)  # across the pins, along them, depth behind the panel
SHAFT, SHAFT_D, SHAFT_FLAT, THREAD = 15.0, 6.0, 7.0, 5.0
NUT_D = 11.6  # over the corners of the M7 nut


def box(x, y, z) -> Part:
    """A box from three (low, high) ranges."""
    return Pos(x[0], y[0], z[0]) * Box(x[1] - x[0], y[1] - y[0], z[1] - z[0], align=(MIN, MIN, MIN))


def rod(d: float, y, x: float = 0, z: float = 0) -> Part:
    """A round bar along Y, from y[0] to y[1]."""
    return Pos(x, y[0], z) * Rot(-90, 0, 0) * Cylinder(d / 2, y[1] - y[0], align=(MID, MID, MIN))


def board(b, up, w) -> Part:
    """A box in the coordinates of the Pi: b along the board from the SD card, w from GPIO."""
    return box(
        (BOARD_L / 2 - b[1], BOARD_L / 2 - b[0]),
        (STACK_Y + w[0], STACK_Y + w[1]),
        (STACK_Z + up[0], STACK_Z + up[1]),
    )


def gpio(pin: int) -> tuple[float, float]:
    """X and Y of a pin of the 40-pin header."""
    column, row = divmod(pin - 1, 2)
    return BOARD_L / 2 - (8.37 + PITCH * column), STACK_Y + (4.5 if row == 0 else 2.0)


# Every pin in docs/WIRING.md that gets a jumper wire.
USED_PINS = (1, 2, 3, 5, 6, 9, 11, 12, 13, 14, 17, 20, 25, 29, 30, 31, 33, 34, 35, 38, 39, 40)


def stack() -> dict[str, Part]:
    """Raspberry Pi Zero 2 WH on a PiSugar 3."""
    pisugar = board((0, 65), (3, 4), (0, 30))
    for b, up, w in (
        ((48.5, 57.5), (0, 3.3), (25.5, 30.4)),  # USB-C
        ((8.2, 12.9), (1, 3), (26.9, 29.2)),  # power button
        ((9.6, 11.5), (1.5, 2.5), (29.2, 30.2)),
        ((40.7, 45.4), (1, 3), (26.9, 29.2)),  # custom button
        ((42.1, 44.0), (1.5, 2.5), (29.2, 30.2)),
        ((14.4, 22), (2.4, 3), (27, 29)),  # charge lights
        ((13, 27), (1, 3), (8, 22)),  # magnet
        ((62, 65), (1.5, 3), (12, 17)),  # battery wire
    ):
        pisugar += board(b, up, w)
    for b in (3.5, 61.5):
        for w in (3.5, 26.5):
            pisugar += Pos(BOARD_L / 2 - b, STACK_Y + w, STACK_Z + 4) * Cylinder(
                2.7, 1.5, align=(MID, MID, MIN)
            )
    pi = board((0, 65), (5.5, 6.9), (0, 30))
    for b, up, w in (
        ((7, 18.3), (6.9, 10.2), (22.8, 30.4)),  # HDMI
        ((38, 45.2), (6.9, 9.5), (25.5, 31.25)),  # USB
        ((50.4, 57.7), (6.9, 9.5), (25.5, 31.25)),
        ((-2.6, 12.9), (6.9, 8.4), (7.1, 19.2)),  # SD card, sticking out
        ((61.8, 65.9), (6.9, 8.1), (6.5, 23.5)),  # camera connector
        ((19.8, 31.8), (6.9, 8.2), (11, 23)),
        ((7.1, 57.9), (6.9, 9.4), (0.7, 5.8)),  # GPIO header
        ((1, 6), (6.9, 9.1), (1, 6)),  # screw heads
        ((59, 64), (6.9, 9.1), (1, 6)),
        ((1, 6), (6.9, 9.1), (24, 29)),
        ((59, 64), (6.9, 9.1), (24, 29)),
    ):
        pi += board(b, up, w)
    wires = None
    for pin in USED_PINS:
        x, y = gpio(pin)
        low = STACK_Z + 6.9 + HEADER
        plug = box((x - 1.27, x + 1.27), (y - 1.27, y + 1.27), (low, low + DUPONT + 4))
        wires = plug if wires is None else wires + plug
    length, width, thick = BATTERY
    battery = board(
        ((BOARD_L - length) / 2, (BOARD_L + length) / 2),
        (-1.2 - thick, -1.2),
        ((BOARD_W - width) / 2, (BOARD_W + width) / 2),
    )
    return {"PiSugar": pisugar, "Pi": pi, "GPIO wires": wires, "battery": battery}


def oled(side: int, thickness: float = OLED_THICK, board_size=(OLED_W, OLED_H)) -> Part:
    """Glass, PCB, rear components, ribbon, plug and front solder joints."""
    x = side * EYE_X
    top = EYE_Z + OLED_PINS_TO_PICTURE
    glass_top = EYE_Z + GLASS_ABOVE
    w, h = board_size
    back = FACE + thickness
    glass = box(
        (x - GLASS_W / 2, x + GLASS_W / 2),
        (FACE, back - 1.2),
        (glass_top - GLASS_H, glass_top),
    )
    pcb = box((x - w / 2, x + w / 2), (back - 1.2, back), (top - h, top))
    parts = box((x - 12, x + 12), (back, back + 1.5), (top - 28, top - 5))
    ribbon = box((x - 7, x + 7), (FACE + 0.3, back + 0.3), (top - h - 0.3, glass_top - GLASS_H))
    pins = box((x - 5.1, x + 5.1), (back, back + HEADER + DUPONT + 3), (top - 2.8, top - 0.2))
    joints = box((x - 5, x + 5), (FACE - 0.4, back - 1.1), (top - 2.4, top - 0.6))
    return glass + pcb + parts + ribbon + pins + joints


def speaker() -> Part:
    w, h, t = SPEAKER
    return box((-w / 2, w / 2), (FACE, FACE + t), (MOUTH_Z - h / 2, MOUTH_Z + h / 2))


def microphone() -> Part:
    front = FACE + 2.0
    back = front + MIC_T
    part = rod(MIC_D, (front, back), MIC_X, MIC_Z)
    part += box((MIC_X - 2, MIC_X + 2), (back, back + 1), (MIC_Z - 2.4, MIC_Z + 2.4))
    for side in (-1, 1):
        x = MIC_X + side * MIC_ROWS / 2
        part += box(
            (x - 1.27, x + 1.27), (back, back + HEADER + DUPONT), (MIC_Z - 3.8, MIC_Z + 3.8)
        )
        part += box((x - 0.8, x + 0.8), (front - 1.3, front), (MIC_Z - 3.4, MIC_Z + 3.4))
    return part


def button(top: float) -> Part:
    def bar(d, low, high):
        return Pos(0, BUTTON_Y, low) * Cylinder(d / 2, high - low, align=(MID, MID, MIN))

    return (
        bar(18, top, top + 1.5)
        + bar(16, top - 29.7, top)
        + bar(22, top - 7.6, top - 2.6)
        + bar(13, top - 35.3 - 6, top - 29.7)  # contacts and the first bend of the wires
    )


def encoder(panel: float, wall: float, shaft=SHAFT, thread=THREAD, body=ENCODER) -> Part:
    """The dial, turned so that its pins point left and right, away from the eyes.

    ``panel`` is the height of the surface it is pressed against, under a wall of ``wall``.
    """

    def bar(d, low, high):
        return Pos(DIAL_X, DIAL_Y, panel + low) * Cylinder(d / 2, high - low, align=(MID, MID, MIN))

    deep, wide, thick = body
    flat = box(
        (DIAL_X + 1.5, DIAL_X + 9),
        (DIAL_Y - 9, DIAL_Y + 9),
        (panel + shaft - SHAFT_FLAT, panel + shaft + 9),
    )
    part = bar(SHAFT_D, 0, shaft) - flat + bar(7, 0, thread)
    part += bar(NUT_D, wall, wall + 2.5)  # washer and nut
    part += box(
        (DIAL_X - deep / 2, DIAL_X + deep / 2),
        (DIAL_Y - wide / 2, DIAL_Y + wide / 2),
        (panel - thick, panel),
    )
    for side in (-1, 1):  # two bent tabs, cut off or folded flat
        y = DIAL_Y + side * 6.3
        part += box((DIAL_X - 1.1, DIAL_X + 1.1), (y - 0.5, y + 0.5), (panel - 6.5, panel - 2))
        # Pins with their wires, and the first bend of those wires.
        x = DIAL_X + side * 7.25
        part += box((x - 1.4, x + 1.4), (DIAL_Y - 3.4, DIAL_Y + 3.4), (panel - 9.5, panel - 3.5))
    return part


def amplifier(panel: float) -> Part:
    """Behind the back panel, pins up, speaker screws down. ``panel`` is its inner side."""
    back = panel - 2.5
    front = back - AMP_T
    x = (AMP_X - AMP_W / 2, AMP_X + AMP_W / 2)
    low, high = AMP_Z - AMP_L / 2, AMP_Z + AMP_L / 2
    return (
        box(x, (front, back), (low, high))
        + box((AMP_X - 4, AMP_X + 4), (front - 10, front), (low, low + 7.5))
        + box((AMP_X - 8.9, AMP_X + 8.9), (front - HEADER - DUPONT, front), (high - 3, high - 0.3))
        + box((AMP_X - 2, AMP_X + 2), (front - 1, front), (AMP_Z + 0.5, AMP_Z + 4.5))
        + box((AMP_X - 8.3, AMP_X + 8.3), (back, back + 1.8), (high - 2.6, high - 0.6))
    )


def usb_plug() -> Part:
    """The biggest plug the USB-C standard allows, pushed in all the way."""
    x, z = BOARD_L / 2 - 53.0, STACK_Z + 1.66
    y = STACK_Y + BOARD_W + 0.4
    shape = Plane.XZ * Pos(x, z) * RectangleRounded(12.35, 6.5, 2.5)
    return Pos(0, y + 25, 0) * extrude(shape, 25)
