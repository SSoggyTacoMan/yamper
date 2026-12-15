#!/usr/bin/env python3
"""Blender render from printable shell STL and exact STEP-derived component STL."""

from __future__ import annotations

import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector


ROOT = Path(__file__).resolve().parents[1]
PARTS = ROOT / "renders" / "stl_parts"

COLORS = {
    "front_shell": (0.52, 0.72, 0.20, 1),
    "back_cover": (0.46, 0.64, 0.16, 1),
    "button": (0.72, 0.72, 0.68, 1),
    "oled": (0.02, 0.26, 0.13, 1),
    "speaker": (0.13, 0.13, 0.12, 1),
    "mic": (0.04, 0.30, 0.16, 1),
    "amp": (0.04, 0.30, 0.16, 1),
    "raspberry": (0.06, 0.46, 0.20, 1),
    "retainer": (0.01, 0.01, 0.01, 1),
}


def material(name, color):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = color
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = color
    bsdf.inputs["Roughness"].default_value = 0.72
    if "button" in name:
        bsdf.inputs["Metallic"].default_value = 0.55
        bsdf.inputs["Roughness"].default_value = 0.32
    return mat


def color_for(filename):
    n = filename.lower()
    for key, color in COLORS.items():
        if key in n:
            return color
    return (0.18, 0.18, 0.18, 1)


def import_stl(path: Path):
    before = set(bpy.context.scene.objects)
    if hasattr(bpy.ops.wm, "stl_import"):
        bpy.ops.wm.stl_import(filepath=str(path))
    else:
        bpy.ops.import_mesh.stl(filepath=str(path))
    new_objs = [o for o in bpy.context.scene.objects if o not in before]
    mat = material(path.stem, color_for(path.name))
    for obj in new_objs:
        obj.name = path.stem
        obj.data.materials.append(mat)
        obj.rotation_euler.rotate_axis("X", math.radians(90))
    return new_objs


def look_at(obj, target):
    direction = Vector(target) - obj.location
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def scene_bounds():
    mins = Vector((float("inf"), float("inf"), float("inf")))
    maxs = Vector((float("-inf"), float("-inf"), float("-inf")))
    for obj in bpy.context.scene.objects:
        if obj.type != "MESH":
            continue
        for corner in obj.bound_box:
            world = obj.matrix_world @ Vector(corner)
            mins.x = min(mins.x, world.x)
            mins.y = min(mins.y, world.y)
            mins.z = min(mins.z, world.z)
            maxs.x = max(maxs.x, world.x)
            maxs.y = max(maxs.y, world.y)
            maxs.z = max(maxs.z, world.z)
    return mins, maxs


def setup_render(out_path: Path, view: str):
    mins, maxs = scene_bounds()
    center = (mins + maxs) / 2
    dims = maxs - mins
    size = max(dims.x, dims.y, dims.z)

    bpy.context.scene.world = bpy.context.scene.world or bpy.data.worlds.new("World")
    bpy.context.scene.world.color = (1, 1, 0.98)
    bpy.ops.object.light_add(type="AREA", location=(center.x - size, center.y - size, center.z + size * 1.5))
    key = bpy.context.object
    key.data.energy = 1700
    key.data.size = size * 1.25
    bpy.ops.object.light_add(type="POINT", location=(center.x + size, center.y + size, center.z + size))
    bpy.context.object.data.energy = 350

    floor_size = size * 2.4
    bpy.ops.mesh.primitive_plane_add(size=floor_size, location=(center.x, center.y, mins.z - 0.5))
    floor = bpy.context.object
    floor.data.materials.append(material("matte_floor", (0.90, 0.90, 0.86, 1)))

    if view == "front":
        direction = Vector((0.55, 1.6, 0.45)).normalized()
        ortho = size * 1.38
    elif view == "back":
        direction = Vector((0.75, 1.55, 0.55)).normalized()
        ortho = size * 1.25
    else:
        direction = Vector((0.55, 1.6, 0.42)).normalized()
        ortho = size * 1.15

    bpy.ops.object.camera_add(location=center + direction * size * 2.5)
    cam = bpy.context.object
    look_at(cam, center)
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = ortho
    bpy.context.scene.camera = cam

    scene = bpy.context.scene
    scene.render.engine = "BLENDER_WORKBENCH"
    scene.display.shading.light = "STUDIO"
    scene.display.shading.color_type = "MATERIAL"
    scene.display.shading.show_shadows = True
    scene.display.shading.shadow_intensity = 0.35
    scene.render.resolution_x = 1800
    scene.render.resolution_y = 1300
    scene.render.filepath = str(out_path)
    scene.render.image_settings.file_format = "PNG"
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "Medium High Contrast"


def main():
    args = sys.argv[sys.argv.index("--") + 1 :]
    out_path = Path(args[0])
    scene_name = args[1]

    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete()

    closed = [
        "front_shell.stl",
        "back_cover.stl",
        "left_oled_exact_step.stl",
        "right_oled_exact_step.stl",
        "speaker_exact_step.stl",
        "button_exact_step_exterior.stl",
    ]
    open_back = [
        "front_shell.stl",
        "left_oled_exact_step.stl",
        "right_oled_exact_step.stl",
        "speaker_exact_step.stl",
        "button_exact_step_exterior.stl",
        "mic_exact_step.stl",
        "amp_exact_step.stl",
        "raspberry_pi_zero_2_wh_exact_step.stl",
    ]
    files = closed if scene_name == "closed" else open_back
    for filename in files:
        import_stl(PARTS / filename)

    setup_render(out_path, "front" if scene_name == "closed" else "back")
    bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    main()
