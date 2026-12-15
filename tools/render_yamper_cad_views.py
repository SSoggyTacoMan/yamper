#!/usr/bin/env python3
"""Render simple inspection PNGs from Yamper assembly manifest."""

from __future__ import annotations

import json
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "renders" / "yamper_assembly_manifest.json"

LABELS = {
    "front_shell_dark_lime_green_petg": "front shell",
    "back_cover_with_pisugar_access_slot": "back cover + slot",
    "oled_l_ssd1306_oled_module_imported_step": "left OLED",
    "oled_r_ssd1306_oled_module_imported_step": "right OLED",
    "speaker_35x25_4ohm_3w_imported_step": "35x25 speaker",
    "inmp441_i2s_microphone_imported_step": "INMP441 mic",
    "max98357a_i2s_amplifier_imported_step": "MAX98357A amp",
    "momentary_16mm_pushbutton_imported_reference_step": "16mm momentary button",
    "raspberry_pi_zero_2_wh_only_controller_imported_step": "Raspberry Pi Zero 2 WH",
    "pisugar_3_power_board_and_battery_not_microcontroller": "PiSugar power board",
}


def project(point: tuple[float, float, float]) -> tuple[float, float]:
    x, y, z = point
    u = (x - y) * math.cos(math.radians(30))
    v = (x + y) * math.sin(math.radians(30)) - z * 1.08
    return u, v


def corners(center, size):
    cx, cy, cz = center
    sx, sy, sz = (s / 2 for s in size)
    return [
        (cx - sx, cy - sy, cz - sz),
        (cx + sx, cy - sy, cz - sz),
        (cx + sx, cy + sy, cz - sz),
        (cx - sx, cy + sy, cz - sz),
        (cx - sx, cy - sy, cz + sz),
        (cx + sx, cy - sy, cz + sz),
        (cx + sx, cy + sy, cz + sz),
        (cx - sx, cy + sy, cz + sz),
    ]


def shade(color, factor, alpha=None):
    r, g, b, a = color
    if alpha is None:
        alpha = a
    return (int(r * 255 * factor), int(g * 255 * factor), int(b * 255 * factor), int(alpha * 255))


def draw_box(layer, part, offset):
    pts3 = corners(part["center"], part["size"])
    pts = [(project(p)[0] + offset[0], project(p)[1] + offset[1]) for p in pts3]
    color = part["color"]
    alpha = 0.28 if "shell" in part["name"] else 0.42 if "back_cover" in part["name"] else color[3]
    faces = [
        ([0, 1, 2, 3], 0.72),
        ([0, 4, 5, 1], 0.95),
        ([1, 5, 6, 2], 0.84),
        ([2, 6, 7, 3], 0.65),
        ([3, 7, 4, 0], 0.78),
        ([4, 7, 6, 5], 1.08),
    ]
    draw = ImageDraw.Draw(layer, "RGBA")
    for face, factor in faces:
        poly = [pts[i] for i in face]
        draw.polygon(poly, fill=shade(color, factor, alpha), outline=(25, 25, 25, 95))


def fit_offset(parts, width, height):
    projected = []
    for part in parts:
        for point in corners(part["center"], part["size"]):
            projected.append(project(point))
    min_x = min(p[0] for p in projected)
    max_x = max(p[0] for p in projected)
    min_y = min(p[1] for p in projected)
    max_y = max(p[1] for p in projected)
    scale = min((width - 160) / (max_x - min_x), (height - 130) / (max_y - min_y))
    return scale, (width / 2 - (min_x + max_x) * scale / 2, height / 2 - (min_y + max_y) * scale / 2 + 18)


def scaled_part(part, scale):
    out = dict(part)
    out["center"] = [v * scale for v in out["center"]]
    out["size"] = [max(v * scale, 2) for v in out["size"]]
    return out


def draw_labels(image, parts, offset, exploded):
    draw = ImageDraw.Draw(image, "RGBA")
    font = ImageFont.load_default()
    important = [p for p in parts if p["name"] in LABELS]
    important.sort(key=lambda p: p["center"][1], reverse=True)
    for i, part in enumerate(important):
        px, py = project(tuple(part["center"]))
        anchor = (px + offset[0], py + offset[1])
        side = -1 if i % 2 else 1
        if exploded:
            lx = anchor[0] + side * 110
            ly = anchor[1] + (i % 5 - 2) * 12
        else:
            lx = 50 if side < 0 else image.size[0] - 210
            ly = 86 + i * 34
        draw.line([anchor, (lx, ly + 8)], fill=(40, 40, 40, 150), width=1)
        draw.rounded_rectangle([lx - 6, ly - 4, lx + 190, ly + 20], radius=4, fill=(255, 255, 255, 218), outline=(40, 40, 40, 95))
        draw.text((lx, ly), LABELS[part["name"]], fill=(20, 20, 20, 255), font=font)


def render(kind, out_name, title):
    data = json.loads(MANIFEST.read_text(encoding="utf-8"))[kind]
    width, height = 1600, 1100
    image = Image.new("RGBA", (width, height), (248, 248, 244, 255))
    scale, offset = fit_offset(data, width, height)
    scaled = [scaled_part(p, scale) for p in data]
    draw = ImageDraw.Draw(image, "RGBA")
    draw.text((42, 34), title, fill=(20, 20, 20, 255), font=ImageFont.load_default())

    ordered = sorted(scaled, key=lambda p: (p["center"][0] + p["center"][1] + p["center"][2]))
    for part in ordered:
        layer = Image.new("RGBA", image.size, (0, 0, 0, 0))
        draw_box(layer, part, offset)
        image.alpha_composite(layer)

    draw_labels(image, scaled, offset, kind == "exploded")
    image.convert("RGB").save(ROOT / "renders" / out_name, quality=95)


def main():
    render("full", "yamper_full_assembly_components_inside.png", "Yamper assembled view, components inside")
    render("exploded", "yamper_exploded_view.png", "Yamper exploded assembly view")


if __name__ == "__main__":
    main()
