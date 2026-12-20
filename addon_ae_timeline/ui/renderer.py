"""Main 2D GPU draw handler renderer matching Adobe After Effects' timeline UI."""

from __future__ import annotations

import bpy
import gpu

from ..core.graph_model import (
    box_handle_points,
    collect_graph_channels,
    format_axis_value,
    nice_grid_values,
    plot_area,
    resolve_view,
    screen_box,
    selected_screen_points,
    shown_properties,
)
from ..core.keyframe_model import PROP_SPECS, format_value_components
from ..core.layer_model import LayerItem, collect_scene_layers
from ..core.state import get_runtime_state
from ..core.time_math import (
    compute_ruler_step,
    format_timecode,
    frame_to_x,
    visible_frame_range,
)
from .gpu_primitives import (
    draw_ae_keyframe,
    draw_circle_filled,
    draw_diamond,
    draw_icon_eye,
    draw_icon_graph,
    draw_icon_search,
    draw_icon_stopwatch,
    draw_line,
    draw_poly_filled,
    draw_rect,
    draw_rect_gradient_v,
    draw_rect_outline,
    draw_segments,
    draw_text,
    measure_text_width,
)
from .layout import Rect, TimelineLayout, compute_layout, value_field_spans
from .theme import AETheme


def _set_scissor(rect: Rect) -> None:
    gpu.state.scissor_test_set(True)
    gpu.state.scissor_set(
        max(0, int(rect.x)),
        max(0, int(rect.y)),
        max(1, int(rect.w)),
        max(1, int(rect.h)),
    )


def _draw_top_left_bar(context: bpy.types.Context, layout: TimelineLayout, settings) -> None:
    tl = layout.top_left_bar
    draw_rect(tl.x, tl.y, tl.w, tl.h, AETheme.BG_HEADER)
    draw_line(tl.x, tl.y, tl.right, tl.y, AETheme.BORDER_DARK)

    # Top resize grip highlight
    rg = layout.resize_grip
    grip_col = AETheme.SPLITTER_HOVER if get_runtime_state().hovered_zone == "RESIZE_GRIP" else AETheme.BORDER_SUBTLE
    draw_line(rg.x, rg.top - 1.0, rg.right, rg.top - 1.0, grip_col, width=2.0)

    scene = context.scene
    fps = scene.render.fps / max(0.001, scene.render.fps_base)
    current_frame = scene.frame_current

    # AE Blue Timecode + Frame/FPS readout (top-left corner)
    tc = format_timecode(current_frame, fps)
    draw_text(tc, tl.x + 8.0, tl.y + 18.0, size=13, color=AETheme.TEXT_ACCENT)
    draw_text(f"{current_frame:05d} ({fps:.2f} fps)", tl.x + 8.0, tl.y + 5.0, size=9, color=AETheme.TEXT_ACCENT)

    # Search input box in the middle
    search_x = tl.x + 112.0
    search_w = max(0.0, layout.graph_toggle_btn.x - search_x - 36.0)
    if search_w > 45.0:
        draw_rect(search_x, tl.y + 8.0, search_w, 20.0, AETheme.BG_INPUT)
        draw_rect_outline(search_x, tl.y + 8.0, search_w, 20.0, AETheme.BORDER_SUBTLE)
        draw_icon_search(search_x + 10.0, tl.y + 18.0, AETheme.TEXT_SECONDARY)

    # Graph Editor toggle icon button right next to splitter
    gb = layout.graph_toggle_btn
    btn_bg = AETheme.BTN_ACTIVE if settings.show_graph_editor else AETheme.BTN_BG
    draw_rect(gb.x, gb.y, gb.w, gb.h, btn_bg)
    draw_rect_outline(gb.x, gb.y, gb.w, gb.h, AETheme.BORDER_SUBTLE)
    draw_icon_graph(gb.x + gb.w * 0.5, gb.y + gb.h * 0.5, settings.show_graph_editor)


