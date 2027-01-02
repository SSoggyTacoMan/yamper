"""USB-first T8-S3 drawer. Unplug the side cable before sliding the drawer."""

import case
import parts
from build123d import (
    Axis,
    Compound,
    Cylinder,
    Plane,
    Polygon,
    Pos,
    RectangleRounded,
    SlotOverall,
    extrude,
    fillet,
)
from case import RIM
from parts import box

SHAFT, THREAD = 20, 6.5
PCB_X, PCB_Y, PCB_Z = -21, 19, 18.5  # clear the lower corner post under the USB-end nut
LENGTH, WIDTH, THICK = 62, 26, 1.6
END = PCB_X + LENGTH
# The socket is off centre towards the TF side. Check these offsets on the actual board.
PORT_Y = PCB_Y + WIDTH / 2 + 2.5
PORT_Z = PCB_Z + THICK + 1.5
PORT_X = END + 1.8
FLOOR = PCB_Z - 3
# Estimated centres from the H669 photo, NOT a hole drawing. Reference the USB end.
MOUNTS = (
    (PCB_X + 2.1, PCB_Y + 2.1),
    (PCB_X + 2.1, PCB_Y + WIDTH - 2.1),
    (END - 2.1, PCB_Y + WIDTH - 2.1),
)
AMP_W, AMP_H, AMP_STAND = 17.5, 18.8, 12
AMP_FRONT = RIM - AMP_STAND - parts.AMP_T
AMP_SHIFT = 2.5 - AMP_STAND


def side_cut(x, depth, width, height, radius):
    profile = Plane.YZ * Pos(PORT_Y, PORT_Z) * RectangleRounded(width, height, radius)
    return Pos(x, 0, 0) * extrude(profile, depth)


def port(start, length):
    # The face prints down. Slope the rear of the opening instead of bridging 12 mm.
    roof = (
        Plane.YZ
        * Pos(PORT_Y, PORT_Z)
        * Polygon((4, -6), (7, -6), (12.3, -0.7), (12.3, 0.7), (7, 6), (4, 6), align=None)
    )
    return side_cut(start, length, 18, 12, 4) + Pos(start, 0, 0) * extrude(roof, length)


def body(shell):
    shell -= port(case.W / 2 - case.WALL - 1, case.WALL + 2)
    # Alternative side exit for a 2535 with leads on the short edge.
    shell -= box((17, 20), (parts.FACE, parts.FACE + 5), (27, 34))
    return shell - vertical(16.6, case.H - case.WALL - 1, case.H + 1, 0, parts.BUTTON_Y)


def coupon():
    # Include the recess behind the wall, so a tapered hood must reach the socket.
    depth = case.W / 2 - PORT_X
    blank = side_cut(PORT_X, depth, 30, 18, 3)
    return blank - port(PORT_X - 1, depth + 2)


def plug():
    return side_cut(PORT_X, 25, 14, 8, 2.5)


def vertical(diameter, bottom, top, x, y):
    return Pos(x, y, (bottom + top) / 2) * Cylinder(diameter / 2, top - bottom)


def button():
    # 007850: allow the entire quoted 28 mm below the bezel, then a soldered lead bend.
    z, y = case.H, parts.BUTTON_Y
    return (
        vertical(18, z, z + 1.5, 0, y)
        + vertical(16, z - 28, z, 0, y)
        + vertical(22, z - case.WALL - 5, z - case.WALL, 0, y)
        + vertical(14, z - 36, z - 28, 0, y)
    )


def controls_gauge():
    """Bores use the same XY printer plane as the knob, not the face-down shell."""
    plate = extrude(RectangleRounded(64, 24, 3), case.WALL)
    plate -= vertical(16.6, -1, 4, -20, 0)
    plate -= vertical(7.3, -1, 4, -3, 0)
    for i, play in enumerate((0.05, 0.15, 0.25)):
        x = 7 + 10 * i
        shaft = vertical(6 + 2 * play, -1, 4, x, 0)
        shaft -= box((x + 1.5 + play, x + 4), (-4, 4), (-2, 5))
        plate -= shaft
    return plate


