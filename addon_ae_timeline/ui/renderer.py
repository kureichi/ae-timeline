"""Main 2D GPU draw handler renderer for the After Effects-style timeline."""

from __future__ import annotations

import bpy
import gpu

from ..core.layer_model import LayerItem, collect_scene_layers
from ..core.state import get_runtime_state
from ..core.time_math import (
    compute_ruler_step,
    format_timecode,
    frame_to_x,
    visible_frame_range,
)
from .gpu_primitives import (
    draw_line,
    draw_poly_filled,
    draw_rect,
    draw_rect_outline,
    draw_text,
    measure_text_width,
)
from .layout import Rect, TimelineLayout, compute_layout
from .theme import AETheme


def _set_scissor(rect: Rect) -> None:
    gpu.state.scissor_test_set(True)
    gpu.state.scissor_set(
        max(0, int(rect.x)),
        max(0, int(rect.y)),
        max(1, int(rect.w)),
        max(1, int(rect.h)),
    )


def _draw_top_bar(context: bpy.types.Context, layout: TimelineLayout, settings) -> None:
    tb = layout.top_bar
    draw_rect(tb.x, tb.y, tb.w, tb.h, AETheme.BG_HEADER)
    draw_line(tb.x, tb.y, tb.right, tb.y, AETheme.BORDER_DARK)

    # Top resize grip highlight
    rg = layout.resize_grip
    grip_color = AETheme.SPLITTER_HOVER if get_runtime_state().hovered_zone == "RESIZE_GRIP" else AETheme.BORDER_SUBTLE
    draw_line(rg.x, rg.top - 1.0, rg.right, rg.top - 1.0, grip_color, width=2.0)

    scene = context.scene
    fps = scene.render.fps / max(0.001, scene.render.fps_base)
    current_frame = scene.frame_current

    # Comp / Scene Tab
    tab_text = f"Comp: {scene.name}"
    draw_rect(tb.x + 8.0, tb.y + 3.0, 145.0, tb.h - 6.0, AETheme.BG_PANEL)
    draw_rect_outline(tb.x + 8.0, tb.y + 3.0, 145.0, tb.h - 6.0, AETheme.BORDER_SUBTLE)
    draw_text(tab_text[:20], tb.x + 16.0, tb.y + 9.0, size=11, color=AETheme.TEXT_PRIMARY)

    # AE Blue Timecode & Frame readout
    tc = format_timecode(current_frame, fps)
    draw_text(tc, tb.x + 170.0, tb.y + 8.0, size=13, color=AETheme.TEXT_ACCENT)
    draw_text(f"{current_frame}f  |  {fps:.2f} fps", tb.x + 262.0, tb.y + 9.0, size=11, color=AETheme.TEXT_SECONDARY)

    # Graph Editor Toggle Button
    gb = layout.graph_toggle_btn
    btn_col = AETheme.BTN_ACTIVE if settings.show_graph_editor else AETheme.BTN_BG
    draw_rect(gb.x, gb.y, gb.w, gb.h, btn_col)
    draw_rect_outline(gb.x, gb.y, gb.w, gb.h, AETheme.BORDER_SUBTLE)
    label = "Graph Editor"
    lw = measure_text_width(label, size=10)
    draw_text(label, gb.x + (gb.w - lw) * 0.5, gb.y + 6.0, size=10, color=AETheme.TEXT_PRIMARY)


def _draw_layer_header(layout: TimelineLayout) -> None:
    lh = layout.layer_header
    draw_rect(lh.x, lh.y, lh.w, lh.h, AETheme.BG_RULER)
    draw_line(lh.x, lh.y, lh.right, lh.y, AETheme.BORDER_DARK)

    # Column headers: Eye | # | Layer Name | Type
    y_text = lh.y + 11.0
    draw_text("V", lh.x + 10.0, y_text, size=10, color=AETheme.TEXT_SECONDARY)
    draw_text("#", lh.x + 30.0, y_text, size=10, color=AETheme.TEXT_SECONDARY)
    draw_text("Layer Name", lh.x + 56.0, y_text, size=10, color=AETheme.TEXT_SECONDARY)
    if lh.w > 230.0:
        draw_text("Type", lh.right - 64.0, y_text, size=10, color=AETheme.TEXT_SECONDARY)


