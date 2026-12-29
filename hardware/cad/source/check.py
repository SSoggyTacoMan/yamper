"""Does everything fit? Compares the printed parts with the bought parts, in the computer.

This finds parts that are in the same place, a drawer that gets stuck, screws that come out
of the face and shapes that cannot be printed. It cannot find a part that is a different
size than its datasheet says. For that there is the fit test in hardware/docs/PRINTING.md.
"""

from __future__ import annotations

import itertools

import case
import numpy as np
import parts
import trimesh
from build123d import Axis, Part, Pos, extrude

BED = 180.0  # Bambu Lab A1 mini
TOUCHING = 0.5  # cubic millimetres that may overlap: rounding, and foam that is squeezed

# A clamp sits a hair lower than its part, so that it presses. Solder joints sink in foam.
PRESSED = {
    ("mic_clamp", "microphone"),
    ("amp_clamp", "amplifier"),
}


def bought() -> dict[str, dict[str, Part]]:
    in_body = {
        "OLED left": parts.oled(-1),
        "OLED right": parts.oled(1),
        "speaker": parts.speaker(),
        "microphone": parts.microphone(),
        "button": parts.button(case.H),
        "encoder": parts.encoder(case.DIAL_PANEL, case.WELL_FLOOR),
    }
    in_back = {**parts.stack(), "amplifier": parts.amplifier(case.RIM)}
    return {"body": in_body, "back": in_back}


def screws() -> dict[str, dict[str, Part]]:
    """M3 x 8 screws: a 3 mm shaft that is allowed to bite, checked for its length only."""

    def heads(places, y, direction, name):
        low, high = sorted((y, y + direction * 2.2))
        return {
            f"{name} screw {i}": parts.rod(5.8, (low, high), x, z)
            for i, (x, z) in enumerate(places)
        }

    corners = [
        (x, z) for x in (-case.COLUMN_X, case.COLUMN_X) for z in (case.COLUMN_LOW, case.COLUMN_HIGH)
    ]
    amp_y = case.RIM - 2.5 - parts.AMP_T - 3.4
    return {
        "body": {
            **heads(case.EYE_SCREWS, case.EYE_CLAMP_Y + 3.4, 1, "eye"),
            **heads(case.SPEAKER_SCREWS, case.SPEAKER_CLAMP_Y + 3, 1, "speaker"),
            **heads([case.MIC_SCREW], case.MIC_CLAMP_Y + 3.6, 1, "mic"),
        },
        "back": {
            **heads(case.KEEPER_SCREWS, case.TRAY_FRONT - 3.2, -1, "keeper"),
            **heads([case.AMP_SCREW], amp_y, -1, "amp"),
            **heads(corners, case.D - 0.3, 1, "corner"),
        },
    }


def overlap(a: Part, b: Part) -> float:
    boxes = a.bounding_box(), b.bounding_box()
    low = [max(p, q) for p, q in zip(boxes[0].min, boxes[1].min, strict=True)]
    high = [min(p, q) for p, q in zip(boxes[0].max, boxes[1].max, strict=True)]
    if any(p >= q for p, q in zip(low, high, strict=True)):
        return 0.0
    common = a & b
    return 0.0 if common is None else abs(sum(solid.volume for solid in common.solids()))


def fit(printed: dict[str, Part]) -> list[str]:
    """Every pair of parts that is in the same place in the finished robot."""
    problems = []
    groups = bought()
    heads = screws()
    everything = {**printed}
    for group in (*groups.values(), *heads.values()):
        everything |= group
    for (a, one), (b, two) in itertools.combinations(everything.items(), 2):
        volume = overlap(one, two)
        limit = 12.0 if (a, b) in PRESSED else TOUCHING
        if volume > limit:
            problems.append(f"{a} and {b} overlap by {volume:.1f} mm3")
    for name in ("body", "back"):
        volume = overlap(printed[name], parts.usb_plug())
        if volume > TOUCHING:
            problems.append(f"a USB-C plug touches {name} ({volume:.1f} mm3)")
    return problems


def drawer(printed: dict[str, Part]) -> list[str]:
    """Slide the back out of the body and look for anything that gets stuck."""
    groups, heads = bought(), screws()
    fixed = {"body": printed["body"], **groups["body"], **heads["body"]}
    fixed |= {name: printed[name] for name in ("eye_clamp", "speaker_clamp", "mic_clamp", "knob")}
    moving = {"back": printed["back"], **groups["back"]}
    moving |= {name: printed[name] for name in ("keeper", "amp_clamp")}
    moving |= {name: head for name, head in heads["back"].items() if "corner" not in name}
    del moving["GPIO wires"]  # they bend; checked in their final place
    problems = []
    for step in range(1, 13):
        for (a, one), (b, two) in itertools.product(fixed.items(), moving.items()):
            volume = overlap(one, Pos(0, 3 * step, 0) * two)
            if volume > TOUCHING:
                problems.append(f"{b} hits {a} when it is pulled out {3 * step} mm")
    return problems


def screw_tips() -> list[str]:
    """Material that is left between the tip of an M3 x 8 screw and the outside."""
    tips = {
        "eye": case.EYE_CLAMP_Y + 3.4 - case.SCREW_LENGTH,
        "speaker": case.SPEAKER_CLAMP_Y + 3 - case.SCREW_LENGTH,
        "mic": case.MIC_CLAMP_Y + 3.6 - case.SCREW_LENGTH,
        "amp": case.D - (case.RIM - 2.5 - parts.AMP_T - 3.4 + case.SCREW_LENGTH),
    }
    return [
        f"the {name} screw is only {d:.1f} mm from the outside"
        for name, d in tips.items()
        if d < 1.4
    ]