def board_gauge():
    """Test the connector stack at the real height without printing a whole case."""
    bottom = FLOOR - 2
    deck = tray() & box((PCB_X - 3, END + 2), (15, RIM), (bottom, case.H))
    wall = case.W / 2
    deck += box((END + 1, wall), (15, RIM), (bottom, FLOOR))
    deck += box((wall - case.WALL, wall), (15, RIM), (bottom, PORT_Z + 10))
    return deck - port(wall - case.WALL - 1, case.WALL + 2)


def board(extra=0):
    y = (PCB_Y, PCB_Y + WIDTH)
    top = PCB_Z + THICK
    pcb = box((PCB_X - extra, END), y, (PCB_Z, top))
    pcb = fillet(pcb.edges().filter_by(Axis.Z), 1.2)
    for x, centre in mounts(extra):
        pcb -= vertical(2, PCB_Z - 1, top + 1, x, centre)
    pcb += box((END - 9, END - 2), (26, 36), (PCB_Z - 3, PCB_Z))
    pcb += box((END - 10, END - 4), (y[0] - 1.5, y[0] + 3), (PCB_Z - 2, top + 2))
    return pcb


def mounts(extra):
    return [(x - extra if x < 0 else x, y) for x, y in MOUNTS]


def fastener(x, y):
    # M1.6 x 10, non-conducting spacer and nut. Keep the underside clear of solder.
    top = PCB_Z + THICK
    return (
        vertical(1.6, top - 10, top, x, y)
        + vertical(3.6, top, top + 1.6, x, y)
        + vertical(4.4, FLOOR, PCB_Z, x, y)
        + vertical(4.4, FLOOR - 4, FLOOR - 2, x, y)
    )


def socket():
    return side_cut(END - 5, PORT_X - END + 5, 9.2, 3.2, 1.3)


def amplifier():
    """Bits & Parts p1924314: green terminal and male header on OPPOSITE sides."""
    x, z = parts.AMP_X, parts.AMP_Z
    low, high = z - AMP_H / 2, z + AMP_H / 2
    front, back = AMP_FRONT, RIM - AMP_STAND
    return (
        box((x - AMP_W / 2, x + AMP_W / 2), (front, back), (low, high))
        + box((x - 4, x + 4), (back, back + 10), (low, low + 8))
        + box((x - 4, x + 4), (back + 3, back + 7), (low - 7, low))
        + box((x - 6, x + 6), (back, back + 2), (z - 1, high - 3))
        + box(
            (x - 9, x + 9), (front - parts.HEADER - parts.DUPONT - 4, front), (high - 3, high - 0.3)
        )
        + box((x - 8.3, x + 8.3), (back, back + 2), (high - 2.8, high - 0.4))
        + box((x - 3, x + 3), (front - 2, front), (low + 1, low + 4))
    )


def amp_mount():
    # Two edge ledges, open at the header and relieved for the speaker lead below.
    x, z = parts.AMP_X, parts.AMP_Z
    half = AMP_W / 2 + case.FIT
    low = z - AMP_H / 2 - case.FIT
    rear = RIM + 0.1
    mount = None
    for side in (-1, 1):

        def span(a, b, side=side):
            return sorted((x + side * a, x + side * b))

        rail = box(span(half, half + 1.6), (AMP_FRONT, rear), (low - 1.6, z + 5.5))
        rail += box(span(half - 1.5, half + 0.1), (RIM - AMP_STAND, rear), (low - 1, z + 5))
        rail += box(span(5.6, half + 1), (AMP_FRONT, rear), (low - 1.6, low))
        # Stop at the header end without covering solder joints.
        rail += box(span(half, half + 1.6), (AMP_FRONT + 0.3, rear), (z + 5, z + 11.3))
        rail += box(span(5.6, half + 1), (AMP_FRONT + 0.3, rear), (z + 9.7, z + 11.3))
        mount = rail if mount is None else mount + rail
    sx, sz = case.AMP_SCREW
    mount += parts.rod(case.BOSS, (AMP_FRONT, rear), sx, sz)
    mount += box((x + half + 1, sx), (AMP_FRONT, rear), (sz - 2, sz + 2))
    return mount - parts.rod(case.SCREW, (AMP_FRONT - 1, AMP_FRONT + 7), sx, sz)


