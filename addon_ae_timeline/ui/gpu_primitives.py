"""Blender 5.x GPU 2D drawing primitives, AE vector icons, and BLF text helpers."""

from __future__ import annotations

import math

import blf
import gpu
from gpu_extras.batch import batch_for_shader

from .theme import RGBA

_SHADER_2D = None
_SHADER_SMOOTH = None


def get_uniform_shader():
    """Lazily fetch Blender 5.x built-in UNIFORM_COLOR shader."""
    global _SHADER_2D
    if _SHADER_2D is None:
        _SHADER_2D = gpu.shader.from_builtin("UNIFORM_COLOR")
    return _SHADER_2D


def get_smooth_shader():
    """Lazily fetch Blender 5.x built-in SMOOTH_COLOR shader."""
    global _SHADER_SMOOTH
    if _SHADER_SMOOTH is None:
        _SHADER_SMOOTH = gpu.shader.from_builtin("SMOOTH_COLOR")
    return _SHADER_SMOOTH


def draw_rect(x: float, y: float, w: float, h: float, color: RGBA) -> None:
    """Draw a filled 2D rectangle."""
    if w <= 0.0 or h <= 0.0:
        return
    shader = get_uniform_shader()
    verts = ((x, y), (x + w, y), (x + w, y + h), (x, y + h))
    indices = ((0, 1, 2), (0, 2, 3))
    batch = batch_for_shader(shader, "TRIS", {"pos": verts}, indices=indices)
    shader.bind()
    shader.uniform_float("color", color)
    batch.draw(shader)


def draw_rect_gradient_v(
    x: float,
    y: float,
    w: float,
    h: float,
    color_bottom: RGBA,
    color_top: RGBA,
) -> None:
    """Draw a filled 2D rectangle with a smooth vertical gradient."""
    if w <= 0.0 or h <= 0.0:
        return
    shader = get_smooth_shader()
    verts = ((x, y), (x + w, y), (x + w, y + h), (x, y + h))
    colors = (color_bottom, color_bottom, color_top, color_top)
    indices = ((0, 1, 2), (0, 2, 3))
    batch = batch_for_shader(shader, "TRIS", {"pos": verts, "color": colors}, indices=indices)
    shader.bind()
    batch.draw(shader)


def draw_rect_outline(x: float, y: float, w: float, h: float, color: RGBA) -> None:
    """Draw a 1px rectangle border."""
    if w <= 0.0 or h <= 0.0:
        return
    shader = get_uniform_shader()
    verts = (
        (x, y), (x + w, y),
        (x + w, y), (x + w, y + h),
        (x + w, y + h), (x, y + h),
        (x, y + h), (x, y),
    )
    batch = batch_for_shader(shader, "LINES", {"pos": verts})
    shader.bind()
    shader.uniform_float("color", color)
    batch.draw(shader)


def draw_line(x1: float, y1: float, x2: float, y2: float, color: RGBA, width: float = 1.0) -> None:
    """Draw a 2D line segment."""
    shader = get_uniform_shader()
    gpu.state.line_width_set(width)
    batch = batch_for_shader(shader, "LINES", {"pos": ((x1, y1), (x2, y2))})
    shader.bind()
    shader.uniform_float("color", color)
    batch.draw(shader)


def draw_polyline(points: list[tuple[float, float]] | tuple[tuple[float, float], ...], color: RGBA, width: float = 1.0) -> None:
    """Draw connected line segments."""
    if len(points) < 2:
        return
    shader = get_uniform_shader()
    gpu.state.line_width_set(width)
    batch = batch_for_shader(shader, "LINE_STRIP", {"pos": points})
    shader.bind()
    shader.uniform_float("color", color)
    batch.draw(shader)


def draw_poly_filled(verts: tuple[tuple[float, float], ...], color: RGBA) -> None:
    """Draw a convex polygon fan."""
    if len(verts) < 3:
        return
    shader = get_uniform_shader()
    batch = batch_for_shader(shader, "TRI_FAN", {"pos": verts})
    shader.bind()
    shader.uniform_float("color", color)
    batch.draw(shader)