def _draw_ruler(context: bpy.types.Context, layout: TimelineLayout, settings) -> None:
    ruler = layout.ruler
    draw_rect(ruler.x, ruler.y, ruler.w, ruler.h, AETheme.BG_RULER)
    draw_line(ruler.x, ruler.y, ruler.right, ruler.y, AETheme.BORDER_DARK)

    _set_scissor(ruler)
    scene = context.scene
    ppf = settings.pixels_per_frame
    scroll_x = settings.scroll_x

    # Work Area Bar (top strip of ruler)
    wa_x1 = frame_to_x(scene.frame_start, ruler.x, scroll_x, ppf)
    wa_x2 = frame_to_x(scene.frame_end, ruler.x, scroll_x, ppf)
    wa_left = max(ruler.x, wa_x1)
    wa_right = min(ruler.right, wa_x2)
    if wa_right > wa_left:
        draw_rect(wa_left, ruler.top - 9.0, wa_right - wa_left, 7.0, AETheme.WORK_AREA_BG)
        draw_rect(wa_left, ruler.top - 9.0, 4.0, 7.0, AETheme.WORK_AREA_HANDLE)
        draw_rect(wa_right - 4.0, ruler.top - 9.0, 4.0, 7.0, AETheme.WORK_AREA_HANDLE)

    # Frame Ticks & Labels
    start_f, end_f = visible_frame_range(ruler.x, ruler.w, scroll_x, ppf)
    major_step, subdivisions = compute_ruler_step(ppf)
    minor_step = max(1, major_step // subdivisions) if subdivisions > 1 else major_step

    first_tick = (start_f // minor_step) * minor_step
    for f in range(first_tick, end_f + 1, minor_step):
        tx = frame_to_x(f, ruler.x, scroll_x, ppf)
        if tx < ruler.x - 1.0 or tx > ruler.right + 1.0:
            continue
        is_major = (f % major_step == 0)
        tick_h = 10.0 if is_major else 5.0
        tick_col = AETheme.TICK_MAJOR if is_major else AETheme.TICK_MINOR
        draw_line(tx, ruler.y, tx, ruler.y + tick_h, tick_col)
        if is_major:
            draw_text(f"{f}", tx + 3.0, ruler.y + 12.0, size=10, color=AETheme.TEXT_SECONDARY)

    gpu.state.scissor_test_set(False)


def _draw_layers_and_tracks(
    context: bpy.types.Context,
    layout: TimelineLayout,
    layers: list[LayerItem],
    settings,
) -> None:
    state = get_runtime_state()
    lb = layout.layer_body
    tb = layout.track_body
    ppf = settings.pixels_per_frame
    scroll_x = settings.scroll_x
    scroll_y = settings.scroll_y

    # Subtle vertical frame grid in track body
    _set_scissor(tb)
    start_f, end_f = visible_frame_range(tb.x, tb.w, scroll_x, ppf)
    major_step, _ = compute_ruler_step(ppf)
    first_grid = (start_f // major_step) * major_step
    for f in range(first_grid, end_f + 1, major_step):
        gx = frame_to_x(f, tb.x, scroll_x, ppf)
        draw_line(gx, tb.y, gx, tb.top, AETheme.GRID_VERTICAL)
    gpu.state.scissor_test_set(False)

    cursor_y = lb.top + scroll_y
    for row_idx, layer in enumerate(layers):
        row_y = cursor_y - AETheme.ROW_HEIGHT
        cursor_y = row_y

        if row_y + AETheme.ROW_HEIGHT >= 0.0 and row_y <= lb.top:
            # Row background
            if layer.selected or layer.active:
                bg_col = AETheme.BG_ROW_SELECTED
            elif state.hovered_layer_name == layer.name:
                bg_col = AETheme.BG_ROW_HOVER
            else:
                bg_col = AETheme.BG_ROW_EVEN if row_idx % 2 == 0 else AETheme.BG_ROW_ODD

            # Left Layer Row
            _set_scissor(lb)
            draw_rect(lb.x, row_y, lb.w, AETheme.ROW_HEIGHT, bg_col)
            draw_line(lb.x, row_y, lb.right, row_y, AETheme.BORDER_DARK)

            # Visibility dot
            eye_col = AETheme.EYE_ON if layer.visible else AETheme.EYE_OFF
            draw_rect(lb.x + 10.0, row_y + 7.0, 8.0, 8.0, eye_col)

            # Layer index & color label swatch
            draw_text(f"{layer.index}", lb.x + 30.0, row_y + 6.0, size=10, color=AETheme.TEXT_SECONDARY)
            draw_rect(lb.x + 48.0, row_y + 4.0, 6.0, AETheme.ROW_HEIGHT - 8.0, layer.label_color)

            # Disclosure triangle
            ax = lb.x + 60.0
            ay = row_y + AETheme.ROW_HEIGHT * 0.5
            if layer.expanded:
                tri = ((ax, ay + 3.0), (ax + 7.0, ay + 3.0), (ax + 3.5, ay - 3.0))
            else:
                tri = ((ax + 1.0, ay + 4.0), (ax + 6.0, ay), (ax + 1.0, ay - 4.0))
            draw_poly_filled(tri, AETheme.TEXT_SECONDARY)

            # Layer name & type
            draw_text(layer.name[:24], lb.x + 74.0, row_y + 6.0, size=11, color=AETheme.TEXT_PRIMARY)
            if lb.w > 230.0:
                draw_text(layer.obj_type.title(), lb.right - 64.0, row_y + 6.0, size=10, color=AETheme.TEXT_MUTED)
            gpu.state.scissor_test_set(False)

            # Right Track Row + AE Duration Bar
            _set_scissor(tb)
            track_bg = AETheme.BG_ROW_EVEN if row_idx % 2 == 0 else AETheme.BG_ROW_ODD
            draw_rect(tb.x, row_y, tb.w, AETheme.ROW_HEIGHT, track_bg)
            draw_line(tb.x, row_y, tb.right, row_y, AETheme.BORDER_DARK)

            bar_x1 = frame_to_x(layer.frame_in, tb.x, scroll_x, ppf)
            bar_x2 = frame_to_x(layer.frame_out, tb.x, scroll_x, ppf)
            bar_w = max(4.0, bar_x2 - bar_x1)
            bar_col = (
                layer.label_color[0],
                layer.label_color[1],
                layer.label_color[2],
                0.78 if layer.selected else 0.58,
            )
            draw_rect(bar_x1, row_y + 3.0, bar_w, AETheme.ROW_HEIGHT - 6.0, bar_col)
            draw_rect_outline(bar_x1, row_y + 3.0, bar_w, AETheme.ROW_HEIGHT - 6.0, AETheme.BORDER_DARK)
            gpu.state.scissor_test_set(False)

        # Expanded Transform Sub-rows
        if layer.expanded:
            for prop_name in layer.properties:
                sub_y = cursor_y - AETheme.SUB_ROW_HEIGHT
                cursor_y = sub_y
                if sub_y + AETheme.SUB_ROW_HEIGHT < 0.0 or sub_y > lb.top:
                    continue

                _set_scissor(lb)
                draw_rect(lb.x, sub_y, lb.w, AETheme.SUB_ROW_HEIGHT, AETheme.BG_ROW_SUB)
                draw_line(lb.x, sub_y, lb.right, sub_y, AETheme.BORDER_DARK)
                draw_text(prop_name, lb.x + 86.0, sub_y + 5.0, size=10, color=AETheme.TEXT_SECONDARY)
                gpu.state.scissor_test_set(False)

                _set_scissor(tb)
                draw_rect(tb.x, sub_y, tb.w, AETheme.SUB_ROW_HEIGHT, AETheme.BG_ROW_SUB)
                draw_line(tb.x, sub_y, tb.right, sub_y, AETheme.BORDER_DARK)
                gpu.state.scissor_test_set(False)


def _draw_playhead(context: bpy.types.Context, layout: TimelineLayout, settings) -> None:
    ruler = layout.ruler
    tb = layout.track_body
    current_frame = context.scene.frame_current
    px = frame_to_x(current_frame, ruler.x, settings.scroll_x, settings.pixels_per_frame)

    if px < ruler.x - 10.0 or px > ruler.right + 10.0:
        return

    # Vertical CTI line across track body and ruler
    draw_line(px, tb.y, px, ruler.y + 10.0, AETheme.PLAYHEAD_LINE, width=1.5)

    # AE-style pentagon / shield playhead cap inside ruler
    top_y = ruler.y + 18.0
    mid_y = ruler.y + 10.0
    tip_y = ruler.y + 3.0
    half_w = 5.5
    head = (
        (px - half_w, top_y),
        (px + half_w, top_y),
        (px + half_w, mid_y),
        (px, tip_y),
        (px - half_w, mid_y),
    )
    draw_poly_filled(head, AETheme.PLAYHEAD)


def draw_timeline_callback(context: bpy.types.Context) -> None:
    """SpaceView3D POST_PIXEL draw handler for the AE Timeline."""
    scene = getattr(context, "scene", None)
    if scene is None or not hasattr(scene, "ae_timeline"):
        return

    settings = scene.ae_timeline
    if not settings.is_active:
        return

    region = context.region
    if region is None or region.width <= 0 or region.height <= 0:
        return

    layout = compute_layout(
        region.width,
        region.height,
        settings.panel_height,
        settings.split_ratio,
    )
    state = get_runtime_state()
    layers = collect_scene_layers(context, state.expanded_layers)

    gpu.state.blend_set("ALPHA")
    try:
        # Panel base background
        p = layout.panel
        draw_rect(p.x, p.y, p.w, p.h, AETheme.BG_PANEL)

        _draw_top_bar(context, layout, settings)
        _draw_layer_header(layout)
        _draw_ruler(context, layout, settings)
        _draw_layers_and_tracks(context, layout, layers, settings)

        # Center Splitter
        sp = layout.splitter
        sp_col = AETheme.SPLITTER_HOVER if (state.hovered_zone == "SPLITTER" or state.is_dragging_splitter) else AETheme.SPLITTER
        draw_rect(sp.x, sp.y, sp.w, sp.h, sp_col)

        # Playhead / CTI
        _draw_playhead(context, layout, settings)
    finally:
        gpu.state.scissor_test_set(False)
        gpu.state.blend_set("NONE")
        gpu.state.line_width_set(1.0)
