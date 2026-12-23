"""Blender 5.x GPU 2D drawing primitives, AE vector icons, and BLF text helpers."""

from __future__ import annotations

import math

import blf
import gpu
from gpu_extras.batch import batch_for_shader

from .aa_geometry import build_circle_mesh, build_polyline_mesh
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


def _draw_smooth_mesh(verts, cols, indices) -> None:
    if not verts:
        return
    shader = get_smooth_shader()
    batch = batch_for_shader(shader, "TRIS", {"pos": verts, "color": cols}, indices=indices)
    shader.bind()
    batch.draw(shader)


def draw_aa_polyline(points, color: RGBA, width: float = 1.5) -> None:
    """Anti-aliased polyline (smooth, non-jagged edges); needs alpha blending enabled."""
    _draw_smooth_mesh(*build_polyline_mesh(points, color, width))


def draw_aa_line(x1: float, y1: float, x2: float, y2: float, color: RGBA, width: float = 1.5) -> None:
    """Anti-aliased single line segment."""
    draw_aa_polyline(((x1, y1), (x2, y2)), color, width)


def draw_aa_circle(cx: float, cy: float, radius: float, color: RGBA) -> None:
    """Anti-aliased filled circle."""
    _draw_smooth_mesh(*build_circle_mesh(cx, cy, radius, color))


def draw_segments(verts, color: RGBA, width: float = 1.0) -> None:
    """Draw many independent line segments (pairs of points) in one batch."""
    if not verts:
        return
    shader = get_uniform_shader()
    gpu.state.line_width_set(width)
    batch = batch_for_shader(shader, "LINES", {"pos": verts})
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


def draw_ae_keyframe(cx: float, cy: float, interpolation: str, selected: bool) -> None:
    """Draw an AE-style keyframe icon (Linear diamond, Bezier hourglass, or Hold square)."""
    fill_col: RGBA = (0.62, 0.66, 0.72, 1.0) if selected else (0.64, 0.64, 0.64, 1.0)
    border_col: RGBA = (0.243, 0.608, 1.0, 1.0) if selected else (0.12, 0.12, 0.12, 1.0)
    border_w = 2.2 if selected else 1.2

    if interpolation == "BEZIER":
        # AE Easy Ease Hourglass (wider and chunkier)
        hw = 6.0
        hh = 6.0
        waist = 2.1
        top_tri = ((cx - hw, cy + hh), (cx + hw, cy + hh), (cx + waist, cy), (cx - waist, cy))
        bot_tri = ((cx - waist, cy), (cx + waist, cy), (cx + hw, cy - hh), (cx - hw, cy - hh))
        if selected:
            glow = (0.243, 0.608, 1.0, 0.95)
            pad = 1.8
            g_top = ((cx - hw - pad, cy + hh + pad), (cx + hw + pad, cy + hh + pad), (cx + waist + pad, cy), (cx - waist - pad, cy))
            g_bot = ((cx - waist - pad, cy), (cx + waist + pad, cy), (cx + hw + pad, cy - hh - pad), (cx - hw - pad, cy - hh - pad))
            draw_poly_filled(g_top, glow)
            draw_poly_filled(g_bot, glow)
        draw_poly_filled(top_tri, fill_col)
        draw_poly_filled(bot_tri, fill_col)
        outline = (
            (cx - hw, cy + hh), (cx + hw, cy + hh),
            (cx + waist, cy), (cx + hw, cy - hh),
            (cx - hw, cy - hh), (cx - waist, cy),
            (cx - hw, cy + hh),
        )
        draw_polyline(outline, border_col, width=border_w)
    elif interpolation == "CONSTANT":
        # AE Hold Square
        r = 5.2
        if selected:
            draw_rect(cx - r - 1.8, cy - r - 1.8, (r + 1.8) * 2.0, (r + 1.8) * 2.0, border_col)
        draw_rect(cx - r, cy - r, r * 2.0, r * 2.0, fill_col)
        draw_rect_outline(cx - r, cy - r, r * 2.0, r * 2.0, border_col)
    else:
        # AE Linear Diamond
        r = 6.0
        if selected:
            draw_diamond(cx, cy, r + 1.8, border_col)
        draw_diamond(cx, cy, r, fill_col)
        outline = (
            (cx, cy + r), (cx + r, cy), (cx, cy - r), (cx - r, cy), (cx, cy + r)
        )
        draw_polyline(outline, border_col, width=border_w)


def draw_icon_eye(cx: float, cy: float, active: bool, color_on: RGBA, color_off: RGBA) -> None:
    """Draw an AE-style eye visibility icon centered at (cx, cy)."""
    col = color_on if active else color_off
    top_arc = ((cx - 7.0, cy), (cx - 3.2, cy + 4.0), (cx + 3.2, cy + 4.0), (cx + 7.0, cy))
    bot_arc = ((cx - 7.0, cy), (cx - 3.2, cy - 4.0), (cx + 3.2, cy - 4.0), (cx + 7.0, cy))
    draw_polyline(top_arc, col, width=1.4)
    draw_polyline(bot_arc, col, width=1.4)
    if active:
        draw_circle_filled(cx, cy, 2.3, col, segments=10)


