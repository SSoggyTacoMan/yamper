"""Pack the parts that you can see for the 3D model on the website.

    python build.py --check --render-to /tmp/yamper-render
    python web.py /tmp/yamper-render site/web/parts.json

Whole numbers of 0.005 mm and shared corners, which is a quarter of the size of the STL files.
"""

import base64
import json
import sys

import numpy as np
import trimesh

VISIBLE = ("body", "back", "button", "knob", "OLED_left", "OLED_right", "speaker", "microphone")
# What you see through the holes: without it, the case looks empty.
VISIBLE += ("Pi", "PiSugar", "battery", "GPIO_wires", "amplifier", "encoder")


def pack(array: np.ndarray) -> str:
    return base64.b64encode(array.tobytes()).decode()


source, target = sys.argv[1:3]
packed = {}
for name in VISIBLE:
    mesh = trimesh.load(f"{source}/{name}.stl")
    mesh.merge_vertices()
    corners = np.round(mesh.vertices * 200)
    assert np.abs(corners).max() < 32767 and len(corners) < 65536, name
    packed[name] = {"v": pack(corners.astype("<i2")), "f": pack(mesh.faces.astype("<u2"))}
    print(f"{name}: {len(mesh.faces)} triangles")
with open(target, "w") as file:
    json.dump(packed, file)
