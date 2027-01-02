"""Pictures for the documentation. Runs inside Blender:

python build.py --check --render-to /tmp/yamper-render     # see build.py
python -m yamper --render-face /tmp/yamper-render/face     # in software/, for the eyes
blender --background --python render.py -- /tmp/yamper-render hardware/images
"""

import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

SOURCE, TARGET = (Path(p).resolve() for p in sys.argv[sys.argv.index("--") + 1 :][:2])

BODY, BACK, CLAMP = (0.80, 0.21, 0.05), (0.80, 0.21, 0.05), (0.85, 0.80, 0.68)
KNOB = (0.90, 0.82, 0.66)
DOCK = (0.85, 0.80, 0.68)
METAL, BLACK, WIRE = (0.55, 0.55, 0.57), (0.015, 0.015, 0.018), (0.12, 0.12, 0.13)
COLORS = {
    "body": BODY, "back": BACK, "eye_clamp": CLAMP, "speaker_clamp": CLAMP, "mic_clamp": CLAMP,
    "amp_clamp": CLAMP, "keeper": CLAMP, "dock": DOCK, "knob": KNOB, "encoder": METAL, "button": METAL, "speaker": BLACK, "OLED_left": (0.03, 0.07, 0.22),
    "OLED_right": (0.03, 0.07, 0.22), "microphone": (0.05, 0.05, 0.07), "Pi": (0.02, 0.22, 0.07),
    "PiSugar": BLACK, "battery": WIRE, "amplifier": (0.2, 0.05, 0.3), "GPIO_wires": WIRE,
}  # fmt: skip
OUTSIDE = ("body", "back", "button", "knob", "encoder")
FACE_PARTS = ("OLED_left", "OLED_right", "speaker", "microphone")
CLAMPS = ("eye_clamp", "speaker_clamp", "mic_clamp")
DRAWER = ("back", "Pi", "PiSugar", "battery", "amplifier", "amp_clamp", "keeper")
SHOTS = {
    # name: (direction to look from, distance, {part: moved along Y})
    "front": ((-0.42, -1, 0.22), 420, dict.fromkeys((*OUTSIDE, *FACE_PARTS), 0)),
    "back": ((0.45, 1, 0.3), 420, dict.fromkeys(OUTSIDE, 0)),
    "inside": ((0, 1, 0), 370, dict.fromkeys(("body", *FACE_PARTS, *CLAMPS), 0)),
    "drawer": ((-0.65, -1, 0.75), 400, dict.fromkeys(DRAWER, 0)),
    "dial": ((-0.35, -1, 1.25), 330, dict.fromkeys((*OUTSIDE, *FACE_PARTS), 0)),
    "docked": ((-0.75, -1, 0.45), 520, dict.fromkeys((*OUTSIDE, *FACE_PARTS, "dock"), 0)),
    "exploded": (
        (-1, -0.75, 0.5),
        760,
        {
            "body": -75, "button": -75, "encoder": -75, "knob": -75, **dict.fromkeys(FACE_PARTS, -5), **dict.fromkeys(CLAMPS, 22),
            "keeper": 48, **dict.fromkeys(("Pi", "PiSugar", "battery"), 72), "amp_clamp": 78,
            "amplifier": 98, "back": 130,
        },
    ),
}  # fmt: skip

V2_SHOTS = {
    "v2-back": ((0.63, 1, 0.35), 420, dict.fromkeys(OUTSIDE, 0)),
    "v2-drawer": (
        (0.56, -1, 0.72),
        405,
        dict.fromkeys(
            (
                "back",
                "amp_clamp",
                "amplifier",
                "pcb",
                "pins",
                "headers",
                "chips",
                "socket",
                "mount_0",
                "mount_1",
                "mount_2",
            ),
            0,
        ),
    ),
}
COLORS.update(
    {
        "pcb": (0.015, 0.14, 0.13),
        "pins": (0.88, 0.58, 0.22),
        "socket": METAL,
        "headers": BLACK,
        "chips": BLACK,
        "mount_0": CLAMP,
        "mount_1": CLAMP,
        "mount_2": CLAMP,
    }
)


