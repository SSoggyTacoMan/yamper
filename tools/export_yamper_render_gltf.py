#!/usr/bin/env python3
"""Export opaque Yamper render scenes as GLTF for Blender."""

from __future__ import annotations

from pathlib import Path

import cadquery as cq

from build_yamper_cad_assembly import (
    amp_clip,
    imported_part,
    make_back_cover,
    make_front_shell,
    mic_retainer,
    oled_retainer,
    pisugar,
    speaker_retainer,
    standoff_stack,
)


ROOT = Path(__file__).resolve().parents[1]
SCENE_DIR = ROOT / "renders" / "scenes"


def add(asm: cq.Assembly, name: str, shape: cq.Workplane, color, loc=(0, 0, 0)):
    asm.add(shape, name=name, loc=cq.Location(cq.Vector(*loc)), color=cq.Color(*color))


def closed_scene(include_back_cover: bool = True) -> cq.Assembly:
    asm = cq.Assembly(name="Yamper finished printed opaque")
    add(asm, "front_shell_dark_lime_green_petg", make_front_shell(), (0.34, 0.57, 0.10, 1))
    if include_back_cover:
        add(asm, "back_cover_dark_lime_green_petg", make_back_cover(), (0.28, 0.48, 0.08, 1))
    add(asm, "left_oled_imported_step", imported_part("oled"), (0.02, 0.20, 0.10, 1), (-18, 16, 8))
    add(asm, "right_oled_imported_step", imported_part("oled"), (0.02, 0.20, 0.10, 1), (18, 16, 8))
    add(asm, "speaker_imported_step", imported_part("speaker", (90, 0, 0)), (0.08, 0.08, 0.07, 1), (0, -18, 9.5))
    add(asm, "button_imported_step_reference", imported_part("button", (90, 0, 0)), (0.72, 0.72, 0.68, 1), (0, 36.5, 24))
    return asm


def open_back_scene() -> cq.Assembly:
    asm = closed_scene(include_back_cover=False)
    add(asm, "left_oled_retainer_black", oled_retainer(), (0.01, 0.01, 0.01, 1), (-18, 16, 12))
    add(asm, "right_oled_retainer_black", oled_retainer(), (0.01, 0.01, 0.01, 1), (18, 16, 12))
    add(asm, "speaker_retainer_black", speaker_retainer(), (0.01, 0.01, 0.01, 1), (0, -18, 14))
    add(asm, "mic_imported_step", imported_part("mic", (90, 0, 0)), (0.04, 0.30, 0.16, 1), (-36, -5, 8))
    add(asm, "mic_retainer_black", mic_retainer(), (0.01, 0.01, 0.01, 1), (-36, -5, 12))
    add(asm, "amp_clip_black", amp_clip(), (0.01, 0.01, 0.01, 1), (32, -12, 21))
    add(asm, "max98357a_imported_step", imported_part("amp", (90, 0, 0)), (0.04, 0.30, 0.16, 1), (32, -12, 25))
    add(asm, "m2_5_standoff_stack", standoff_stack(), (0.80, 0.78, 0.68, 1), (0, -9, 44.5))
    add(asm, "pisugar_power_board_modeled_from_reference", pisugar(), (0.14, 0.14, 0.14, 1), (0, -9, 47.5))
    add(asm, "raspberry_pi_zero_2_wh_imported_step", imported_part("pi", (90, 0, 0)), (0.04, 0.36, 0.16, 1), (0, -9, 42))
    return asm


def main() -> None:
    SCENE_DIR.mkdir(parents=True, exist_ok=True)
    closed_scene().save(str(SCENE_DIR / "yamper_finished_closed.gltf"), exportType="GLTF")
    open_back_scene().save(str(SCENE_DIR / "yamper_open_back_components.gltf"), exportType="GLTF")


if __name__ == "__main__":
    main()
