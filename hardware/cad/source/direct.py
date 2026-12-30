"""USB-first T8-S3 drawer. Unplug the side cable before sliding the drawer."""

import case
import parts
from build123d import Axis, Compound, Plane, Polygon, Pos, RectangleRounded, extrude, fillet
from case import RIM
from parts import box

SHAFT, THREAD = 20, 7
PCB_X, PCB_Y, PCB_Z = -21, 19, 15.5
LENGTH, WIDTH, THICK = 62, 26, 1.6
END = PCB_X + LENGTH
# The socket is off centre towards the TF side. Check these offsets on the actual board.
PORT_Y = PCB_Y + WIDTH / 2 + 2.5
PORT_Z = PCB_Z + THICK + 1.5
PORT_X = END + 1.8
FLOOR = PCB_Z - 3
BANDS = (PCB_X + 2.6, PCB_X + 45.9)


def side_cut(x, depth, width, height, radius):
    profile = Plane.YZ * Pos(PORT_Y, PORT_Z) * RectangleRounded(width, height, radius)
    return Pos(x, 0, 0) * extrude(profile, depth)


def port(start, length):
    # The face prints down. Slope the rear of the opening instead of bridging 10 mm.
    roof = (
        Plane.YZ
        * Pos(PORT_Y, PORT_Z)
        * Polygon((4, -5), (6.5, -5), (10.8, -0.7), (10.8, 0.7), (6.5, 5), (4, 5), align=None)
    )
    return side_cut(start, length, 16, 10, 3.5) + Pos(start, 0, 0) * extrude(roof, length)


def body(shell):
    return shell - port(case.W / 2 - case.WALL - 1, case.WALL + 2)


def coupon():
    # Include the recess behind the wall, so a tapered hood must reach the socket.
    depth = case.W / 2 - PORT_X
    blank = side_cut(PORT_X, depth, 30, 18, 3)
    return blank - port(PORT_X - 1, depth + 2)


def plug():
    return side_cut(PORT_X, 25, 14, 8, 2.5)


def board():
    y = (PCB_Y, PCB_Y + WIDTH)
    top = PCB_Z + THICK
    pcb = box((PCB_X, END), y, (PCB_Z, top))
    pcb = fillet(pcb.edges().filter_by(Axis.Z), 1.2)
    pcb += box((END - 9, END - 2), (26, 36), (PCB_Z - 3, PCB_Z))
    pcb += box((END - 10, END - 4), (y[0] - 1.5, y[0] + 3), (PCB_Z - 2, top + 2))
    return pcb


def socket():
    return side_cut(END - 5, PORT_X - END + 5, 9.2, 3.2, 1.3)


def components():
    top = PCB_Z + THICK
    pcb = board() + socket()
    pcb += box((PCB_X + 6, END - 1), (PCB_Y + 3, PCB_Y + WIDTH - 3), (top, top + 3.5))
    # Allow both full strips, female sockets and a first bend above the plastic.
    jumpers = {}
    for name, centre in (("front", PCB_Y + 1.4), ("rear", PCB_Y + WIDTH - 1.4)):
        jumpers[f"{name} headers"] = box(
            (PCB_X + 5.3, PCB_X + 43.5),
            (centre - 1.35, centre + 1.35),
            (top, top + parts.HEADER + parts.DUPONT + 4),
        )
    pads = {
        f"pad {i}": box((x - 1.8, x + 1.8), (22, 42), (FLOOR, PCB_Z)) for i, x in enumerate(BANDS)
    }
    return {"T8-S3 envelope": pcb, **jumpers, **pads, "amplifier": parts.amplifier(RIM)}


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
    left, right = PCB_X - 2, END + 2
    span = (PCB_Y - 4, RIM + 0.1)
    floor = box((left, right), span, (FLOOR - 2, FLOOR))
    floor = fillet(floor.edges().filter_by(Axis.Z).sort_by(Axis.Y)[:2], 1.4)
    # Through slots let the bands return underneath, clear of the two pin rows.
    for x in BANDS:
        for y in (PCB_Y - 1.9, PCB_Y + WIDTH + 1.9):
            slot = Pos(x, y, FLOOR - 3) * RectangleRounded(3.8, 1.7, 0.6)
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
    for lo, hi in ((left, PCB_X - 0.4), (END + 0.4, right)):
        fence = box((lo, hi), (18, RIM + 0.1), (FLOOR - 1, PCB_Z + 1.5))
        if lo > END:
            fence -= side_cut(END, 4, 17, 11, 3)
        floor += fence
    # Cable lacing points in the free bay to the left of the board.
    tab = box((-36, left + 1), (31, RIM + 0.1), (FLOOR - 2, FLOOR))
    tab = fillet(tab.edges().filter_by(Axis.Z).sort_by(Axis.Y)[:2], 2)
    for x in (-33, -27):
        tab -= Pos(x, 40, FLOOR - 3) * extrude(RectangleRounded(2, 8, 0.8), 4)
    return floor + tab