def material(name, color, metallic=0.0, roughness=0.55, picture=None):
    item = bpy.data.materials.new(name)
    item.use_nodes = True
    shader = item.node_tree.nodes["Principled BSDF"]
    shader.inputs["Base Color"].default_value = (*color, 1)
    shader.inputs["Metallic"].default_value = metallic
    shader.inputs["Roughness"].default_value = roughness
    if picture:
        image = item.node_tree.nodes.new("ShaderNodeTexImage")
        image.image = bpy.data.images.load(str(picture))
        image.interpolation = "Closest"
        links = item.node_tree.links
        links.new(image.outputs["Color"], shader.inputs["Emission Color"])
        shader.inputs["Emission Strength"].default_value = 2.5
    return item


def screens():
    """The real picture from the software on both displays."""
    sheet = SOURCE / "face" / "idle_happy.png"
    if not sheet.exists():
        return
    glow = material("screen", (0, 0, 0), picture=sheet)
    layout = json.loads((SOURCE / "screens.json").read_text())
    for centre, left in zip(layout["centres"], (0.0, 132 / 260), strict=True):
        bpy.ops.mesh.primitive_plane_add(size=1, location=centre)
        plane = bpy.context.object
        plane.scale = (*layout["size"], 1)
        plane.rotation_euler = (math.pi / 2, 0, 0)
        plane.data.materials.append(glow)
        for corner in plane.data.uv_layers[0].data:
            corner.uv.x = left + corner.uv.x * 128 / 260


def shot(name, direction, distance, moved):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    low, high = Vector((1e9,) * 3), Vector((-1e9,) * 3)
    for part, away in moved.items():
        bpy.ops.wm.stl_import(filepath=str(SOURCE / f"{part}.stl"))
        item = bpy.context.object
        item.location.y += away
        bpy.context.view_layer.update()
        for corner in item.bound_box:
            place = item.matrix_world @ Vector(corner)
            low = Vector(map(min, low, place))
            high = Vector(map(max, high, place))
        metallic = 0.9 if part in ("button", "encoder", "pins", "socket") else 0.0
        color = COLORS[part]
        if part.startswith("OLED_") and name in ("front", "dial", "docked"):
            color = (0, 0, 0)  # Only the glass is visible through the sockets.
        item.data.materials.append(material(part, color, metallic, 0.35 if metallic else 0.6))
    if name in ("front", "dial", "docked"):
        screens()

    middle = (low + high) / 2
    if name in ("front", "back", "dial", "docked", "v2-back", "v2-drawer"):
        bpy.ops.mesh.primitive_plane_add(size=4000, location=(0, 0, low.z - 0.5))
        bpy.context.object.data.materials.append(
            material("table", (0.86, 0.83, 0.77), roughness=0.9)
        )
    scene.world = bpy.data.worlds.new("world")
    scene.world.use_nodes = True
    scene.world.node_tree.nodes["Background"].inputs[0].default_value = (0.9, 0.88, 0.84, 1)
    scene.world.node_tree.nodes["Background"].inputs[1].default_value = 0.75

    toward = Vector(direction).normalized()
    camera = bpy.data.objects.new("camera", bpy.data.cameras.new("camera"))
    camera.data.lens = 85
    camera.data.clip_end = 5000
    camera.location = middle + toward * distance
    camera.rotation_euler = (-toward).to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(camera)
    scene.camera = camera
    sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
    sun.data.energy = 2.6
    sun.data.angle = 0.25
    light = (
        toward
        + Vector((-0.5, 0.0, 1.0))
        + camera.matrix_world.to_quaternion() @ Vector((-0.4, 0, 0))
    )
    sun.rotation_euler = light.to_track_quat("Z", "Y").to_euler()
    scene.collection.objects.link(sun)

    scene.render.engine = "CYCLES"
    scene.cycles.samples = 48
    scene.cycles.use_denoising = True
    scene.view_settings.view_transform = "AgX"
    scene.render.resolution_x, scene.render.resolution_y = 1200, 900
    scene.render.image_settings.file_format = "JPEG"
    scene.render.image_settings.quality = 88
    scene.render.filepath = str(TARGET / f"{name}.jpg")
    bpy.ops.render.render(write_still=True)


wanted = sys.argv[sys.argv.index("--") + 3 :] or SHOTS
for shot_name in wanted:
    shot(shot_name, *(V2_SHOTS if shot_name in V2_SHOTS else SHOTS)[shot_name])
