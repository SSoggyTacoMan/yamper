"""T8-S3 drawers: direct side USB for the bench or an extension for the V1 dock."""

import argparse
import itertools
import tempfile
from pathlib import Path

import breakout
import case
import check
import direct
import parts
import trimesh
from build import on_bed, plate
from build123d import (
    Axis,
    CenterArc,
    Color,
    Compound,
    Cone,
    Cylinder,
    FontStyle,
    Plane,
    Polygon,
    Pos,
    RectangleRounded,
    Rot,
    SlotArc,
    SlotOverall,
    Text,
    chamfer,
    export_step,
    export_stl,
    extrude,
    fillet,
)
from case import FIT, MID, MIN, RIM, USB_X, USB_Z, D, slab
from parts import box, rod

CAD = Path(__file__).resolve().parents[1]
BOARD = (direct.LENGTH, direct.WIDTH, direct.THICK)
BOARD_X, BOARD_Y, BOARD_Z = -36.5, 21, 10
CELL = (65, 35.5, 5.2)  # PKCELL LP503562 maximum pack dimensions, excluding leads.
CELL_X, CELL_Y, CELL_Z = -25, 13.75, 31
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


def board_shelf():
    x, y, z = BOARD_X, BOARD_Y, BOARD_Z - 2
    width, depth = BOARD[:2]
    end = x + width
    tray = box((x + 0.5, end + 2), (y - 4, RIM + 0.1), (z - 2, z))
    # Step over the left screw column to gain space for the plug on the right.
    lip = Polygon(
        (x + 2, z - 0.1),
        (x + 2, z + 0.5),
        (x - FIT, z + 1.6),
        (x - FIT, z + 3.5),
        (x - FIT - 1.5, z + 3.5),
        (x - FIT - 1.5, z + 2.8),
        (x + 0.5, z - 0.1),
        align=None,
    )
    tray += slab(lip, (y - 0.5, RIM + 0.1))
    tray += box((end + FIT, end + FIT + 1.5), (y - 0.5, RIM + 0.1), (z - 0.1, z + 3))
    for at in (-33, -4, 16):
        for start in (y - 2.5, y + depth + 0.4):
            tray -= Pos(at, start + 0.8, z - 3) * extrude(RectangleRounded(4, 1.6, 0.6), 4)
    return tray - box((end, end + 3), (26, 44), (z, z + 4))


def cell_dummy(margin=0, above=0):
    length, width, thick = CELL
    return box(
        (CELL_X - margin, CELL_X + length + margin),
        (CELL_Y - margin, CELL_Y + width + margin),
        (CELL_Z - margin, CELL_Z + thick + above),
    )


def cell_shelf():
    # There is no space for straps behind the pack. Run them along its length.
    left, right = CELL_X, CELL_X + CELL[0]
    z = CELL_Z - 1
    tray = box((left - 3.8, right + 3.8), (CELL_Y, RIM + 0.1), (z - 2, z))
    tray = fillet(tray.edges().filter_by(Axis.Z).sort_by(Axis.Y)[:2], 2)
    for x in (left - 2.4, right + 0.8):
        for y in (20, 36):
            tray -= Pos(x + 0.8, y + 3.5, z - 3) * extrude(RectangleRounded(1.6, 7, 0.6), 4)
    for x in (-5, 24):
        tray += box((x - 1, x + 1), (CELL_Y + 1, RIM + 0.1), (z - 6, z - 1))
    # Keep the cable tie off the underside of the dummy and behind the microphone.
    tray += box((-39, left - 3.5), (35, RIM + 0.1), (z - 2, z))
    for x in (-37.5, -32):
        tray -= box((x, x + 2), (39, 43), (z - 3, z + 1))
    return tray


