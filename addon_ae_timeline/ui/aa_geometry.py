"""Pure-Python mesh builders for anti-aliased lines and circles.

Lines are drawn as thin triangle strips whose outer edges fade to alpha 0 (a 1px feather), which
gives smooth edges on every GPU backend without relying on deprecated line-smoothing state.
"""

from __future__ import annotations

import math

RGBA = tuple[float, float, float, float]
Point = tuple[float, float]

MAX_MITER = 2.5


def _dedupe(points: list[Point] | tuple[Point, ...]) -> list[Point]:
    out: list[Point] = []
    for p in points:
        if not out or abs(p[0] - out[-1][0]) > 1e-6 or abs(p[1] - out[-1][1]) > 1e-6:
            out.append((float(p[0]), float(p[1])))
    return out


def build_polyline_mesh(
    points: list[Point] | tuple[Point, ...],
    color: RGBA,
    width: float = 1.5,
    feather: float = 1.0,
) -> tuple[list[Point], list[RGBA], list[tuple[int, int, int]]]:
    """Return (vertices, colors, triangle indices) of an anti-aliased polyline."""
    pts = _dedupe(points)
    n = len(pts)
    if n < 2:
        return [], [], []

    half = max(0.05, width * 0.5)
    inner = max(0.0, half - feather * 0.5)
    outer = half + feather * 0.5

    seg_normals: list[Point] = []
    for i in range(n - 1):
        dx, dy = pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]
        length = math.hypot(dx, dy)
        seg_normals.append((-dy / length, dx / length))

    r, g, b, a = color
    clear = (r, g, b, 0.0)
    verts: list[Point] = []
    cols: list[RGBA] = []
    for i in range(n):
        if i == 0:
            nx, ny = seg_normals[0]
            miter = 1.0
        elif i == n - 1:
            nx, ny = seg_normals[-1]
            miter = 1.0
        else:
            n1, n2 = seg_normals[i - 1], seg_normals[i]
            mx, my = n1[0] + n2[0], n1[1] + n2[1]
            ml = math.hypot(mx, my)
            if ml < 1e-6:
                nx, ny, miter = n1[0], n1[1], 1.0
            else:
                nx, ny = mx / ml, my / ml
                miter = min(MAX_MITER, 1.0 / max(0.3, nx * n1[0] + ny * n1[1]))
        px, py = pts[i]
        for offset, col in ((-outer, clear), (-inner, color), (inner, color), (outer, clear)):
            verts.append((px + nx * offset * miter, py + ny * offset * miter))
            cols.append(col)

    indices: list[tuple[int, int, int]] = []
    for i in range(n - 1):
        a0, b0 = 4 * i, 4 * (i + 1)
        for k in range(3):
            indices.append((a0 + k, a0 + k + 1, b0 + k + 1))
            indices.append((a0 + k, b0 + k + 1, b0 + k))
    return verts, cols, indices


def build_circle_mesh(
    cx: float,
    cy: float,
    radius: float,
    color: RGBA,
    segments: int = 16,
    feather: float = 1.0,
) -> tuple[list[Point], list[RGBA], list[tuple[int, int, int]]]:
    """Filled circle with a faded rim; vertices: center, inner ring, outer ring."""
    segments = max(6, segments)
    r, g, b, a = color
    clear = (r, g, b, 0.0)
    verts: list[Point] = [(cx, cy)]
    cols: list[RGBA] = [color]
    inner_r = max(0.0, radius - feather * 0.5)
    outer_r = radius + feather * 0.5
    for i in range(segments):
        ang = 2.0 * math.pi * i / segments
        verts.append((cx + math.cos(ang) * inner_r, cy + math.sin(ang) * inner_r))
        cols.append(color)
    for i in range(segments):
        ang = 2.0 * math.pi * i / segments
        verts.append((cx + math.cos(ang) * outer_r, cy + math.sin(ang) * outer_r))
        cols.append(clear)

    indices: list[tuple[int, int, int]] = []
    for i in range(segments):
        j = (i + 1) % segments
        indices.append((0, 1 + i, 1 + j))
        indices.append((1 + i, 1 + segments + i, 1 + segments + j))
        indices.append((1 + i, 1 + segments + j, 1 + j))
    return verts, cols, indices