def components(extra=0):
    top = PCB_Z + THICK
    pcb = board(extra) + socket()
    pcb += box((PCB_X + 6, END - 5), (PCB_Y + 3, PCB_Y + WIDTH - 3), (top, top + 3.5))
    pcb += box((END - 17, END - 5), (PCB_Y + 20, PCB_Y + 26.5), (top, top + 2.5))  # TF
    pcb += box((END - 6, END), (PCB_Y + 3, PCB_Y + 10), (top, top + 3.5))  # Qwiic
    # Allow both full strips, female sockets and a first bend above the plastic.
    jumpers = {}
    for name, centre in (("front", PCB_Y + 1.4), ("rear", PCB_Y + WIDTH - 1.4)):
        jumpers[f"{name} headers"] = box(
            (PCB_X + 5.3 - extra, PCB_X + 43.5),
            (centre - 1.35, centre + 1.35),
            (top, top + parts.HEADER + parts.DUPONT + 4),
        )
    screws = {f"mount {i}": fastener(x, y) for i, (x, y) in enumerate(mounts(extra))}
    return {"T8-S3 envelope": pcb, **jumpers, **screws, "amplifier": amplifier()}


def illustration():
    """Show the bare headers in Blender; STEP and interference tests use full plug volumes."""
    top = PCB_Z + THICK
    pins, headers = [], []
    for y in (PCB_Y + 1.4, PCB_Y + WIDTH - 1.4):
        headers.append(box((-15.7, 22.5), (y - 1.3, y + 1.3), (top, top + parts.HEADER)))
        for index in range(15):
            x = PCB_X + 6.6 + index * parts.PITCH
            pins.append(box((x - 0.3, x + 0.3), (y - 0.3, y + 0.3), (top + parts.HEADER, top + 8)))
    return {
        "pcb": board(),
        "socket": socket() - side_cut(END - 3, 6, 8.3, 2.4, 1.1),
        "pins": Compound(children=pins),
        "headers": Compound(children=headers),
        "chips": Compound(
            children=[
                box((-10, -2), (28, 36), (top, top + 1.2)),
                box((5, 14), (24, 30), (top, top + 1.7)),
                box((5, 14), (33, 39), (top, top + 1.7)),
            ]
        ),
    }


def tray():
    left, right = PCB_X - 3, END + 2
    span = (PCB_Y - 4, RIM + 0.1)
    floor = box((left, right), span, (FLOOR - 2, FLOOR))
    floor = fillet(floor.edges().filter_by(Axis.Z).sort_by(Axis.Y)[:2], 1.4)
    for x, y in MOUNTS:
        slot = Pos(x - 0.5 if x < 0 else x, y, FLOOR - 3) * SlotOverall(4.0, 2.6)
        floor -= extrude(slot, 4)
    # Underside battery socket, reset switch and solder tails need space below the PCB.
    for x, y, w, d in ((35.5, 31, 9, 13), (34, 19, 10, 10)):
        floor -= Pos(x, y, FLOOR - 3) * extrude(RectangleRounded(w, d, 1.5), 4)
    for x in (-10, 2, 14):
        floor -= Pos(x, 32, FLOOR - 3) * extrude(RectangleRounded(6, 24, 2.8), 4)
    # Longitudinal ribs carry the shelf; the left fence takes insertion force.
    for x in (-4, 20):
        floor += box((x - 1, x + 1), (18, RIM + 0.1), (FLOOR - 5, FLOOR - 1))
        floor += box((x - 2, x + 2), (PCB_Y + WIDTH + 0.4, RIM + 0.1), (FLOOR - 1, PCB_Z + 1))
    for lo, hi in ((left, PCB_X - 1.4), (END + 0.4, right)):
        fence = box((lo, hi), (18, RIM + 0.1), (FLOOR - 1, PCB_Z + 1.5))
        if lo > END:
            fence -= side_cut(END, 4, 18, 12, 4)
        floor += fence
    # Cable lacing points in the free bay to the left of the board.
    tab = box((-36, left + 1), (31, RIM + 0.1), (FLOOR - 2, FLOOR))
    tab = fillet(tab.edges().filter_by(Axis.Z).sort_by(Axis.Y)[:2], 2)
    for x in (-33, -27):
        tab -= Pos(x, 40, FLOOR - 3) * extrude(RectangleRounded(2, 8, 0.8), 4)
    return floor + tab