def rear_panel(docked):
    panel = slab(case.outline(), (RIM, D))
    panel = chamfer(panel.faces().sort_by(Axis.Y)[-1].edges(), 1.6)
    if docked:
        panel = port(panel)
    for side in (-1, 1):
        x = side * case.COLUMN_X
        for z in (case.COLUMN_LOW, case.COLUMN_HIGH):
            panel -= countersink(x, z, case.CLEAR, case.HEAD)
        edge = case.W / 2 - case.WALL - FIT
        panel += box(sorted((side * edge, side * (edge - 1.6))), (RIM - 3, RIM + 0.1), (32, 68))
    panel = case._amplifier(panel) if docked else panel + direct.amp_mount()
    # A rising sun above the horizon. Keep a continuous web between adjacent cuts.
    through = (RIM - 1, D + 1)
    for radius in (4.5, 9, 13.5, 18):
        panel -= slab(SlotArc(CenterArc((17, 60), radius, 0, 180), 2.2), through)
    for row, width in enumerate((37, 34, 28, 18), 1):
        panel -= slab(Pos(17, 60 - row * 4.5) * SlotOverall(width, 2.2), through)
    if docked:
        for x in range(1, 34, 4):
            panel -= slab(case.pill(x, 16, 2.2, 10 - abs(x - 17) / 4), through)
    else:
        for x in range(-30, 31, 5):
            panel -= slab(case.pill(x, 6.8, 2.4, 6.4), through)
    mark = Text("yamper", font_size=8, font_style=FontStyle.BOLD)
    # OpenCascade may substitute a wider font on Linux. Limit the bridged area.
    if mark.area > 67:
        mark = mark.scale((67 / mark.area) ** 0.5)
    mark = Plane((-22, D - 0.4, 60), x_dir=(-1, 0, 0), z_dir=(0, 1, 0)) * mark
    return panel - extrude(mark, 1)


def back():
    return rear_panel(True) + board_shelf() + cell_shelf()


def components():
    length, width, thick = BOARD
    x, y, z = BOARD_X, BOARD_Y, BOARD_Z
    end = x + length
    pcb = box((x, end), (y, y + width), (z, z + thick))
    pcb += box((x, end - 2), (y + 2, y + width - 2), (z + thick, z + 5))
    return {
        "T8-S3 envelope": pcb,
        "right angle plug": box((end, end + 12), (30.5, 42.5), (z + 0.1, z + 6.1)),
        "USB socket": box((USB_X - 7, USB_X + 7), (34, RIM), (USB_Z - 4, USB_Z + 4))
        + box((USB_X - 13, USB_X + 13), (RIM - 2, RIM), (USB_Z - 4, USB_Z + 4)),
        "cell dummy": cell_dummy(),
        "amplifier": parts.amplifier(RIM),
    }


def installation(drawer, gauge):
    """Drop the bare board in first, then seat the pre-wired amplifier from the front."""
    problems = []
    for length in (62, 63):
        module = direct.components(extra=length - direct.LENGTH)
        amp = module.pop("amplifier")
        for name, item in module.items():
            for support, part in (("tray", drawer), ("gauge", gauge)):
                if check.overlap(item, part) > 0.01:
                    problems.append(f"{length} mm board: {name} hits {support}")
        for (a, one), (b, two) in itertools.combinations(module.items(), 2):
            if check.overlap(one, two) > 0.01:
                problems.append(f"{length} mm board: {a} hits {b}")
        for dz in range(1, 22):
            pcb = Pos(0, 0, dz) * module["T8-S3 envelope"]
            if check.overlap(pcb, drawer) > 0.01:
                problems.append(f"{length} mm board blocked {dz} mm above tray")
                break
        for dy in range(0, 37):
            insert = Pos(0, -dy, 0) * amp
            if any(check.overlap(insert, part) > 0.01 for part in (drawer, *module.values())):
                problems.append(f"Amp blocked {dy} mm before seat with {length} mm board")
                break
    if direct.plug().distance_to(gauge) < 0.75:
        problems.append("Hood blocked on the board gauge")
    return problems


