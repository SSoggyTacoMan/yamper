#!/usr/bin/env python3
"""Build Yamper CAD assembly STEP files with CadQuery."""

from __future__ import annotations

import json
from dataclasses import dataclass, asdict
from pathlib import Path

import cadquery as cq


ROOT = Path(__file__).resolve().parents[1]
STEP_DIR = ROOT / "cad" / "step"
RENDER_DIR = ROOT / "renders"
MANIFEST = RENDER_DIR / "yamper_assembly_manifest.json"
REFERENCE_DIR = ROOT / "cad" / "reference_parts"

REFERENCE_MODELS = {
    "oled": "Display_OLED_0.96_128x64.step",
    "mic": "INMP441 I2S Microphone Module v15.step",
    "amp": "MAX98357A_3W_I2S_AMP v27.step",
    "pi": "Raspberry Pi Zero 2 W with 40 pin male connector v4.step",
    "speaker": "Small Square Speaker 4 ohm 3W 35×25 mm.step",
    "button": "metal_led_16mm_push_button_reference.step",
}
_IMPORT_CACHE: dict[tuple[str, tuple[float, float, float]], cq.Workplane] = {}


@dataclass
class Part:
    name: str
    center: tuple[float, float, float]
    size: tuple[float, float, float]
    color: tuple[float, float, float, float]
    kind: str = "box"
    label: str | None = None


def rounded_box(w: float, h: float, d: float, radius: float) -> cq.Workplane:
    solid = cq.Workplane("XY").box(w, h, d)
    if radius > 0:
        solid = solid.edges("|Z").fillet(radius)
    return solid


def board(w: float, h: float, t: float, hole_dx: float, hole_dy: float) -> cq.Workplane:
    body = rounded_box(w, h, t, 1.5)
    for x in (-hole_dx / 2, hole_dx / 2):
        for y in (-hole_dy / 2, hole_dy / 2):
            body = body.cut(cq.Workplane("XY").circle(1.25).extrude(t + 0.4).translate((x, y, -t / 2 - 0.2)))
    return body


def cylinder_z(diameter: float, height: float, facets: int = 48) -> cq.Workplane:
    return cq.Workplane("XY").circle(diameter / 2).extrude(height)


def cylinder_y(diameter: float, length: float, facets: int = 48) -> cq.Workplane:
    return cylinder_z(diameter, length, facets).rotate((0, 0, 0), (1, 0, 0), 90)


def imported_part(key: str, rotate: tuple[float, float, float] = (0, 0, 0)) -> cq.Workplane:
    cache_key = (key, rotate)
    if cache_key in _IMPORT_CACHE:
        return _IMPORT_CACHE[cache_key]

    path = REFERENCE_DIR / REFERENCE_MODELS[key]
    part = cq.importers.importStep(str(path))
    if rotate[0]:
        part = part.rotate((0, 0, 0), (1, 0, 0), rotate[0])
    if rotate[1]:
        part = part.rotate((0, 0, 0), (0, 1, 0), rotate[1])
    if rotate[2]:
        part = part.rotate((0, 0, 0), (0, 0, 1), rotate[2])

    bb = part.val().BoundingBox()
    centered = part.translate((-(bb.xmin + bb.xmax) / 2, -(bb.ymin + bb.ymax) / 2, -(bb.zmin + bb.zmax) / 2))
    _IMPORT_CACHE[cache_key] = centered
    return centered


def make_front_shell() -> cq.Workplane:
    wall = 2.6
    outer = rounded_box(104, 82.5, 52, 11).translate((0, 0, 26))
    inner = rounded_box(104 - 2 * wall, 82.5 - 2 * wall, 48, 8.5).translate((0, 0, 29))
    shell = outer.cut(inner)

    for x in (-18, 18):
        cut = rounded_box(24, 14, 8, 2.5).translate((x, 16, 2.5))
        shell = shell.cut(cut)

    for x in (-12, -6, 0, 6, 12):
        slot = rounded_box(3, 18, 8, 1.2).translate((x, -18, 2.5))
        shell = shell.cut(slot)

    for x in (-39, -36, -33):
        shell = shell.cut(cylinder_z(2.1, 8).translate((x, -5, -1)))

    button_cut = cylinder_y(16.3, 10).translate((0, 36.8, 24))
    shell = shell.cut(button_cut)

    for x in (-43, 43):
        for y in (-31, 31):
            post = cylinder_z(7.2, 42).translate((x, y, 7))
            hole = cylinder_z(3.1, 44).translate((x, y, 6))
            shell = shell.union(post.cut(hole))

    return shell


def make_back_cover() -> cq.Workplane:
    cover = rounded_box(102.5, 81, 3.2, 9).translate((0, 0, 55))
    lip = rounded_box(96, 74.5, 2.4, 7).translate((0, 0, 52.2))
    cover = cover.union(lip)

    slot = rounded_box(24, 8, 6, 1.5).translate((0, -27, 55))
    cover = cover.cut(slot)

    for x in (-43, 43):
        for y in (-31, 31):
            cover = cover.cut(cylinder_z(3.3, 8).translate((x, y, 51)))
            cover = cover.union(cylinder_z(6.2, 1.8).translate((x, y, 56)))

    return cover