def draw_icon_stopwatch(cx: float, cy: float, active: bool) -> None:
    """Draw an AE-style stopwatch icon centered at (cx, cy)."""
    col = (0.290, 0.639, 1.0, 1.0) if active else (0.55, 0.55, 0.55, 1.0)
    pts = []
    for i in range(15):
        ang = (2.0 * math.pi * i) / 14
        pts.append((cx + math.cos(ang) * 5.8, cy - 0.5 + math.sin(ang) * 5.8))
    draw_polyline(pts, col, width=1.35)
    draw_line(cx - 1.8, cy + 7.2, cx + 1.8, cy + 7.2, col, width=1.6)
    draw_line(cx, cy + 5.3, cx, cy + 7.2, col, width=1.6)
    draw_line(cx, cy - 0.5, cx + 3.2, cy + 2.2, col, width=1.3)


def draw_icon_graph(cx: float, cy: float, active: bool) -> None:
    """Draw an AE-style Graph Editor curve icon."""
    col = (0.290, 0.639, 1.0, 1.0) if active else (0.76, 0.76, 0.76, 1.0)
    pts = (
        (cx - 7.5, cy - 5.0),
        (cx - 3.0, cy + 4.5),
        (cx + 3.0, cy - 2.5),
        (cx + 7.5, cy + 5.0),
    )
    draw_polyline(pts, col, width=1.6)
    draw_rect(cx - 8.5, cy - 6.0, 3.0, 3.0, col)
    draw_rect(cx + 5.5, cy + 3.5, 3.0, 3.0, col)


def draw_icon_chain(cx: float, cy: float, linked: bool) -> None:
    """Scale chain toggle: two interlocked links when linked, two separate ones when not."""
    col = (0.290, 0.639, 1.0, 1.0) if linked else (0.62, 0.62, 0.62, 1.0)
    overlap = 2.0 if linked else -1.5
    h = 2.6
    # left link
    l0, l1 = cx - 6.5, cx + overlap
    draw_polyline(((l0, cy - h), (l1, cy - h), (l1, cy + h), (l0, cy + h), (l0, cy - h)), col, width=1.4)
    # right link
    r0, r1 = cx - overlap, cx + 6.5
    draw_polyline(((r0, cy - h), (r1, cy - h), (r1, cy + h), (r0, cy + h), (r0, cy - h)), col, width=1.4)


def draw_icon_graph_auto_height(cx: float, cy: float, active: bool) -> None:
    """AE auto-height icon: a magnifying glass with up/down arrows on its left."""
    col = (0.290, 0.639, 1.0, 1.0) if active else (0.76, 0.76, 0.76, 1.0)
    # Magnifier on the right
    mx_, my_ = cx + 4.5, cy + 1.5
    ring = [(mx_ + math.cos(2.0 * math.pi * i / 12) * 3.8, my_ + math.sin(2.0 * math.pi * i / 12) * 3.8) for i in range(13)]
    draw_polyline(ring, col, width=1.3)
    draw_line(mx_ + 2.6, my_ - 2.6, mx_ + 5.6, my_ - 5.6, col, width=1.6)
    # Up and down arrows on the left
    ax = cx - 6.5
    draw_line(ax, cy - 5.5, ax, cy + 5.5, col, width=1.2)
    draw_poly_filled(((ax - 2.6, cy + 2.6), (ax + 2.6, cy + 2.6), (ax, cy + 6.2)), col)
    draw_poly_filled(((ax - 2.6, cy - 2.6), (ax + 2.6, cy - 2.6), (ax, cy - 6.2)), col)


def draw_icon_pickwhip(cx: float, cy: float, color: RGBA) -> None:
    """The spiral "rope" icon of After Effects' parent pick whip."""
    turns, steps = 2.25, 40
    points = []
    for i in range(steps + 1):
        t = i / steps
        angle = t * turns * math.tau
        radius = 1.0 + 4.8 * t
        points.append((cx + math.cos(angle) * radius, cy + math.sin(angle) * radius))
    draw_aa_polyline(points, color, width=1.2)


def draw_icon_chevron_down(cx: float, cy: float, color: RGBA) -> None:
    draw_aa_polyline(((cx - 3.5, cy + 1.75), (cx, cy - 1.75), (cx + 3.5, cy + 1.75)), color, width=1.3)


def draw_icon_search(cx: float, cy: float, color: RGBA) -> None:
    """Draw a magnifying glass icon."""
    pts = []
    for i in range(13):
        ang = (2.0 * math.pi * i) / 12
        pts.append((cx + math.cos(ang) * 4.6, cy + 1.2 + math.sin(ang) * 4.6))
    draw_polyline(pts, color, width=1.4)
    draw_line(cx + 3.2, cy - 2.0, cx + 7.0, cy - 5.8, color, width=1.6)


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
    # blf may leave the GPU blend state changed; re-enable alpha so translucent
    # shapes drawn afterwards (marquee, playhead box, bars) actually blend.
    gpu.state.blend_set("ALPHA")


def measure_text_width(text: str, size: int = 11, font_id: int = 0) -> float:
    """Measure rendered text width in pixels."""
    blf.size(font_id, size)
    w, _ = blf.dimensions(font_id, text)
    return float(w)