def validate(fixed, moving, *, module=False):
    problems = []
    # Check extra clearance in motion without inflating the drawing or the print gauge.
    if "cell dummy" in moving:
        moving = {**moving, "cell dummy": cell_dummy(margin=0.5, above=2)}
    for name, part in moving.items():
        for other, obstacle in fixed.items():
            for distance in range(0, 43, 2):
                if check.overlap(Pos(0, distance, 0) * part, obstacle) > check.TOUCHING:
                    problems.append(f"{name} hits {other} at {distance} mm travel")
                    break
    for (a, one), (b, two) in itertools.combinations(moving.items(), 2):
        limit = 12 if (a, b) in check.PRESSED else check.TOUCHING
        if check.overlap(one, two) > limit:
            problems.append(f"{a} hits {b}")
    if "USB socket" in moving:
        if check.overlap(moving["back"], parts.usb_plug()) > check.TOUCHING:
            problems.append("USB plug hits panel")
        if moving["right angle plug"].distance_to(fixed["body"]) < 1:
            problems.append("Less than 1 mm between plug and corner column")
        if moving["USB socket"].distance_to(moving["T8-S3 envelope"]) < 1:
            problems.append("Less than 1 mm between socket and PCB components")
    else:
        problems += check.eyes(fixed)
        for (a, one), (b, two) in itertools.combinations(fixed.items(), 2):
            limit = 12 if (a, b) in check.PRESSED else check.TOUCHING
            if check.overlap(one, two) > limit:
                problems.append(f"{a} hits {b} in the assembled front")
        # The drawer travels unplugged. Check insertion separately, including the hood.
        hood = direct.plug()
        for name, part in {**fixed, **moving}.items():
            if name != "T8-S3 envelope" and hood.distance_to(part) < 0.75:
                problems.append(f"Side cable has less than 0.75 mm clearance to {name}")
        knob = fixed["knob"]
        if check.overlap(knob, fixed["encoder"]) > 0.01:
            problems.append("Shaft does not fit the knob")
        pressed = Pos(0, 0, -breakout.PRESS) * knob
        if check.overlap(pressed, fixed["body"]) > 0.01:
            problems.append("Knob hits well during press")
        if module:
            if check.overlap(pressed, fixed["encoder"]) > 0.01:
                problems.append("Breakout knob bottoms out on the bushing or nut")
            # Insert the dial without the cap or nut, then lift into the panel hole.
            hardware = breakout.encoder(nut=False)
            for dy, dz in [(d, -22) for d in range(26, 0, -1)] + [(0, z) for z in range(-22, 1)]:
                insert = Pos(0, dy, dz) * hardware
                for name, part in fixed.items():
                    if name not in ("encoder", "knob") and check.overlap(insert, part) > 0.01:
                        problems.append(f"Breakout hits {name} at Y+{dy}, Z{dz} during insertion")
                        break
                else:
                    continue
                break
        else:
            # The bare dial's shaft carries the printed knob, so only the rim
            # can bottom out: on the stationary bushing and nut below it.
            at = Pos(parts.DIAL_X, parts.DIAL_Y, case.DIAL_PANEL)
            bushing = at * Cylinder(3.5, direct.THREAD, align=(MID, MID, MIN))
            bushing += (
                Pos(0, 0, case.WELL_FLOOR)
                * at
                * Cylinder(parts.NUT_D / 2, 2.5, align=(MID, MID, MIN))
            )
            if check.overlap(pressed, bushing) > 0.01:
                problems.append("Knob rim bottoms out on the bushing or nut")
        for dy, dz in itertools.product((-0.7, 0.7), repeat=2):
            cable = Pos(0, dy, dz) * hood
            for part in (fixed["body"], moving["back"]):
                if check.overlap(cable, part) > 0.01:
                    problems.append(f"Side plug blocked at offsets Y{dy} Z{dz}")
    return problems


def write_step(shape, filename):
    path = CAD / "step" / filename
    export_step(shape, path)
    # OpenCascade adds padding after some context records.
    path.write_bytes(b"\n".join(line.rstrip() for line in path.read_bytes().splitlines()) + b"\n")


