#!/usr/bin/env python3
"""Export render-only STL parts from supplied STEP electronics."""

from __future__ import annotations

import shutil
from pathlib import Path

import cadquery as cq

from build_yamper_cad_assembly import imported_part


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "renders" / "stl_parts"
SRC_STL = ROOT / "hardware" / "cad" / "stl"


def export_shape(name: str, shape: cq.Workplane) -> None:
    cq.exporters.export(shape, str(OUT / f"{name}.stl"), exportType="STL", tolerance=0.18, angularTolerance=0.15)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for source, dest in [
        ("yamper_v11_front_shell_fused.stl", "front_shell.stl"),
        ("yamper_v11_back_cover_with_pisugar_power_slot.stl", "back_cover.stl"),
        ("yamper_v11_oled_retainer_print_2x.stl", "oled_retainer_pair.stl"),
        ("yamper_v11_3525_speaker_retainer.stl", "speaker_retainer.stl"),
        ("yamper_v11_round_inmp441_mic_retainer.stl", "mic_retainer.stl"),
        ("yamper_v11_max98357a_clip.stl", "amp_clip.stl"),
    ]:
        shutil.copyfile(SRC_STL / source, OUT / dest)

    export_shape("left_oled_exact_step", imported_part("oled").translate((-18, 16, 8)))
    export_shape("right_oled_exact_step", imported_part("oled").translate((18, 16, 8)))
    export_shape("speaker_exact_step", imported_part("speaker", (90, 0, 0)).translate((0, -18, 9.5)))
    export_shape("button_exact_step", imported_part("button", (90, 0, 0)).translate((0, 36.5, 24)))
    export_shape(
        "button_exact_step_exterior",
        imported_part("button", (90, 0, 0))
        .rotate((0, 0, 0), (1, 0, 0), 180)
        .translate((0, 45, 24)),
    )
    export_shape("mic_exact_step", imported_part("mic", (90, 0, 0)).translate((-36, -5, 8)))
    export_shape("amp_exact_step", imported_part("amp", (90, 0, 0)).translate((32, -12, 25)))
    export_shape("raspberry_pi_zero_2_wh_exact_step", imported_part("pi", (90, 0, 0)).translate((0, -9, 42)))


if __name__ == "__main__":
    main()