def oled_module() -> cq.Workplane:
    pcb = board(27.8, 27.5, 1.6, 23, 23)
    screen = rounded_box(22, 12.5, 1.2, 1.2).translate((0, 2.5, -1.4))
    header = rounded_box(12, 2.6, 3.8, 0.4).translate((0, -12.8, 1.9))
    return pcb.union(screen).union(header)


def oled_retainer() -> cq.Workplane:
    frame = rounded_box(31.5, 31.5, 2.2, 2.0)
    window = rounded_box(24, 18, 3.0, 1.5)
    tabs = rounded_box(38, 5, 2.2, 1.0).translate((0, -17, 0))
    return frame.cut(window).union(tabs)


def speaker() -> cq.Workplane:
    body = rounded_box(35, 25, 6, 3.5)
    cone = cylinder_z(21, 1.5).translate((0, 0, -3.7))
    magnet = cylinder_z(14, 4).translate((0, 0, 3))
    return body.union(cone).union(magnet)


def speaker_retainer() -> cq.Workplane:
    frame = rounded_box(40, 30, 2.4, 3)
    opening = rounded_box(34, 24, 3.2, 2.5)
    return frame.cut(opening)


def mic_module() -> cq.Workplane:
    pcb = board(14, 18, 1.6, 10, 14)
    mic = cylinder_z(4.5, 1.4).translate((0, 2, -1.5))
    return pcb.union(mic)


def mic_retainer() -> cq.Workplane:
    ring = cylinder_z(18, 2.2)
    opening = cylinder_z(9, 3)
    tab = rounded_box(12, 5, 2.2, 1).translate((0, -10, 0))
    return ring.cut(opening).union(tab)


def amp_module() -> cq.Workplane:
    pcb = board(24, 18, 1.6, 20, 14)
    chip = rounded_box(5, 5, 1.2, 0.5).translate((0, 0, -1.4))
    terminal = rounded_box(10, 5, 4, 0.6).translate((0, -8.5, 1.3))
    return pcb.union(chip).union(terminal)


def amp_clip() -> cq.Workplane:
    base = rounded_box(28, 22, 2.2, 1.5)
    rail_l = rounded_box(3, 22, 5, 0.8).translate((-15, 0, 1.4))
    rail_r = rounded_box(3, 22, 5, 0.8).translate((15, 0, 1.4))
    return base.union(rail_l).union(rail_r)


def pi_zero() -> cq.Workplane:
    pcb = board(65, 30, 1.6, 58, 23)
    header = rounded_box(51, 5, 6, 0.5).translate((0, 12.5, -3.8))
    hdmi = rounded_box(8, 6, 3, 0.4).translate((-25, -15.5, -1.0))
    usb1 = rounded_box(7, 5, 3, 0.4).translate((4, -15.5, -1.0))
    usb2 = rounded_box(7, 5, 3, 0.4).translate((17, -15.5, -1.0))
    return pcb.union(header).union(hdmi).union(usb1).union(usb2)


def pisugar() -> cq.Workplane:
    board_shape = board(65, 30, 1.6, 58, 23)
    battery = rounded_box(50, 24, 5.8, 3).translate((0, 0, 3.7))
    usb = rounded_box(8, 6, 3, 0.4).translate((0, -16, -1.0))
    button = cylinder_z(4, 2).translate((18, -13, -1.2))
    return board_shape.union(battery).union(usb).union(button)


def pushbutton() -> cq.Workplane:
    barrel = cylinder_y(16, 22).translate((0, 0, 0))
    cap = cylinder_y(18, 4).translate((0, 13, 0))
    nut = cylinder_y(22, 3).translate((0, 5, 0))
    terminals = rounded_box(9, 9, 5, 0.6).translate((0, -13, 0))
    return barrel.union(cap).union(nut).union(terminals)


def standoff_stack() -> cq.Workplane:
    part = cq.Workplane("XY")
    for x in (-29, 29):
        for y in (-11.5, 11.5):
            part = part.union(cylinder_z(4.8, 9).translate((x, y, -4.5)))
    return part


def add(assembly: cq.Assembly, name: str, shape: cq.Workplane, center: tuple[float, float, float],
        color: tuple[float, float, float, float], offset: tuple[float, float, float] = (0, 0, 0)) -> Part:
    loc = cq.Location(cq.Vector(center[0] + offset[0], center[1] + offset[1], center[2] + offset[2]))
    assembly.add(shape, name=name, loc=loc, color=cq.Color(*color))
    bb = shape.val().BoundingBox()
    actual_center = (
        round((bb.xmin + bb.xmax) / 2 + loc.wrapped.Transformation().TranslationPart().X(), 3),
        round((bb.ymin + bb.ymax) / 2 + loc.wrapped.Transformation().TranslationPart().Y(), 3),
        round((bb.zmin + bb.zmax) / 2 + loc.wrapped.Transformation().TranslationPart().Z(), 3),
    )
    return Part(name, actual_center, bbox(shape), color)