def eyes(printed: dict[str, Part]) -> list[str]:
    """Check all four pixel corners through the actual chamfered sockets at full play."""
    problems = []
    # The dial well is moulded into the shell. Slide the whole clamp through the
    # open back, then drive the four screws before fitting the button and encoder.
    clamp = printed["eye_clamp"]
    front = clamp.faces().sort_by(Axis.Y)[0]
    travel = extrude(front, amount=case.RIM - case.EYE_CLAMP_Y, dir=(0, 1, 0))
    if overlap(printed["body"], travel) > 1e-6:
        problems.append("the eye clamp cannot slide straight in through the back")
    for x, z in case.EYE_SCREWS:
        access = parts.rod(case.HEAD, (case.EYE_CLAMP_Y + 3.4, case.RIM + 1), x, z)
        if overlap(printed["body"], access) > 1e-6:
            problems.append(f"no screwdriver access to the eye screw at {x}, {z}")
    # Allow for the glass sliding in the seat and the drawing's ±0.3 mm tolerance.
    drift = case.FIT + 0.3
    if case.WINDOW[0] / 2 + drift > parts.GLASS_W / 2 or case.WINDOW[1] / 2 + drift > min(
        parts.GLASS_ABOVE, parts.GLASS_H - parts.GLASS_ABOVE
    ):
        problems.append("the window exposes an edge of the glass")
    for side in (-1, 1):
        x, z = side * parts.EYE_X, parts.EYE_Z
        w, h = (size / 2 + drift for size in parts.PICTURE)
        sight = parts.box((x - w, x + w), (-1, parts.FACE + 0.01), (z - h, z + h))
        if overlap(printed["body"], sight) > 1e-6:
            problems.append(f"the window at x={x} clips the active area")
        for size in (parts.OLED_NOMINAL, (parts.OLED_W, parts.OLED_H)):
            for thickness in (parts.OLED_THIN, parts.OLED_THICK):
                module = parts.oled(side, thickness, size)
                for name in ("body", "eye_clamp"):
                    if overlap(printed[name], module) > 1e-6:
                        problems.append(f"OLED {size} x {thickness} at x={x} hits {name}")
    return problems


def dial() -> list[str]:
    """Small, easy to press, and far from the plugs of the eyes."""
    problems = []
    if case.KNOB_D > 10 or case.KNOB_TOP - case.H > 3.55:
        problems.append("the knob is too big")
    if case.RIM_D < parts.NUT_D + 1 or case.RIM_TOP > case.H - 0.5:
        problems.append("the rim of the knob does not hide the nut")
    if case.WELL_FLOOR + 2.5 > parts.THREAD:
        problems.append("the nut of the dial has too little thread")
    if case.KNOB_LOW - case.DIAL_PANEL - parts.THREAD < 0.9:  # 0.5 mm travel, at most 0.9
        problems.append("the knob cannot be pressed")
    free = parts.DIAL_Y - 6.8 - (parts.FACE + parts.OLED_THICK + parts.HEADER + parts.DUPONT + 3)
    if free < 3:
        problems.append(f"only {free:.1f} mm between the dial and the plugs of the eyes")
    return problems


def dock(printed: dict[str, Part], stand: Part) -> list[str]:
    """Yamper stands in it, slides out to the front, and the plug lines up with its port."""
    problems = []
    for name in ("body", "back"):
        for away in (0, -6, -15, -40, -70):
            volume = overlap(case.Pos(0, away, 0) * printed[name], stand)
            if volume > 0.5:
                problems.append(f"the dock touches {name} at {-away} mm ({volume:.1f} mm3)")
    volume = overlap(parts.usb_plug(), stand)
    if volume > 0.5:
        problems.append(f"the plug does not fit in the dock ({volume:.1f} mm3)")
    if overlap(case.Pos(0, 0, -3) * parts.usb_plug(), stand) < 5:
        problems.append("the dock does not hold the plug")
    for height, what in ((case.POWER_Z, "power button"),):
        finger = parts.rod(12, (case.D + 0.5, case.D + 30), case.POWER_X, height)
        if overlap(finger, stand) > 0.5:
            problems.append(f"the dock covers the {what}")
    return problems


def printable(name: str, mesh: trimesh.Trimesh) -> list[str]:
    """Closed, on the bed, small enough, and with little hanging in the air."""
    problems = []
    if not mesh.is_watertight or mesh.body_count != 1:
        problems.append(f"{name} is not one closed shape")
    if max(mesh.extents[:2]) > BED or mesh.extents[2] > BED:
        problems.append(f"{name} is too big for the printer")
    down = mesh.face_normals[:, 2] < -np.sin(np.radians(50))
    height = mesh.triangles[:, :, 2].max(axis=1)
    hanging = float(mesh.area_faces[down & (height > 0.05)].sum())
    first_layer = float(mesh.area_faces[down & (height <= 0.05)].sum())
    if first_layer < 20:
        problems.append(f"{name} stands on only {first_layer:.0f} mm2")
    if hanging > 160:
        problems.append(f"{name} has {hanging:.0f} mm2 in the air")
    return problems
