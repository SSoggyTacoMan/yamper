"""Direct USB option for the p1911998 dial and p1933434 mic. Fit assumptions, not drawings."""

import case
import direct
import parts
from build123d import Pos
from parts import MIC_X, MIC_Z, box, rod

# The product photograph dimensions the complete knob and module, not the PCB stack.
PANEL = case.H - case.WALL
DIAL_X, DIAL_Y = parts.DIAL_X, 37.5
PCB_D, CAP_D = 23, 15
PCB_TOP, PCB_BOTTOM = PANEL - 7, PANEL - 8.6
CAP_BOTTOM = PANEL + 8
CAP_TOP = PCB_BOTTOM + 33
PRESS = 0.8

# The header sockets on this module face the grille. Keep an open channel either
# side of the acoustic tube for sockets and the first wire bend.
MIC_LIFT = 20  # keep the clamp clear of the drawer's cable tie tab
MIC_FRONT = parts.FACE + 2 + MIC_LIFT
MIC_BACK = MIC_FRONT + parts.MIC_T


def body():
    shell = direct.body(case.body(breakout=True))
    shell -= direct.vertical(7.3, PANEL - 1, case.H + 1, DIAL_X, DIAL_Y)
    start = parts.FACE - 0.01
    # The tube must fit between two 2.54 mm housings on 7.62 mm centres.
    tube = case.pill(MIC_X, MIC_Z, 4.6, 7.6)
    shell += case.slab(tube, (start, MIC_FRONT - 0.5))
    shell -= case.slab(case.pill(MIC_X, MIC_Z, 2.6, 5.6), (parts.FACE - 1.2, MIC_FRONT))
    for dz in (-1.9, 0, 1.9):
        shell -= rod(1.3, (-1, parts.FACE), MIC_X, MIC_Z + dz)
    # Locate the disc from below only: the eye clamp slides past its upper edge.
    for sign in (-1, 1):
        z = MIC_Z + sign * 6.4
        shell += box((MIC_X - 2, MIC_X + 2), (start, MIC_FRONT), (z - 0.6, z + 0.6))
    guide = box((MIC_X - 4, MIC_X + 4), (start, MIC_FRONT + 1.2), (MIC_Z - 8.8, MIC_Z - 5.2))
    shell += guide - rod(parts.MIC_D + 2 * case.FIT, (start - 1, MIC_BACK), MIC_X, MIC_Z)
    x, z = case.MIC_SCREW
    end = case.MIC_CLAMP_Y + MIC_LIFT
    shell += rod(case.BOSS, (start, end), x, z)
    return shell - rod(case.SCREW, (end - 7, end + 1), x, z)


def microphone():
    mic = rod(parts.MIC_D, (MIC_FRONT, MIC_BACK), MIC_X, MIC_Z)
    mic += box((MIC_X - 2, MIC_X + 2), (MIC_BACK, MIC_BACK + 1), (MIC_Z - 2.4, MIC_Z + 2.4))
    for sign in (-1, 1):
        x = MIC_X + sign * parts.MIC_ROWS / 2
        mic += box(
            (x - 1.27, x + 1.27),
            (MIC_FRONT - parts.HEADER - parts.DUPONT - 4, MIC_BACK + 1.5),
            (MIC_Z - 3.81, MIC_Z + 3.81),
        )
    return mic


def dial(diameter, low, high):
    return direct.vertical(diameter, low, high, DIAL_X, DIAL_Y)


def encoder(*, nut=True):
    x, y = DIAL_X, DIAL_Y
    module = dial(PCB_D, PCB_BOTTOM, PCB_TOP)
    module += box((x - 6.5, x + 6.5), (y - 6.5, y + 6.5), (PCB_TOP, PANEL))
    module += dial(7, PANEL, PANEL + 7)
    if nut:
        module += dial(parts.NUT_D, case.H, case.H + 2.5)
    module += dial(6, PANEL + 7, PANEL + 20)
    # Five downward-facing plugs on the USB side, plus the underside components.
    module += box(
        (x + 6.2, x + 9.4),
        (y - 6.5, y + 6.5),
        (PCB_BOTTOM - parts.HEADER - parts.DUPONT - 4, PCB_TOP + 1.5),
    )
    return module + dial(18, PCB_BOTTOM - 2, PCB_BOTTOM)


def front(bench):
    return {
        **bench,
        "body": body(),
        "encoder": encoder(),
        "knob": dial(CAP_D, CAP_BOTTOM, CAP_TOP) - dial(6.2, CAP_BOTTOM - 1, PANEL + 21),
        "microphone": microphone(),
        "mic_clamp": Pos(0, MIC_LIFT, 0) * bench["mic_clamp"],
    }


def controls_gauge(shell):
    return shell & box((-14, 36), (22, case.RIM), (PANEL - 0.1, case.H + 1))


def mic_gauge(shell):
    return shell & box((-44, -26), (-1, case.RIM), (14, 41))