def bbox(shape: cq.Workplane) -> tuple[float, float, float]:
    bb = shape.val().BoundingBox()
    return (round(bb.xlen, 3), round(bb.ylen, 3), round(bb.zlen, 3))


def build(exploded: bool = False) -> tuple[cq.Assembly, list[Part]]:
    asm = cq.Assembly(name="Yamper full assembly with components")
    parts: list[Part] = []
    off = {
        "front_shell": (0, 0, -22) if exploded else (0, 0, 0),
        "oled_l": (-8, 0, -12) if exploded else (0, 0, 0),
        "oled_r": (8, 0, -12) if exploded else (0, 0, 0),
        "oled_ret_l": (-14, 0, 10) if exploded else (0, 0, 0),
        "oled_ret_r": (14, 0, 10) if exploded else (0, 0, 0),
        "speaker": (0, -4, -14) if exploded else (0, 0, 0),
        "speaker_ret": (0, -8, 11) if exploded else (0, 0, 0),
        "mic": (-15, 0, -10) if exploded else (0, 0, 0),
        "mic_ret": (-24, 0, 9) if exploded else (0, 0, 0),
        "amp": (16, -4, 0) if exploded else (0, 0, 0),
        "amp_clip": (24, -8, 4) if exploded else (0, 0, 0),
        "button": (0, 14, 0) if exploded else (0, 0, 0),
        "pi": (0, 0, 22) if exploded else (0, 0, 0),
        "pisugar": (0, 0, 32) if exploded else (0, 0, 0),
        "standoffs": (0, 0, 26) if exploded else (0, 0, 0),
        "back": (0, 0, 42) if exploded else (0, 0, 0),
    }

    parts.append(add(asm, "front_shell_dark_lime_green_petg", make_front_shell(), (0, 0, 0), (0.32, 0.55, 0.08, 1), off["front_shell"]))
    parts.append(add(asm, "back_cover_with_pisugar_access_slot", make_back_cover(), (0, 0, 0), (0.28, 0.48, 0.08, 1), off["back"]))

    for key, x in (("oled_l", -18), ("oled_r", 18)):
        parts.append(add(asm, f"{key}_ssd1306_oled_module_imported_step", imported_part("oled"), (x, 16, 8), (0.02, 0.18, 0.07, 1), off[key]))
    for key, x in (("oled_ret_l", -18), ("oled_ret_r", 18)):
        parts.append(add(asm, f"{key}_black_retainer", oled_retainer(), (x, 16, 12), (0.02, 0.02, 0.02, 1), off[key]))

    parts.append(add(asm, "speaker_35x25_4ohm_3w_imported_step", imported_part("speaker", (90, 0, 0)), (0, -18, 9.5), (0.06, 0.06, 0.06, 1), off["speaker"]))
    parts.append(add(asm, "speaker_black_retainer", speaker_retainer(), (0, -18, 14), (0.02, 0.02, 0.02, 1), off["speaker_ret"]))
    parts.append(add(asm, "inmp441_i2s_microphone_imported_step", imported_part("mic", (90, 0, 0)), (-36, -5, 8), (0.02, 0.16, 0.08, 1), off["mic"]))
    parts.append(add(asm, "round_mic_black_retainer", mic_retainer(), (-36, -5, 12), (0.02, 0.02, 0.02, 1), off["mic_ret"]))
    parts.append(add(asm, "max98357a_i2s_amplifier_imported_step", imported_part("amp", (90, 0, 0)), (32, -12, 25), (0.08, 0.20, 0.10, 1), off["amp"]))
    parts.append(add(asm, "max98357a_black_clip", amp_clip(), (32, -12, 21), (0.02, 0.02, 0.02, 1), off["amp_clip"]))
    parts.append(add(asm, "momentary_16mm_pushbutton_imported_reference_step", imported_part("button", (90, 0, 0)), (0, 36.5, 24), (0.72, 0.72, 0.68, 1), off["button"]))
    parts.append(add(asm, "raspberry_pi_zero_2_wh_only_controller_imported_step", imported_part("pi", (90, 0, 0)), (0, -9, 42), (0.02, 0.34, 0.10, 1), off["pi"]))
    parts.append(add(asm, "pisugar_3_power_board_and_battery_not_microcontroller", pisugar(), (0, -9, 47.5), (0.12, 0.12, 0.12, 1), off["pisugar"]))
    parts.append(add(asm, "m2_5_pi_pisugar_standoff_stack", standoff_stack(), (0, -9, 44.5), (0.8, 0.8, 0.75, 1), off["standoffs"]))

    return asm, parts


def main() -> None:
    STEP_DIR.mkdir(parents=True, exist_ok=True)
    RENDER_DIR.mkdir(parents=True, exist_ok=True)

    full, full_parts = build(False)
    full.save(str(STEP_DIR / "yamper_full_assembly_with_components.step"), exportType="STEP")

    exploded, exploded_parts = build(True)
    exploded.save(str(STEP_DIR / "yamper_exploded_assembly.step"), exportType="STEP")

    MANIFEST.write_text(
        json.dumps({"full": [asdict(p) for p in full_parts], "exploded": [asdict(p) for p in exploded_parts]}, indent=2),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