def _draw_layer_header(layout: TimelineLayout) -> None:
    lh = layout.layer_header
    state = get_runtime_state()
    draw_rect(lh.x, lh.y, lh.w, lh.h, AETheme.BG_RULER)
    draw_line(lh.x, lh.y, lh.right, lh.y, AETheme.BORDER_DARK)

    _set_scissor(lh)
    y_text = lh.y + 6.0
    draw_icon_eye(lh.x + 13.0, lh.y + lh.h * 0.5, True, AETheme.TEXT_SECONDARY, AETheme.TEXT_MUTED)
    draw_text("#", lh.x + 50.0, y_text, size=10, color=AETheme.TEXT_SECONDARY)
    draw_text("Layer Name", lh.x + 68.0, y_text, size=10, color=AETheme.TEXT_SECONDARY)
    if lh.w > 280.0:
        draw_text("Parent & Link", lh.right - AETheme.PARENT_COL_WIDTH, y_text, size=10, color=AETheme.TEXT_SECONDARY)
    gpu.state.scissor_test_set(False)

    # Small black lines at every column boundary (AE style): after the switches
    # block and before "Layer Name". Only the Name/Parent divider below is draggable.
    for gx in (lh.x + 35.0, lh.x + 63.0):
        draw_line(gx, lh.y + 3.0, gx, lh.top - 3.0, AETheme.COLUMN_GRIP, width=2.0)

    # Draggable black resize line between "Layer Name" and "Parent & Link"
    cd = layout.column_divider
    if cd.w > 0.0:
        active = state.hovered_zone == "COLUMN_DIVIDER" or (
            state.is_dragging_splitter and state.splitter_grip == "COLUMN_DIVIDER"
        )
        grip_col = AETheme.SPLITTER_HOVER if active else AETheme.COLUMN_GRIP
        gx = cd.x + cd.w * 0.5
        draw_line(gx, lh.y + 4.0, gx, lh.top - 4.0, grip_col, width=2.0)


