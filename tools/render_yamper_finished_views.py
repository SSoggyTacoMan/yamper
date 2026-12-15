#!/usr/bin/env python3
"""Render opaque finished Yamper views from real CAD geometry."""

from __future__ import annotations

import math
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

import cadquery as cq
import numpy as np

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
RENDER_DIR = ROOT / "renders"


@dataclass
class RenderPart:
    name: str
    shape: cq.Workplane
    color: tuple[int, int, int]


def move(shape: cq.Workplane, center: tuple[float, float, float]) -> cq.Workplane:
    return shape.translate(center)


def finished_parts(back_cover: bool = True, open_back: bool = False) -> list[RenderPart]:
    parts: list[RenderPart] = []
    parts.append(RenderPart("front shell", make_front_shell(), (92, 146, 28)))
    if back_cover:
        parts.append(RenderPart("back cover", make_back_cover(), (72, 122, 22)))

    # Front-mounted exact STEP parts visible through front holes.
    parts.append(RenderPart("left OLED", move(imported_part("oled"), (-18, 16, 8)), (15, 42, 32)))
    parts.append(RenderPart("right OLED", move(imported_part("oled"), (18, 16, 8)), (15, 42, 32)))
    parts.append(RenderPart("speaker", move(imported_part("speaker", (90, 0, 0)), (0, -18, 9.5)), (34, 34, 32)))
    parts.append(RenderPart("button", move(imported_part("button", (90, 0, 0)), (0, 36.5, 24)), (178, 178, 170)))

    # Retainers and internal exact STEP parts. Mostly hidden in finished front view,
    # visible in open-back view.
    if open_back:
        parts.append(RenderPart("left OLED retainer", move(oled_retainer(), (-18, 16, 12)), (8, 8, 8)))
        parts.append(RenderPart("right OLED retainer", move(oled_retainer(), (18, 16, 12)), (8, 8, 8)))
        parts.append(RenderPart("speaker retainer", move(speaker_retainer(), (0, -18, 14)), (8, 8, 8)))
        parts.append(RenderPart("mic", move(imported_part("mic", (90, 0, 0)), (-36, -5, 8)), (18, 95, 58)))
        parts.append(RenderPart("mic retainer", move(mic_retainer(), (-36, -5, 12)), (8, 8, 8)))
        parts.append(RenderPart("amp clip", move(amp_clip(), (32, -12, 21)), (8, 8, 8)))
        parts.append(RenderPart("MAX98357A amp", move(imported_part("amp", (90, 0, 0)), (32, -12, 25)), (18, 90, 50)))
        parts.append(RenderPart("standoffs", move(standoff_stack(), (0, -9, 44.5)), (205, 200, 178)))
        parts.append(RenderPart("PiSugar", move(pisugar(), (0, -9, 47.5)), (44, 44, 44)))
        parts.append(RenderPart("Raspberry Pi Zero 2 WH", move(imported_part("pi", (90, 0, 0)), (0, -9, 42)), (18, 92, 40)))

    return parts


def camera_basis(eye, target, up):
    eye = np.array(eye, dtype=float)
    target = np.array(target, dtype=float)
    up = np.array(up, dtype=float)
    forward = target - eye
    forward = forward / np.linalg.norm(forward)
    right = np.cross(forward, up)
    right = right / np.linalg.norm(right)
    true_up = np.cross(right, forward)
    true_up = true_up / np.linalg.norm(true_up)
    return eye, target, right, true_up, forward


def collect_mesh(parts: list[RenderPart], tolerance: float = 0.7):
    meshes = []
    all_points = []
    for part in parts:
        verts, tris = part.shape.val().tessellate(tolerance)
        v = np.array([[p.x, p.y, p.z] for p in verts], dtype=float)
        f = np.array(tris, dtype=np.int32)
        meshes.append((part, v, f))
        all_points.append(v)
    return meshes, np.vstack(all_points)


def fit_camera(points, eye, target, up, width, height, margin=0.86):
    _, _, right, true_up, _ = camera_basis(eye, target, up)
    centered = points - np.array(target, dtype=float)
    sx = centered @ right
    sy = centered @ true_up
    scale = min(width * margin / (sx.max() - sx.min()), height * margin / (sy.max() - sy.min()))
    return scale


