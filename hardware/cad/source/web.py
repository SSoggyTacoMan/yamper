"""Pack the parts that you can see for the 3D model on the website.

    python build.py --check --render-to /tmp/yamper-render
    python web.py /tmp/yamper-render site/web/parts.json

Whole numbers of 0.005 mm and shared corners, which is a quarter of the size of the STL files.
"""

import base64
import json
import sys
from pathlib import Path

import numpy as np
import trimesh

VISIBLE = ("body", "back", "button", "knob", "OLED_left", "OLED_right", "speaker", "microphone")
# What you see through the holes: without it, the case looks empty.
VISIBLE += ("Pi", "PiSugar", "battery", "GPIO_wires", "amplifier", "encoder")


def pack(array: np.ndarray) -> str:
    return base64.b64encode(array.tobytes()).decode()


def export_model(source: Path, target: Path) -> None:
    """Pack assembly coordinates and active screen rectangles together."""
    packed = {}
    for name in VISIBLE:
        mesh = trimesh.load(source / f"{name}.stl")
        mesh.merge_vertices()
        corners = np.round(mesh.vertices * 200)
        assert np.abs(corners).max() < 32767 and len(corners) < 65536, name
        packed[name] = {"v": pack(corners.astype("<i2")), "f": pack(mesh.faces.astype("<u2"))}
    screens = json.loads((source / "screens.json").read_text())
    target.write_text(json.dumps({"parts": packed, "screens": screens}))


if __name__ == "__main__":
    export_model(Path(sys.argv[1]), Path(sys.argv[2]))