def _draw_work_area_and_ruler(context: bpy.types.Context, layout: TimelineLayout, settings) -> None:
    wa = layout.work_area
    ruler = layout.ruler
    scene = context.scene
    ppf = settings.pixels_per_frame
    scroll_x = settings.scroll_x

    # Work Area strip
    draw_rect(wa.x, wa.y, wa.w, wa.h, AETheme.WORK_AREA_TRACK)
    draw_line(wa.x, wa.y, wa.right, wa.y, AETheme.BORDER_DARK)

    _set_scissor(wa)
    wa_x1 = frame_to_x(max(0, scene.frame_start), wa.x, scroll_x, ppf)
    wa_x2 = frame_to_x(max(0, scene.frame_end), wa.x, scroll_x, ppf)
    wa_left = max(wa.x, wa_x1)
    wa_right = min(wa.right, wa_x2)
    if wa_right > wa_left:
        draw_rect(wa_left, wa.y + 3.0, wa_right - wa_left, wa.h - 6.0, AETheme.WORK_AREA_BG)
        draw_rect(wa_left, wa.y + 2.0, 5.0, wa.h - 4.0, AETheme.WORK_AREA_HANDLE)
        draw_rect(wa_right - 5.0, wa.y + 2.0, 5.0, wa.h - 4.0, AETheme.WORK_AREA_HANDLE)
    gpu.state.scissor_test_set(False)

    # Time Ruler
    draw_rect(ruler.x, ruler.y, ruler.w, ruler.h, AETheme.BG_RULER)
    draw_line(ruler.x, ruler.y, ruler.right, ruler.y, AETheme.BORDER_DARK)

    _set_scissor(ruler)
    start_f, end_f = visible_frame_range(ruler.x, ruler.w, scroll_x, ppf)
    start_f = max(0, start_f)
    major_step, subdivisions = compute_ruler_step(ppf)
    minor_step = max(1, major_step // subdivisions) if subdivisions > 1 else major_step

    first_tick = max(0, (start_f // minor_step) * minor_step)
    for f in range(first_tick, end_f + 1, minor_step):
        tx = frame_to_x(f, ruler.x, scroll_x, ppf)
        if tx < ruler.x - 1.0 or tx > ruler.right + 1.0:
            continue
        is_major = (f % major_step == 0)
        tick_h = 9.0 if is_major else 4.0
        tick_col = AETheme.TICK_MAJOR if is_major else AETheme.TICK_MINOR
        draw_line(tx, ruler.y + 3.0, tx, ruler.y + 3.0 + tick_h, tick_col)
        if is_major:
            draw_text(f"{f:02d}f", tx + 2.0, ruler.y + 16.0, size=10, color=AETheme.TEXT_SECONDARY)

    # AE green cache/render bar along bottom of ruler
    draw_rect(ruler.x, ruler.y, ruler.w, 2.0, AETheme.CACHE_GREEN)
    gpu.state.scissor_test_set(False)


def _draw_value_fields(layer: LayerItem, prop_name: str, lb: Rect, sub_y: float, state) -> None:
    """Blue, scrubbable value numbers next to a property (click to type, drag to scrub)."""
    values = layer.values.get(prop_name)
    x0 = lb.right - AETheme.VALUE_COL_WIDTH
    y_text = sub_y + 5.0
    if values is None:
        draw_text("0.0, 0.0, 0.0", x0, y_text, size=10, color=AETheme.TEXT_SECONDARY)  # Anchor Point (read-only)
        return

    texts = format_value_components(prop_name, values)
    spans = value_field_spans(texts, x0, lambda t: measure_text_width(t, 10))
    for i, (text, (fx0, fx1)) in enumerate(zip(texts, spans)):
        target = (layer.name, prop_name, i)
        if state.editing_value == target:
            shown = state.edit_text + "|"
            box_w = max(fx1 - fx0, measure_text_width(shown, 10)) + 8.0
            draw_rect(fx0 - 4.0, sub_y + 2.0, box_w, AETheme.SUB_ROW_HEIGHT - 4.0, AETheme.BG_INPUT)
            draw_rect_outline(fx0 - 4.0, sub_y + 2.0, box_w, AETheme.SUB_ROW_HEIGHT - 4.0, AETheme.TEXT_ACCENT)
            draw_text(shown, fx0, y_text, size=10, color=AETheme.TEXT_PRIMARY)
        else:
            draw_text(text, fx0, y_text, size=10, color=AETheme.TEXT_ACCENT)
            if state.hovered_value == target:
                draw_line(fx0, sub_y + 4.0, fx1, sub_y + 4.0, AETheme.TEXT_ACCENT)
        if i < len(texts) - 1:
            draw_text(",", fx1, y_text, size=10, color=AETheme.TEXT_ACCENT)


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
    current_frame = int(context.scene.frame_current)

    # Subtle vertical frame grid in track body
    _set_scissor(tb)
    start_f, end_f = visible_frame_range(tb.x, tb.w, scroll_x, ppf)
    start_f = max(0, start_f)
    major_step, _ = compute_ruler_step(ppf)
    first_grid = max(0, (start_f // major_step) * major_step)
    for f in range(first_grid, end_f + 1, major_step):
        gx = frame_to_x(f, tb.x, scroll_x, ppf)
        draw_line(gx, tb.y, gx, tb.top, AETheme.GRID_VERTICAL)
    gpu.state.scissor_test_set(False)

    # (layer, property) pairs that count as "selected" (property itself or any of its keyframes)
    selected_prop_keys = set(state.selected_props)
    selected_prop_keys.update((lname, pname) for lname, pname, _ in state.selected_keyframes)

    cursor_y = lb.top + scroll_y
    for row_idx, layer in enumerate(layers):
        row_y = cursor_y - AETheme.ROW_HEIGHT
        cursor_y = row_y

        in_range = layer.frame_in <= current_frame <= layer.frame_out

        if row_y + AETheme.ROW_HEIGHT >= lb.y and row_y <= lb.top:
            is_selected = layer.selected or layer.active
            if is_selected:
                bg_col = AETheme.BG_LAYER_SELECTED
            elif state.hovered_layer_name == layer.name:
                bg_col = AETheme.BG_ROW_HOVER
            else:
                bg_col = AETheme.BG_ROW_EVEN if row_idx % 2 == 0 else AETheme.BG_ROW_ODD

            # Left Layer Row
            _set_scissor(lb)
            draw_rect(lb.x, row_y, lb.w, AETheme.ROW_HEIGHT, bg_col)
            draw_line(lb.x, row_y, lb.right, row_y, AETheme.BORDER_DARK)

            # Eye visibility icon
            draw_icon_eye(lb.x + 13.0, row_y + AETheme.ROW_HEIGHT * 0.5, layer.visible, AETheme.EYE_ON, AETheme.EYE_OFF)

            # Disclosure arrow
            ax = lb.x + 26.0
            ay = row_y + AETheme.ROW_HEIGHT * 0.5
            if layer.expanded:
                tri = ((ax, ay + 2.5), (ax + 6.5, ay + 2.5), (ax + 3.25, ay - 3.0))
            else:
                tri = ((ax + 1.0, ay + 3.5), (ax + 5.5, ay), (ax + 1.0, ay - 3.5))
            draw_poly_filled(tri, AETheme.TEXT_SECONDARY)

            # Color label square + # index
            draw_rect(lb.x + 36.0, row_y + 5.0, 9.0, AETheme.ROW_HEIGHT - 10.0, layer.label_color)
            draw_text(f"{layer.index}", lb.x + 50.0, row_y + 6.0, size=10, color=AETheme.TEXT_SECONDARY)

            # Layer Name cell (bright light-gray pill when selected, matching AE reference)
            name_cell_x = lb.x + 63.0
            name_cell_right = (lb.right - 98.0) if lb.w > 280.0 else (lb.right - 6.0)
            name_cell_w = max(20.0, name_cell_right - name_cell_x)
            # Selected only because a property was selected first -> white border, no fill
            border_only = layer.name in state.implicit_layers and layer.name not in state.selected_layers
            if is_selected and border_only:
                draw_rect_outline(name_cell_x, row_y + 2.0, name_cell_w, AETheme.ROW_HEIGHT - 4.0, AETheme.BAR_BORDER_SELECTED)
                name_col = AETheme.TEXT_PRIMARY
            elif is_selected:
                draw_rect(name_cell_x, row_y + 2.0, name_cell_w, AETheme.ROW_HEIGHT - 4.0, AETheme.NAME_SELECTED_BG)
                name_col = AETheme.TEXT_ON_SELECTED
            else:
                name_col = AETheme.TEXT_PRIMARY if (layer.visible and in_range) else AETheme.TEXT_MUTED
            draw_text(layer.name[:24], name_cell_x + 5.0, row_y + 6.0, size=11, color=name_col)

            # Parent & Link column
            if lb.w > 280.0:
                draw_rect(lb.right - AETheme.PARENT_COL_WIDTH, row_y + 3.0, 84.0, AETheme.ROW_HEIGHT - 6.0, AETheme.BG_INPUT)
                draw_rect_outline(lb.right - AETheme.PARENT_COL_WIDTH, row_y + 3.0, 84.0, AETheme.ROW_HEIGHT - 6.0, AETheme.BORDER_SUBTLE)
                draw_text(layer.parent_name[:12], lb.right - AETheme.PARENT_COL_WIDTH + 6.0, row_y + 6.0, size=10, color=AETheme.TEXT_SECONDARY)
            gpu.state.scissor_test_set(False)

            # Right Track Row + Draggable AE Duration Bar (vertical gradient when selected)
            _set_scissor(tb)
            if is_selected:
                track_bg = AETheme.BG_TRACK_LAYER_SELECTED
            else:
                track_bg = AETheme.BG_ROW_EVEN if row_idx % 2 == 0 else AETheme.BG_ROW_ODD
            draw_rect(tb.x, row_y, tb.w, AETheme.ROW_HEIGHT, track_bg)
            draw_line(tb.x, row_y, tb.right, row_y, AETheme.BORDER_DARK)

            bar_x1 = frame_to_x(layer.frame_in, tb.x, scroll_x, ppf)
            bar_x2 = frame_to_x(layer.frame_out, tb.x, scroll_x, ppf)
            bar_w = max(6.0, bar_x2 - bar_x1)
            if is_selected or state.drag_bar_layer == layer.name:
                r, g, b, _ = layer.label_color
                col_top = (min(1.0, r + 0.28), min(1.0, g + 0.28), min(1.0, b + 0.28), 0.98)
                col_bot = (min(1.0, r + 0.05), min(1.0, g + 0.05), min(1.0, b + 0.05), 0.96)
                draw_rect_gradient_v(bar_x1, row_y + 2.0, bar_w, AETheme.ROW_HEIGHT - 4.0, col_bot, col_top)
                # AE style: white edge only on the top and left side of the selected bar
                bar_top = row_y + AETheme.ROW_HEIGHT - 2.0
                draw_line(bar_x1, bar_top - 0.5, bar_x1 + bar_w, bar_top - 0.5, AETheme.BAR_BORDER_SELECTED, width=1.5)
                draw_line(bar_x1 + 0.5, row_y + 2.0, bar_x1 + 0.5, bar_top, AETheme.BAR_BORDER_SELECTED, width=1.5)
            else:
                bar_col = (layer.label_color[0], layer.label_color[1], layer.label_color[2], 0.68)
                draw_rect(bar_x1, row_y + 2.0, bar_w, AETheme.ROW_HEIGHT - 4.0, bar_col)
                draw_rect_outline(bar_x1, row_y + 2.0, bar_w, AETheme.ROW_HEIGHT - 4.0, AETheme.BORDER_DARK)
            gpu.state.scissor_test_set(False)

        # Expanded Transform Sub-rows
        if layer.expanded:
            for prop_name in layer.properties:
                sub_y = cursor_y - AETheme.SUB_ROW_HEIGHT
                cursor_y = sub_y
                if sub_y + AETheme.SUB_ROW_HEIGHT < lb.y or sub_y > lb.top:
                    continue

                prop_kfs = layer.keyframes.get(prop_name, [])
                has_kfs = len(prop_kfs) > 0
                on_kf = any(kf.frame == current_frame for kf in prop_kfs)
                sub_cy = sub_y + AETheme.SUB_ROW_HEIGHT * 0.5
                prop_selected = (layer.name, prop_name) in selected_prop_keys

                _set_scissor(lb)
                draw_rect(lb.x, sub_y, lb.w, AETheme.SUB_ROW_HEIGHT, AETheme.BG_ROW_SUB)
                draw_line(lb.x, sub_y, lb.right, sub_y, AETheme.BORDER_DARK)

                # < ◇ > Keyframe Navigator (enlarged)
                prev_col = AETheme.TEXT_SECONDARY if any(kf.frame < current_frame for kf in prop_kfs) else AETheme.TEXT_MUTED
                next_col = AETheme.TEXT_SECONDARY if any(kf.frame > current_frame for kf in prop_kfs) else AETheme.TEXT_MUTED
                draw_poly_filled(((lb.x + 15.0, sub_cy + 4.0), (lb.x + 15.0, sub_cy - 4.0), (lb.x + 9.5, sub_cy)), prev_col)
                draw_diamond(lb.x + 23.0, sub_cy, 4.4, AETheme.TEXT_ACCENT if on_kf else AETheme.TEXT_SECONDARY)
                draw_poly_filled(((lb.x + 31.0, sub_cy + 4.0), (lb.x + 36.5, sub_cy), (lb.x + 31.0, sub_cy - 4.0)), next_col)

                # Stopwatch icon (blue when animated) + Property Name + Blue Value
                draw_icon_stopwatch(lb.x + 62.0, sub_cy, has_kfs)
                if prop_selected:
                    # Lighter pill only behind the property name (not the whole row)
                    pill_x = lb.x + 72.0
                    pill_right = (lb.right - 140.0) if lb.w > 280.0 else (lb.right - 6.0)
                    pill_w = min(96.0, pill_right - pill_x)
                    draw_rect(pill_x, sub_y + 2.0, pill_w, AETheme.SUB_ROW_HEIGHT - 4.0, AETheme.BG_PROP_NAME_SELECTED)
                draw_text(prop_name, lb.x + 76.0, sub_y + 5.0, size=10, color=AETheme.TEXT_PRIMARY if (has_kfs or prop_selected) else AETheme.TEXT_SECONDARY)

                if lb.w > 280.0:
                    _draw_value_fields(layer, prop_name, lb, sub_y, state)
                gpu.state.scissor_test_set(False)

                _set_scissor(tb)
                draw_rect(tb.x, sub_y, tb.w, AETheme.SUB_ROW_HEIGHT, AETheme.BG_ROW_SUB)
                draw_line(tb.x, sub_y, tb.right, sub_y, AETheme.BORDER_DARK)
                for kf in prop_kfs:
                    kx = frame_to_x(kf.frame, tb.x, scroll_x, ppf)
                    if tb.x - 8.0 <= kx <= tb.right + 8.0:
                        kf_selected = (layer.name, prop_name, kf.frame) in state.selected_keyframes
                        draw_ae_keyframe(kx, sub_cy, kf.interpolation, kf_selected)
                gpu.state.scissor_test_set(False)


def _draw_footer(layout: TimelineLayout, settings) -> None:
    fl = layout.footer_left
    fr = layout.footer_right
    draw_rect(fl.x, fl.y, fl.w, fl.h, AETheme.BG_FOOTER)
    draw_rect(fr.x, fr.y, fr.w, fr.h, AETheme.BG_FOOTER)
    draw_line(fl.x, fl.top, fr.right, fl.top, AETheme.BORDER_DARK)

    draw_text("Toggle Switches / Modes", fl.x + 12.0, fl.y + 6.0, size=10, color=AETheme.TEXT_SECONDARY)

    # AE-style zoom slider on the right footer
    zs = layout.zoom_slider
    cy = zs.y + zs.h * 0.5
    draw_line(zs.x + 10.0, cy, zs.right - 10.0, cy, AETheme.BORDER_SUBTLE, width=2.0)
    t = (settings.pixels_per_frame - 1.0) / 79.0
    knob_x = zs.x + 10.0 + max(0.0, min(1.0, t)) * max(1.0, zs.w - 20.0)
    draw_circle_filled(knob_x, cy, 4.0, AETheme.TEXT_PRIMARY)


def _draw_playhead(context: bpy.types.Context, layout: TimelineLayout, settings) -> None:
    ruler = layout.ruler
    tb = layout.track_body
    current_frame = context.scene.frame_current
    px = frame_to_x(current_frame, ruler.x, settings.scroll_x, settings.pixels_per_frame)

    # One-frame-wide translucent white box right of the CTI line; only when zoomed in close enough
    frame_w = max(1.0, float(settings.pixels_per_frame))
    box_top = ruler.y + 22.0
    if frame_w >= AETheme.PLAYHEAD_BOX_MIN_PPF and px + frame_w >= ruler.x and px <= ruler.right:
        _set_scissor(Rect(ruler.x, tb.y, ruler.w, box_top - tb.y))
        gpu.state.blend_set("ALPHA")
        draw_rect(px, tb.y, frame_w, box_top - tb.y, AETheme.PLAYHEAD_FRAME_BOX)
        gpu.state.scissor_test_set(False)

    if px < ruler.x - 10.0 or px > ruler.right + 10.0:
        return

    # Vertical CTI line across track body and ruler
    draw_line(px, tb.y, px, box_top, AETheme.PLAYHEAD_LINE, width=1.5)

    # AE-style pentagon / shield playhead cap
    top_y = ruler.y + 30.0
    mid_y = ruler.y + 22.0
    tip_y = ruler.y + 15.0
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
    layers = collect_scene_layers(context, state.expanded_layers, state.selected_layers, state.visible_props)

    gpu.state.blend_set("ALPHA")
    try:
        p = layout.panel
        draw_rect(p.x, p.y, p.w, p.h, AETheme.BG_PANEL)

        _draw_top_left_bar(context, layout, settings)
        _draw_layer_header(layout)
        _draw_work_area_and_ruler(context, layout, settings)
        _draw_layers_and_tracks(context, layout, layers, settings)
        _draw_footer(layout, settings)

        # Center Splitter
        sp = layout.splitter
        sp_col = AETheme.SPLITTER_HOVER if (state.hovered_zone == "SPLITTER" or state.is_dragging_splitter) else AETheme.SPLITTER
        draw_rect(sp.x, sp.y, sp.w, sp.h, sp_col)

        # Marquee Selection Box (AE / Windows gray translucent box)
        if state.is_box_selecting:
            bx1 = min(state.box_start_x, state.box_end_x)
            bx2 = max(state.box_start_x, state.box_end_x)
            by1 = min(state.box_start_y, state.box_end_y)
            by2 = max(state.box_start_y, state.box_end_y)
            if (bx2 - bx1) >= 3.0 or (by2 - by1) >= 3.0:
                clip_rect = layout.layer_body if state.box_zone == "LAYER_BODY" else layout.track_body
                _set_scissor(clip_rect)
                gpu.state.blend_set("ALPHA")
                draw_rect(bx1, by1, bx2 - bx1, by2 - by1, (0.85, 0.85, 0.85, 0.14))
                draw_rect_outline(bx1, by1, bx2 - bx1, by2 - by1, (0.85, 0.85, 0.85, 0.78))
                gpu.state.scissor_test_set(False)

        # Playhead / CTI
        _draw_playhead(context, layout, settings)
    finally:
        gpu.state.scissor_test_set(False)
        gpu.state.blend_set("NONE")
        gpu.state.line_width_set(1.0)