def rasterize(parts: list[RenderPart], out_path: Path, eye, target, up, width=1200, height=900):
    meshes, points = collect_mesh(parts)
    eye_v, target_v, right, true_up, forward = camera_basis(eye, target, up)
    scale = fit_camera(points, eye, target, up, width, height)
    bg = np.zeros((height, width, 3), dtype=np.uint8)
    bg[:] = np.array([246, 246, 242], dtype=np.uint8)
    zbuf = np.full((height, width), np.inf, dtype=np.float64)
    img = bg.copy()

    light = np.array([-0.35, -0.45, 0.82], dtype=float)
    light /= np.linalg.norm(light)

    for part, vertices, faces in meshes:
        rel = vertices - target_v
        px = (rel @ right) * scale + width / 2
        py = height / 2 - (rel @ true_up) * scale
        depth = (vertices - eye_v) @ forward
        screen = np.column_stack([px, py, depth])

        face_centers = vertices[faces].mean(axis=1)
        order = np.argsort((face_centers - eye_v) @ forward)[::-1]
        base = np.array(part.color, dtype=float)

        for idx in order:
            tri = faces[idx]
            p = screen[tri]
            x0 = max(int(np.floor(p[:, 0].min())), 0)
            x1 = min(int(np.ceil(p[:, 0].max())), width - 1)
            y0 = max(int(np.floor(p[:, 1].min())), 0)
            y1 = min(int(np.ceil(p[:, 1].max())), height - 1)
            if x1 <= x0 or y1 <= y0:
                continue

            a, b, c = p
            denom = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
            if abs(denom) < 1e-8:
                continue

            ys, xs = np.mgrid[y0 : y1 + 1, x0 : x1 + 1]
            w0 = ((b[1] - c[1]) * (xs - c[0]) + (c[0] - b[0]) * (ys - c[1])) / denom
            w1 = ((c[1] - a[1]) * (xs - c[0]) + (a[0] - c[0]) * (ys - c[1])) / denom
            w2 = 1.0 - w0 - w1
            mask = (w0 >= -0.001) & (w1 >= -0.001) & (w2 >= -0.001)
            if not np.any(mask):
                continue

            z = w0 * a[2] + w1 * b[2] + w2 * c[2]
            region = zbuf[y0 : y1 + 1, x0 : x1 + 1]
            update = mask & (z < region)
            if not np.any(update):
                continue

            va, vb, vc = vertices[tri]
            normal = np.cross(vb - va, vc - va)
            norm = np.linalg.norm(normal)
            if norm > 0:
                normal = normal / norm
            ndotl = abs(float(normal @ light))
            shade = 0.44 + 0.56 * ndotl
            color = np.clip(base * shade, 0, 255).astype(np.uint8)
            img_region = img[y0 : y1 + 1, x0 : x1 + 1]
            img_region[update] = color
            region[update] = z[update]

    add_floor_shadow(img)
    write_png(img, out_path)


def add_floor_shadow(img: np.ndarray) -> None:
    h, w, _ = img.shape
    yy, xx = np.mgrid[0:h, 0:w]
    cx, cy = w * 0.52, h * 0.83
    rx, ry = w * 0.29, h * 0.055
    shadow = ((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2
    mask = shadow <= 1.0
    strength = (1.0 - shadow[mask]) * 0.10
    img[mask] = np.clip(img[mask].astype(float) * (1.0 - strength[:, None]), 0, 255).astype(np.uint8)


def write_png(img: np.ndarray, out_path: Path) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        ppm = Path(tmp) / "render.ppm"
        ppm.write_bytes(f"P6\n{img.shape[1]} {img.shape[0]}\n255\n".encode("ascii") + img.tobytes())
        subprocess.run(["sips", "-s", "format", "png", str(ppm), "--out", str(out_path)], check=True, stdout=subprocess.DEVNULL)


def main() -> None:
    RENDER_DIR.mkdir(parents=True, exist_ok=True)
    rasterize(
        finished_parts(back_cover=True, open_back=False),
        RENDER_DIR / "yamper_finished_printed_opaque.png",
        eye=(120, -160, 92),
        target=(0, 0, 25),
        up=(0, 0, 1),
    )
    rasterize(
        finished_parts(back_cover=False, open_back=True),
        RENDER_DIR / "yamper_open_back_components_exact_step.png",
        eye=(118, 142, 96),
        target=(0, 0, 28),
        up=(0, 0, 1),
    )


if __name__ == "__main__":
    main()