def draw_circle_filled(cx: float, cy: float, radius: float, color: RGBA, segments: int = 12) -> None:
    """Draw a small filled circle."""
    verts = [(cx, cy)]
    for i in range(segments + 1):
        ang = (2.0 * math.pi * i) / segments
        verts.append((cx + math.cos(ang) * radius, cy + math.sin(ang) * radius))
    draw_poly_filled(tuple(verts), color)


def draw_diamond(cx: float, cy: float, radius: float, color: RGBA) -> None:
    """Draw a keyframe diamond."""
    verts = (
        (cx, cy + radius),
        (cx + radius, cy),
        (cx, cy - radius),
        (cx - radius, cy),
    )
    draw_poly_filled(verts, color)


def draw_icon_eye(cx: float, cy: float, active: bool, color_on: RGBA, color_off: RGBA) -> None:
    """Draw an AE-style eye visibility icon centered at (cx, cy)."""
    col = color_on if active else color_off
    top_arc = ((cx - 5.5, cy), (cx - 2.5, cy + 3.2), (cx + 2.5, cy + 3.2), (cx + 5.5, cy))
    bot_arc = ((cx - 5.5, cy), (cx - 2.5, cy - 3.2), (cx + 2.5, cy - 3.2), (cx + 5.5, cy))
    draw_polyline(top_arc, col, width=1.2)
    draw_polyline(bot_arc, col, width=1.2)
    if active:
        draw_circle_filled(cx, cy, 1.8, col, segments=8)


def draw_icon_stopwatch(cx: float, cy: float, active: bool) -> None:
    """Draw an AE-style stopwatch icon centered at (cx, cy)."""
    col = (0.290, 0.639, 1.0, 1.0) if active else (0.50, 0.50, 0.50, 1.0)
    pts = []
    for i in range(13):
        ang = (2.0 * math.pi * i) / 12
        pts.append((cx + math.cos(ang) * 4.5, cy + math.sin(ang) * 4.5))
    draw_polyline(pts, col, width=1.1)
    draw_line(cx, cy + 4.5, cx, cy + 6.5, col, width=1.5)
    draw_line(cx, cy, cx + 2.5, cy + 2.0, col, width=1.1)


def draw_icon_graph(cx: float, cy: float, active: bool) -> None:
    """Draw an AE-style Graph Editor curve icon."""
    col = (0.290, 0.639, 1.0, 1.0) if active else (0.72, 0.72, 0.72, 1.0)
    pts = (
        (cx - 6.0, cy - 4.0),
        (cx - 2.5, cy + 3.5),
        (cx + 2.5, cy - 2.0),
        (cx + 6.0, cy + 4.0),
    )
    draw_polyline(pts, col, width=1.4)
    draw_rect(cx - 7.0, cy - 5.0, 2.5, 2.5, col)
    draw_rect(cx + 4.5, cy + 2.5, 2.5, 2.5, col)


def draw_icon_search(cx: float, cy: float, color: RGBA) -> None:
    """Draw a magnifying glass icon."""
    pts = []
    for i in range(11):
        ang = (2.0 * math.pi * i) / 10
        pts.append((cx + math.cos(ang) * 3.8, cy + 1.0 + math.sin(ang) * 3.8))
    draw_polyline(pts, color, width=1.2)
    draw_line(cx + 2.7, cy - 1.7, cx + 5.8, cy - 4.8, color, width=1.4)


def draw_text(
    text: str,
    x: float,
    y: float,
    size: int = 11,
    color: RGBA = (0.85, 0.85, 0.85, 1.0),
    font_id: int = 0,
) -> None:
    """Draw 2D text using Blender 5.x blf API."""
    blf.size(font_id, size)
    blf.position(font_id, x, y, 0.0)
    blf.color(font_id, *color)
    blf.draw(font_id, text)


def measure_text_width(text: str, size: int = 11, font_id: int = 0) -> float:
    """Measure rendered text width in pixels."""
    blf.size(font_id, size)
    w, _ = blf.dimensions(font_id, text)
    return float(w)
