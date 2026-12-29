"""T8-S3 fit drawer and USB coupon. Reuse the V1 face, clamps, knob and dock."""

import argparse
import itertools
import tempfile
from pathlib import Path

import case
import check
import parts
import trimesh
from build import on_bed
from build123d import (
    Axis,
    Compound,
    Cone,
    Pos,
    RectangleRounded,
    Rot,
    chamfer,
    export_step,
    export_stl,
)
from case import FIT, RIM, USB_X, USB_Z, D, slab
from parts import box, rod

CAD = Path(__file__).resolve().parents[1]
BOARD = (62, 26, 1.6)
CELL = (46, 28, 9)  # A dummy for the fit print, not a specified battery.
USB_PITCH = 20


def countersink(x, z, bore, head):
    depth = (head - bore) / 2
    return rod(bore, (RIM - 1, D + 1), x, z) + Pos(x, D - depth / 2 + 0.01, z) * Rot(
        -90, 0, 0
    ) * Cone(bore / 2, head / 2, depth)


def port(panel):
    window = Pos(USB_X, USB_Z) * RectangleRounded(13.2, 7.6, 2.8)
    panel -= slab(window, (RIM - 1, D + 1))
    for side in (-1, 1):
        x = USB_X + side * USB_PITCH / 2
        panel -= countersink(x, USB_Z, 2.8, 5.4)
    return panel


def coupon():
    return port(slab(Pos(USB_X, USB_Z) * RectangleRounded(32, 16, 3), (RIM, D)))


def shelf(x, y, z, width, depth, strap, gap):
    # Printed growing out of the rear panel. Thread soft retaining bands
    # through the end slots before installing either board or dummy.
    tray = box((x - 2, x + width + 2), (y - 4, RIM + 0.1), (z - 2, z))
    for edge in (x - 1.8, x + width + FIT):
        tray += box((edge, edge + 1.5), (y - 0.5, RIM + 0.1), (z - 0.1, z + 3))
    for at in strap:
        for start in (y - 2.5, y + depth + 0.4):
            tray -= box((at - gap / 2, at + gap / 2), (start, start + 1.6), (z - 3, z + 1))
    return tray


def back():
    panel = slab(case.outline(), (RIM, D))
    panel = chamfer(panel.faces().sort_by(Axis.Y)[-1].edges(), 1.6)
    panel = port(panel)
    for side in (-1, 1):
        x = side * case.COLUMN_X
        for z in (case.COLUMN_LOW, case.COLUMN_HIGH):
            panel -= countersink(x, z, case.CLEAR, case.HEAD)
        edge = case.W / 2 - case.WALL - FIT
        panel += box(sorted((side * edge, side * (edge - 1.6))), (RIM - 3, RIM + 0.1), (32, 68))
    panel = case._amplifier(panel)
    for x in range(0, 36, 5):
        panel -= slab(case.pill(x, 61, 2.2, 21), (RIM - 1, D + 1))
    for x in range(-4, 27, 5):
        panel -= slab(case.pill(x, 16, 2.2, 9), (RIM - 1, D + 1))

    # Board lies across the case. Leave room at the right for the angled USB lead.
    tray = shelf(-34, 21, 8.5, *BOARD[:2], (-14, 18), 4)
    tray -= box((28, 31), (26, 42), (8.5, 12))
    panel += tray
    panel += shelf(-16, 19, 32, *CELL[:2], (-7, 21), 8)
    # Two slots for cable strain relief, independent of the battery straps.
    for x in (5, 12):
        panel -= box((x, x + 2), (39, 43), (29, 33))
    return panel


def components():
    length, width, thick = BOARD
    pcb = box((-34, -34 + length), (21, 21 + width), (10.5, 10.5 + thick))
    pcb += box((-34, 26), (23, 45), (10.5 + thick, 15.5))
    length, width, thick = CELL
    return {
        "T8-S3 envelope": pcb,
        "right angle plug": box((28, 40), (28, 40), (10.6, 16.6)),
        "USB socket": box((USB_X - 7, USB_X + 7), (34, RIM), (USB_Z - 4, USB_Z + 4))
        + box((USB_X - 13, USB_X + 13), (RIM - 2, RIM), (USB_Z - 4, USB_Z + 4)),
        "cell dummy": box((-16, -16 + length), (19, 19 + width), (33, 33 + thick)),
        "amplifier": parts.amplifier(RIM),
    }


def validate(fixed, moving):
    problems = []
    for name, part in moving.items():
        for other, obstacle in fixed.items():
            for distance in range(0, 37, 3):
                if check.overlap(Pos(0, distance, 0) * part, obstacle) > check.TOUCHING:
                    problems.append(f"{name} hits {other} at {distance} mm travel")
                    break
    for (a, one), (b, two) in itertools.combinations(moving.items(), 2):
        limit = 12 if (a, b) in check.PRESSED else check.TOUCHING
        if check.overlap(one, two) > limit:
            problems.append(f"{a} hits {b}")
    if check.overlap(moving["back"], parts.usb_plug()) > check.TOUCHING:
        problems.append("USB plug hits panel")
    return problems


def write_step(shape, filename):
    path = CAD / "step" / filename
    export_step(shape, path)
    # OpenCascade adds padding after some context records.
    path.write_bytes(b"\n".join(line.rstrip() for line in path.read_bytes().splitlines()) + b"\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    fixed = {
        name: make()
        for name, (make, _) in case.PARTS.items()
        if name not in ("back", "keeper", "amp_clamp")
    }
    moving = {"back": back(), "amp_clamp": case.amp_clamp(), **components()}
    heads = check.screws()
    problems = validate(
        {**fixed, **check.bought()["body"], **heads["body"]},
        {**moving, "amp screw": heads["back"]["amp screw 0"]},
    )
    problems += check.dock({"body": fixed["body"], "back": moving["back"]}, case.dock())
    with tempfile.TemporaryDirectory() as temp:
        files = {}
        for name, part in (("back", moving["back"]), ("usb_coupon", coupon())):
            flat = on_bed(part, case.BACK_DOWN)
            path = Path(temp) / f"yamper_v2_{name}.stl"
            export_stl(flat, path, tolerance=0.03, angular_tolerance=0.2)
            mesh = trimesh.load(path)
            problems += check.printable(name, mesh)
            files[path.name] = flat
            print(name, mesh.extents.round(2), "mm")
        if problems:
            raise SystemExit("\n".join(problems))
        if not args.check:
            for filename, shape in files.items():
                (CAD / "stl" / filename).write_bytes((Path(temp) / filename).read_bytes())
                write_step(shape, filename.replace(".stl", ".step"))
            assembly = {**fixed, **moving, **check.bought()["body"]}
            for label, shape in assembly.items():
                shape.label = label
            write_step(Compound(children=list(assembly.values())), "yamper_v2_fit.step")
    print("V2 envelope, drawer travel, dock, USB plug and mesh checks passed.")


if __name__ == "__main__":
    main()