def assembly(components):
    colors = {
        "T8-S3 envelope": "#184E50",
        "amplifier": "#705090",
        "cell dummy": "#8498AD",
        "USB socket": "#474F56",
        "right angle plug": "#474F56",
        "side plug": "#474F56",
        "button": "#B8BBB8",
        "encoder": "#B8BBB8",
        "microphone": "#203941",
        "speaker": "#353337",
        "OLED left": "#193448",
        "OLED right": "#193448",
        "front headers": "#30353A",
        "rear headers": "#30353A",
    }
    for label, shape in components.items():
        shape.label = label
        shape.color = Color(
            colors.get(label, "#EA7844" if label in ("body", "back") else "#F4DEB7")
        )
    return Compound(children=list(components.values()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    exports = parser.add_mutually_exclusive_group()
    exports.add_argument("--direct-only", action="store_true", help="only export side USB files")
    exports.add_argument("--breakout-only", action="store_true", help="only export module variant")
    parser.add_argument(
        "--render-to", type=Path, help="write unturned direct USB parts for Blender"
    )
    args = parser.parse_args()
    fixed = {
        name: make()
        for name, (make, _) in case.PARTS.items()
        if name not in ("back", "keeper", "amp_clamp")
    }
    fixed.update(check.bought()["body"])
    moving = {"back": back(), "amp_clamp": case.amp_clamp(), **components()}
    bench = {
        **fixed,
        "body": direct.body(fixed["body"]),
        "knob": case.knob(direct.SHAFT, direct.THREAD, play=0.15),
        "button": direct.button(),
        "speaker": box((-17.5, 17.5), (parts.FACE, parts.FACE + 6.5), (13.5, 38.5)),
        "speaker leads": box((17.5, 24), (4, 7), (29, 32)),
        "encoder": parts.encoder(
            case.DIAL_PANEL, case.WELL_FLOOR, direct.SHAFT, direct.THREAD, (13, 13, 7)
        ),
    }
    drawer = {
        "back": rear_panel(False) + direct.tray(),
        "amp_clamp": Pos(0, direct.AMP_SHIFT, 0) * moving["amp_clamp"],
        **direct.components(),
    }
    heads = check.screws()
    gauge = direct.board_gauge()
    problems = installation(drawer["back"], gauge)
    modules = breakout.front(bench)
    for name, front, rear in (
        ("dock", fixed, moving),
        ("direct", bench, drawer),
        ("breakout", modules, drawer),
    ):
        screw = heads["back"]["amp screw 0"]
        screws = heads["body"].copy()
        if name != "dock":
            screw = Pos(0, direct.AMP_SHIFT, 0) * screw
        if name == "breakout":
            screws["mic screw 0"] = Pos(0, breakout.MIC_LIFT, 0) * screws["mic screw 0"]
        issues = validate(
            {**front, **screws}, {**rear, "amp screw": screw}, module=name == "breakout"
        )
        problems.extend(f"{name}: {issue}" for issue in issues)
    problems += check.dock({"body": fixed["body"], "back": moving["back"]}, case.dock())
    plugged = {**bench, **drawer, "side plug": direct.plug()}
    with tempfile.TemporaryDirectory() as temp:
        files = {}
        meshes = {}
        for name, part, turn in (
            ("back", moving["back"], case.BACK_DOWN),
            ("usb_coupon", coupon(), case.BACK_DOWN),
            ("lp503562_dummy", moving["cell dummy"], Rot(0, 0, 0)),
            ("direct_body", bench["body"], case.FACE_DOWN),
            ("direct_back", drawer["back"], case.BACK_DOWN),
            ("direct_coupon", direct.coupon(), Rot(0, 90, 0)),
            ("direct_board_gauge", gauge, Rot(0, 0, 0)),
            ("direct_face_gauge", case.fit_test(bench["body"]), case.FACE_DOWN),
            ("direct_controls", direct.controls_gauge(), Rot(0, 0, 0)),
            ("ec11_knob", bench["knob"], case.PARTS["knob"][1]),
            ("breakout_body", modules["body"], case.FACE_DOWN),
            ("breakout_controls", breakout.controls_gauge(modules["body"]), Rot(180, 0, 0)),
            ("breakout_mic", breakout.mic_gauge(modules["body"]), case.FACE_DOWN),
        ):
            flat = on_bed(part, turn)
            path = Path(temp) / f"yamper_v2_{name}.stl"
            export_stl(flat, path, tolerance=0.03, angular_tolerance=0.2)
            mesh = trimesh.load(path)
            meshes[name] = mesh
            problems += check.printable(name, mesh)
            if not flat.is_valid or len(flat.solids()) != 1:
                problems.append(f"{name} is not a valid single solid")
            files[path.name] = flat
            print(name, mesh.extents.round(2), "mm")
        small = [meshes["ec11_knob"]]
        for name in ("eye_clamp", "speaker_clamp", "mic_clamp", "amp_clamp"):
            small.append(trimesh.load(CAD / "stl" / f"yamper_v1_{name}.stl"))
        layout = plate([meshes["direct_back"], *small])
        if max(layout.extents[:2]) > check.BED - 10 or layout.body_count != 6:
            problems.append("Direct back and clamps must fit separately on the A1 mini")
        if problems:
            raise SystemExit("\n".join(problems))
        if args.render_to:
            args.render_to.mkdir(parents=True, exist_ok=True)
            for label, shape in {**plugged, **direct.illustration()}.items():
                export_stl(
                    shape, args.render_to / (label.replace(" ", "_") + ".stl"), tolerance=0.03
                )
        if not args.check:
            for filename, shape in files.items():
                if args.breakout_only and not filename.startswith("yamper_v2_breakout"):
                    continue
                if args.direct_only and not filename.startswith(
                    ("yamper_v2_direct", "yamper_v2_ec11", "yamper_v2_breakout")
                ):
                    continue
                (CAD / "stl" / filename).write_bytes((Path(temp) / filename).read_bytes())
                write_step(shape, filename.replace(".stl", ".step"))
            if not args.breakout_only:
                layout.export(CAD / "print-plates" / "yamper_v2_direct_back_and_clamps.stl")
                if not args.direct_only:
                    write_step(assembly({**fixed, **moving}), "yamper_v2_fit.step")
                write_step(assembly(plugged), "yamper_v2_direct_fit.step")
            write_step(assembly({**plugged, **modules}), "yamper_v2_breakout_fit.step")
    print("V2 envelope, drawer travel, dock, USB plug and mesh checks passed.")


if __name__ == "__main__":
    main()
