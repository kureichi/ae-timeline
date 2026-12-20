"""Blender 5.x GPU 2D drawing primitives and BLF text helpers."""

from __future__ import annotations

import blf
import gpu
from gpu_extras.batch import batch_for_shader

from .theme import RGBA

_SHADER_2D = None


def get_uniform_shader():
    """Lazily fetch Blender 5.x built-in UNIFORM_COLOR shader."""
    global _SHADER_2D
    if _SHADER_2D is None:
        _SHADER_2D = gpu.shader.from_builtin("UNIFORM_COLOR")
    return _SHADER_2D


def draw_rect(x: float, y: float, w: float, h: float, color: RGBA) -> None:
    """Draw a filled 2D rectangle."""
    if w <= 0.0 or h <= 0.0:
        return
    shader = get_uniform_shader()
    verts = (
        (x, y),
        (x + w, y),
        (x + w, y + h),
        (x, y + h),
    )
    indices = ((0, 1, 2), (0, 2, 3))
    batch = batch_for_shader(shader, "TRIS", {"pos": verts}, indices=indices)
    shader.bind()
    shader.uniform_float("color", color)
    batch.draw(shader)


def draw_rect_outline(x: float, y: float, w: float, h: float, color: RGBA) -> None:
    """Draw a 1px rectangle border."""
    if w <= 0.0 or h <= 0.0:
        return
    shader = get_uniform_shader()
    verts = (
        (x, y),
        (x + w, y),
        (x + w, y),
        (x + w, y + h),
        (x + w, y + h),
        (x, y + h),
        (x, y + h),
        (x, y),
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


def draw_poly_filled(verts: tuple[tuple[float, float], ...], color: RGBA) -> None:
    """Draw a convex polygon fan (used for playhead shield, disclosure arrows, diamonds)."""
    if len(verts) < 3:
        return
    shader = get_uniform_shader()
    batch = batch_for_shader(shader, "TRI_FAN", {"pos": verts})
    shader.bind()
    shader.uniform_float("color", color)
    batch.draw(shader)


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
