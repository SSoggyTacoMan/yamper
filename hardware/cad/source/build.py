"""Build the printable parts and site model from one assembly, and check that it all fits.

    uv run --no-project --python 3.12 --with-requirements hardware/cad/source/requirements.txt \\
        hardware/cad/source/build.py

``--check`` only checks and writes nothing.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

import case
import check
import numpy as np
import parts
import trimesh
import web
from build123d import Compound, Part, export_step, export_stl

CAD = Path(__file__).resolve().parents[1]
SITE_MODEL = CAD.parents[1] / "site/web/parts.json"
PREFIX = "yamper_v1_"
SPACE = 5.0


def on_bed(part: Part, turn) -> Part:
    turned = turn * part
    return case.Pos(0, 0, -turned.bounding_box().min.Z) * turned


def plate(meshes: list[trimesh.Trimesh]) -> trimesh.Trimesh:
    """Lay parts in rows on one plate, biggest first."""
    x = y = row = 0.0
    placed = []
    for mesh in sorted(meshes, key=lambda m: -m.extents[1]):
        copy = mesh.copy()
        if x and x + copy.extents[0] > check.BED - 10:
            x, y, row = 0.0, y + row + SPACE, 0.0
        copy.apply_translation(np.array([x, y, 0]) - copy.bounds[0])
        x += copy.extents[0] + SPACE
        row = max(row, copy.extents[1])
        placed.append(copy)
    return trimesh.util.concatenate(placed)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--render-to", type=Path, help="also write unturned parts for render.py")
    options = parser.parse_args()
    write = not options.check

    printed = {name: make() for name, (make, _) in case.PARTS.items()}
    flat = {name: on_bed(part, case.PARTS[name][1]) for name, part in printed.items()}
    flat["fit_test_face"] = on_bed(case.fit_test(printed["body"]), case.FACE_DOWN)
    stand = case.dock()
    flat["dock"] = on_bed(stand, case.Rot(0, 0, 0))

    folders = {kind: CAD / kind for kind in ("stl", "step", "print-plates")}
    if not write:
        folders["stl"] = Path(tempfile.mkdtemp(prefix="yamper-cad-"))
    meshes, facts, problems = {}, {}, []
    for name, part in flat.items():
        folders["stl"].mkdir(parents=True, exist_ok=True)
        file = folders["stl"] / f"{PREFIX}{name}.stl"
        export_stl(part, file, tolerance=0.03, angular_tolerance=0.2)
        mesh = meshes[name] = trimesh.load(file)
        problems += check.printable(name, mesh)
        facts[name] = {
            "file": f"stl/{file.name}",
            "size_mm": [round(float(v), 1) for v in mesh.extents],
            "volume_cm3": round(float(mesh.volume) / 1000, 1),
            "closed": bool(mesh.is_watertight),
        }
        if write:
            folders["step"].mkdir(parents=True, exist_ok=True)
            export_step(part, folders["step"] / f"{PREFIX}{name}.step")
    problems += check.fit(printed) + check.drawer(printed) + check.screw_tips()
    problems += check.eyes(printed) + check.dial() + check.dock(printed, stand)

    small = [meshes[name] for name in case.PARTS if name not in ("body", "back")]
    plates = {"1_body": [meshes["body"]], "2_back_and_small_parts": [meshes["back"], *small]}
    plates["3_dock"] = [meshes["dock"]]
    for name, content in plates.items():
        layout = plate(content)
        if max(layout.extents[:2]) > check.BED - 10:
            problems.append(f"plate {name} has less than 5 mm of bed margin")
        if write:
            folders["print-plates"].mkdir(parents=True, exist_ok=True)
            layout.export(folders["print-plates"] / f"{PREFIX}plate_{name}.stl")

    if write or options.render_to:
        bought = {name: part for group in check.bought().values() for name, part in group.items()}
        components = {**printed, **bought}
        if write:
            for name, part in components.items():
                part.label = name
            assembly = Compound(children=list(components.values()))
            export_step(assembly, folders["step"] / f"{PREFIX}assembly.step")
            (CAD / "metadata.json").write_text(json.dumps(facts, indent=1) + "\n")

        with tempfile.TemporaryDirectory() as temp:
            output = options.render_to or Path(temp)
            output.mkdir(parents=True, exist_ok=True)
            screens = {
                "size": parts.PICTURE,
                "centres": [
                    (side * parts.EYE_X, parts.FACE - 0.05, parts.EYE_Z) for side in (-1, 1)
                ],
            }
            (output / "screens.json").write_text(json.dumps(screens))
            for name, part in {**components, "dock": stand}.items():
                stem = name.replace(" ", "_")
                if options.render_to or stem in web.VISIBLE:
                    export_stl(part, output / f"{stem}.stl", tolerance=0.03, angular_tolerance=0.15)
            if write and not problems:
                web.export_model(output, SITE_MODEL)

    for problem in problems:
        print("PROBLEM:", problem)
    print(f"{len(facts)} parts, {len(problems)} problems")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
