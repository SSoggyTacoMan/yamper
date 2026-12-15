#!/usr/bin/env python3
"""Blender render entrypoint for Yamper GLTF scenes."""

from __future__ import annotations

import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector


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


def color_management():
    bpy.context.scene.view_settings.view_transform = "Standard"
    bpy.context.scene.view_settings.look = "Medium High Contrast"
    bpy.context.scene.view_settings.exposure = 0
    bpy.context.scene.view_settings.gamma = 1


def strengthen_materials():
    for mat in bpy.data.materials:
        mat.use_nodes = True
        bsdf = mat.node_tree.nodes.get("Principled BSDF")
        if not bsdf:
            continue
        if "shell" in mat.name.lower() or "cover" in mat.name.lower():
            bsdf.inputs["Roughness"].default_value = 0.72
            bsdf.inputs["Metallic"].default_value = 0.0
        elif "button" in mat.name.lower():
            bsdf.inputs["Roughness"].default_value = 0.32
            bsdf.inputs["Metallic"].default_value = 0.55
        else:
            bsdf.inputs["Roughness"].default_value = 0.58


def add_lighting(center, size):
    world = bpy.context.scene.world or bpy.data.worlds.new("World")
    bpy.context.scene.world = world
    world.color = (1.0, 1.0, 0.98)

    bpy.ops.object.light_add(type="AREA", location=(center.x - size, center.y + size * 1.4, center.z + size * 1.8))
    key = bpy.context.object
    key.name = "large softbox"
    key.data.energy = 1200
    key.data.size = size * 1.2

    bpy.ops.object.light_add(type="POINT", location=(center.x + size, center.y + size, center.z + size * 0.8))
    fill = bpy.context.object
    fill.name = "small fill"
    fill.data.energy = 220


def add_floor(mins, maxs):
    center = (mins + maxs) / 2
    width = max((maxs - mins).x, (maxs - mins).y) * 2.4
    bpy.ops.mesh.primitive_plane_add(size=width, location=(center.x, center.y, mins.z - 0.5))
    plane = bpy.context.object
    plane.name = "matte warm floor"
    mat = bpy.data.materials.new("warm off white floor")
    mat.diffuse_color = (0.78, 0.78, 0.72, 1)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.78, 0.78, 0.72, 1)
    bsdf.inputs["Roughness"].default_value = 0.85
    plane.data.materials.append(mat)


def render(gltf_path: Path, out_path: Path, view: str):
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete()

    bpy.ops.import_scene.gltf(filepath=str(gltf_path))
    for obj in bpy.context.scene.objects:
        if obj.type == "MESH":
            obj.rotation_euler.rotate_axis("X", math.radians(90))
    strengthen_materials()

    mins, maxs = scene_bounds()
    center = (mins + maxs) / 2
    dims = maxs - mins
    size = max(dims.x, dims.y, dims.z)

    add_floor(mins, maxs)
    add_lighting(center, size)

    if view == "front":
        direction = Vector((1.05, 1.65, 0.62)).normalized()
        ortho = size * 1.38
    elif view == "front_direct":
        direction = Vector((0.0, 1.0, 0.12)).normalized()
        ortho = size * 1.12
    elif view == "front_direct_neg":
        direction = Vector((0.0, -1.0, 0.12)).normalized()
        ortho = size * 1.12
    else:
        direction = Vector((1.05, -1.65, 0.75)).normalized()
        ortho = size * 1.45

    bpy.ops.object.camera_add(location=center + direction * size * 2.4)
    cam = bpy.context.object
    look_at(cam, center)
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = ortho
    bpy.context.scene.camera = cam

    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.eevee.taa_render_samples = 96
    scene.render.resolution_x = 1800
    scene.render.resolution_y = 1300
    scene.render.film_transparent = False
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = str(out_path)
    color_management()
    bpy.ops.render.render(write_still=True)


def main():
    args = sys.argv[sys.argv.index("--") + 1 :]
    render(Path(args[0]), Path(args[1]), args[2])


if __name__ == "__main__":
    main()
