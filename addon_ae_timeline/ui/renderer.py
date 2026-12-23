"""Main 2D GPU draw handler renderer matching Adobe After Effects' timeline UI."""

from __future__ import annotations

import math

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
from ..core.layer_model import LayerItem, collect_scene_layers, sort_by_stack_order
from ..core.parenting import parent_menu_entries
from ..core.state import get_runtime_state
from ..core.time_math import (
    compute_ruler_step,
    format_timecode,
    frame_to_x,
    playhead_frames,
    visible_frame_range,
)
from .gpu_primitives import (
    draw_aa_circle,
    draw_aa_line,
    draw_aa_polyline,
    draw_ae_keyframe,
    draw_circle_filled,
    draw_diamond,
    draw_icon_eye,
    draw_icon_chain,
    draw_icon_graph,
    draw_icon_chevron_down,
    draw_icon_graph_auto_height,
    draw_icon_pickwhip,
    draw_icon_search,
    draw_icon_stopwatch,
    draw_line,
    draw_poly_filled,
    draw_polyline,
    draw_rect,
    draw_rect_gradient_v,
    draw_rect_outline,
    draw_segments,
    draw_text,
    measure_text_width,
)
from .layout import (
    MENU_SEPARATOR_H,
    dropdown_menu,
    SCALE_CHAIN_SLOT,
    Rect,
    TimelineLayout,
    compute_layout,
    layer_block_heights,
    layer_drop_target,
    layer_row_bottoms,
    parent_box_rect,
    pickwhip_rect,
    scale_chain_rect,
    value_field_layout,
    value_start_x,
)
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
    draw_text("#", lh.x + layout.col1_x + 15.0, y_text, size=10, color=AETheme.TEXT_SECONDARY)
    draw_text("Layer Name", lh.x + layout.col2_x + 5.0, y_text, size=10, color=AETheme.TEXT_SECONDARY)
    if lh.w > 280.0:
        draw_text("Parent & Link", lh.right - AETheme.PARENT_COL_WIDTH, y_text, size=10, color=AETheme.TEXT_SECONDARY)
    gpu.state.scissor_test_set(False)

    # Small black lines at every column boundary (AE style). Each one is draggable and widens the
    # column before it: switches | label + # | Layer Name | Parent & Link.
    for zone, gx in (("COL_DIVIDER_1", lh.x + layout.col1_x), ("COL_DIVIDER_2", lh.x + layout.col2_x)):
        active = state.hovered_zone == zone or state.drag_col == int(zone[-1])
        grip_col = AETheme.SPLITTER_HOVER if active else AETheme.COLUMN_GRIP
        draw_line(gx, lh.y + 3.0, gx, lh.top - 3.0, grip_col, width=2.0)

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


def _value_origin(layer: LayerItem, prop_name: str, lb: Rect) -> float:
    """Left edge of the value numbers of a property row (see ``value_start_x``)."""
    values = layer.values.get(prop_name)
    if values is None:
        return value_start_x(lb.right, measure_text_width("0.0, 0.0, 0.0", 10))
    texts = format_value_components(prop_name, values)
    slot = SCALE_CHAIN_SLOT if prop_name == "Scale" else 0.0
    return value_field_layout(texts, lb.right, lambda t: measure_text_width(t, 10), slot)[0]


def _draw_value_fields(layer: LayerItem, prop_name: str, lb: Rect, sub_y: float, state) -> None:
    """Blue, scrubbable value numbers next to a property (click to type, drag to scrub)."""
    values = layer.values.get(prop_name)
    y_text = sub_y + 5.0
    if values is None:
        x0 = value_start_x(lb.right, measure_text_width("0.0, 0.0, 0.0", 10))
        draw_text("0.0, 0.0, 0.0", x0, y_text, size=10, color=AETheme.TEXT_SECONDARY)  # Anchor Point (read-only)
        return

    texts = format_value_components(prop_name, values)
    slot = SCALE_CHAIN_SLOT if prop_name == "Scale" else 0.0
    x0, spans = value_field_layout(texts, lb.right, lambda t: measure_text_width(t, 10), slot)
    if prop_name == "Scale":
        chain = scale_chain_rect(x0, sub_y, AETheme.SUB_ROW_HEIGHT)
        draw_icon_chain(chain.x + chain.w * 0.5, chain.y + chain.h * 0.5, layer.link_scale)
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


def _fit_text(text: str, max_width: float, size: int) -> str:
    while text and measure_text_width(text, size) > max_width:
        text = text[:-1]
    return text


def _draw_parent_cell(layer: LayerItem, lb: Rect, row_y: float, state) -> None:
    """Pick whip icon and parent dropdown box of one layer row."""
    icon = pickwhip_rect(lb.right, row_y)
    active = layer.name in (state.whip_source, state.hovered_whip)
    draw_icon_pickwhip(
        icon.x + icon.w * 0.5, icon.y + icon.h * 0.5,
        AETheme.TEXT_ACCENT if active else AETheme.TEXT_SECONDARY,
    )
    box = parent_box_rect(lb.right, row_y)
    draw_rect(box.x, box.y, box.w, box.h, AETheme.BG_INPUT)
    draw_rect_outline(box.x, box.y, box.w, box.h, AETheme.BORDER_SUBTLE)
    label = f"{layer.parent_index}. {layer.parent_name}" if layer.parent_index else layer.parent_name
    draw_text(_fit_text(label, box.w - 22.0, 10), box.x + 6.0, row_y + 6.0, size=10, color=AETheme.TEXT_SECONDARY)
    draw_icon_chevron_down(box.right - 9.0, box.y + box.h * 0.5, AETheme.TEXT_SECONDARY)


def _draw_pick_whip(layout: TimelineLayout, layers: list[LayerItem], settings) -> None:
    """Blue line from the dragged pick whip icon to the pointer."""
    state = get_runtime_state()
    if state.whip_source is None:
        return
    lb = layout.layer_body
    for layer, row_y in zip(layers, layer_row_bottoms(layers, lb.top + settings.scroll_y)):
        if layer.name != state.whip_source:
            continue
        icon = pickwhip_rect(lb.right, row_y)
        start_y = max(lb.y, min(lb.top, icon.y + icon.h * 0.5))  # stay attached when scrolled away
        _set_scissor(layout.panel)
        draw_aa_line(icon.x + icon.w * 0.5, start_y, state.whip_x, state.whip_y, AETheme.TEXT_ACCENT, width=1.6)
        gpu.state.scissor_test_set(False)
        return


def parent_menu(context, region_w: float, region_h: float):
    """(entries, geometry) of the open parent dropdown, or None when it is closed."""
    state = get_runtime_state()
    obj = context.scene.objects.get(state.menu_layer) if state.menu_layer else None
    if obj is None:
        return None
    entries = parent_menu_entries(sort_by_stack_order(context.scene.objects), obj)
    width = max(140.0, max(measure_text_width(label, 11) for label, _name, _on in entries) + 36.0)
    anchor = Rect(*state.menu_anchor)
    return entries, dropdown_menu(anchor, len(entries), width, region_w, region_h, state.menu_scroll)


def _draw_parent_menu(context, region_w: float, region_h: float) -> None:
    menu = parent_menu(context, region_w, region_h)
    if menu is None:
        return
    entries, geo = menu
    state = get_runtime_state()
    obj = context.scene.objects.get(state.menu_layer)
    current = obj.parent.name if obj.parent else ""
    p = geo.panel
    draw_rect(p.x, p.y, p.w, p.h, AETheme.BG_HEADER)
    _set_scissor(p)
    for index, ((label, name, enabled), item) in enumerate(zip(entries, geo.items)):
        if enabled and state.menu_hover == index:
            draw_rect(item.x, item.y, item.w, item.h, AETheme.BTN_ACTIVE)
        if name == current:
            draw_circle_filled(item.x + 11.0, item.y + item.h * 0.5, 2.5, AETheme.TEXT_PRIMARY)
        color = AETheme.TEXT_PRIMARY if enabled else AETheme.TEXT_MUTED
        draw_text(label, item.x + 22.0, item.y + 6.0, size=11, color=color)
        if index == 0:
            line_y = item.y - MENU_SEPARATOR_H * 0.5
            draw_line(item.x + 6.0, line_y, item.right - 6.0, line_y, AETheme.BORDER_SUBTLE)
    gpu.state.scissor_test_set(False)
    draw_rect_outline(p.x, p.y, p.w, p.h, AETheme.BORDER_SUBTLE)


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
            draw_rect(lb.x + layout.col1_x + 1.0, row_y + 5.0, 9.0, AETheme.ROW_HEIGHT - 10.0, layer.label_color)
            draw_text(f"{layer.index}", lb.x + layout.col1_x + 15.0, row_y + 6.0, size=10, color=AETheme.TEXT_SECONDARY)

            # Layer Name cell (bright light-gray pill when selected, matching AE reference)
            name_cell_x = lb.x + layout.col2_x
            name_cell_right = (lb.right - AETheme.PARENT_COL_WIDTH - 6.0) if lb.w > 280.0 else (lb.right - 6.0)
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
            if state.whip_target == layer.name:
                # AE: outline and dim the layer the pick whip would connect to
                draw_rect_outline(name_cell_x, row_y + 2.0, name_cell_w, AETheme.ROW_HEIGHT - 4.0, AETheme.TEXT_SECONDARY)
                if not is_selected:
                    name_col = AETheme.TEXT_SECONDARY
            draw_text(layer.name[:24], name_cell_x + 5.0, row_y + 6.0, size=11, color=name_col)

            # Parent & Link column
            if lb.w > 280.0:
                _draw_parent_cell(layer, lb, row_y, state)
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

                value_x0 = _value_origin(layer, prop_name, lb) if lb.w > 280.0 else None
                # Stopwatch icon (blue when animated) + Property Name + Blue Value
                draw_icon_stopwatch(lb.x + layout.col2_x - 1.0, sub_cy, has_kfs)
                if prop_selected:
                    # Lighter pill only behind the property name (not the whole row)
                    # It runs the whole width of the Layer Name column, up to the divider line
                    pill_x = lb.x + layout.col2_x + 9.0
                    if lb.w > 280.0:
                        pill_right = lb.right - AETheme.PARENT_COL_WIDTH - 3.0 - 5.0
                        pill_right = min(pill_right, value_x0 - 5.0) if value_x0 is not None else pill_right
                    else:
                        pill_right = lb.right - 6.0
                    pill_w = max(0.0, pill_right - pill_x)
                    draw_rect(pill_x, sub_y + 2.0, pill_w, AETheme.SUB_ROW_HEIGHT - 4.0, AETheme.BG_PROP_NAME_SELECTED)
                draw_text(prop_name, lb.x + layout.col2_x + 13.0, sub_y + 5.0, size=10, color=AETheme.TEXT_PRIMARY if (has_kfs or prop_selected) else AETheme.TEXT_SECONDARY)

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


def _draw_layer_drop_line(layout: TimelineLayout, layers: list[LayerItem], settings) -> None:
    """Insertion line shown while layers are dragged to a new place in the stack."""
    state = get_runtime_state()
    if not state.layer_drag_moved:
        return
    lb = layout.layer_body
    _index, gap_y = layer_drop_target(state.layer_drag_y, layer_block_heights(layers), lb.top + settings.scroll_y)
    gap_y = max(lb.y + 1.0, min(lb.top - 1.0, gap_y))  # stay visible when the gap is scrolled away
    draw_line(lb.x, gap_y, lb.right, gap_y, AETheme.TEXT_ACCENT, width=2.0)


def _draw_footer(layout: TimelineLayout, settings) -> None:
    fl = layout.footer_left
    fr = layout.footer_right
    draw_rect(fl.x, fl.y, fl.w, fl.h, AETheme.BG_FOOTER)
    draw_rect(fr.x, fr.y, fr.w, fr.h, AETheme.BG_FOOTER)
    draw_line(fl.x, fl.top, fr.right, fl.top, AETheme.BORDER_DARK)

    draw_text("Toggle Switches / Modes", fl.x + 12.0, fl.y + 6.0, size=10, color=AETheme.TEXT_SECONDARY)

    # Graph editor: auto-height toggle below the graph
    ab = layout.graph_auto_btn
    if settings.show_graph_editor and ab.w > 0.0:
        auto_on = get_runtime_state().graph_auto_height
        draw_rect(ab.x, ab.y, ab.w, ab.h, AETheme.BTN_ACTIVE if auto_on else AETheme.BTN_BG)
        draw_rect_outline(ab.x, ab.y, ab.w, ab.h, AETheme.BORDER_SUBTLE)
        draw_icon_graph_auto_height(ab.x + ab.w * 0.5, ab.y + ab.h * 0.5, auto_on)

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
    screen = context.screen
    cti_frame, preview_frame = playhead_frames(
        context.scene.frame_current,
        get_runtime_state().play_start_frame,
        screen is not None and screen.is_animation_playing,
    )

    # Red playback line: track body only, no head
    if preview_frame is not None:
        rx = frame_to_x(preview_frame, ruler.x, settings.scroll_x, settings.pixels_per_frame)
        if ruler.x <= rx <= ruler.right:
            draw_line(rx, tb.y, rx, tb.top, AETheme.PLAYBACK_LINE, width=1.0)

    px = frame_to_x(cti_frame, ruler.x, settings.scroll_x, settings.pixels_per_frame)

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


def _curve_color(channel, selected: bool) -> tuple[float, float, float, float]:
    """AE value-graph colors: X red, Y green, Z blue; single-dimension properties are red."""
    axis = channel.comp
    if channel.ndims <= 1:
        # A single axis split out of a vector keeps its own color (Y Position green, Z Rotation blue)
        axis = channel.index if channel.data_path in {"location", "rotation_euler", "scale"} else 0
    base = (AETheme.GRAPH_CURVE_X, AETheme.GRAPH_CURVE_Y, AETheme.GRAPH_CURVE_Z)[min(axis, 2)]
    k = 1.0 if selected else 0.62
    return (base[0] * k, base[1] * k, base[2] * k, 1.0)


def _dashed_h(x1: float, x2: float, y: float, color, dash: float = 3.0, gap: float = 3.0) -> None:
    """Dotted horizontal line (curve extrapolation before the first / after the last key)."""
    if x2 <= x1:
        return
    verts = []
    x = x1
    while x < x2:
        verts.extend(((x, y), (min(x + dash, x2), y)))
        x += dash + gap
    draw_segments(verts, color, width=1.0)


def _draw_graph_editor(context: bpy.types.Context, layout: TimelineLayout, settings) -> None:
    """After Effects-style value graph that replaces the layer bars in the track area."""
    state = get_runtime_state()
    scene = context.scene
    tb = layout.track_body
    ppf = settings.pixels_per_frame
    scroll_x = settings.scroll_x

    _set_scissor(tb)
    draw_rect(tb.x, tb.y, tb.w, tb.h, AETheme.BG_GRAPH)

    # Everything outside the work area (comp duration) is darker
    ws = frame_to_x(scene.frame_start, tb.x, scroll_x, ppf)
    we = frame_to_x(scene.frame_end, tb.x, scroll_x, ppf)
    if ws > tb.x:
        draw_rect(tb.x, tb.y, min(ws, tb.right) - tb.x, tb.h, AETheme.BG_GRAPH_OUTSIDE)
    if we < tb.right:
        left = max(we, tb.x)
        draw_rect(left, tb.y, tb.right - left, tb.h, AETheme.BG_GRAPH_OUTSIDE)

    # Vertical frame grid
    lo, hi = visible_frame_range(tb.x, tb.w, scroll_x, ppf)
    major_step, _ = compute_ruler_step(ppf)
    first = max(0, (max(0, lo) // major_step) * major_step)
    verts = []
    for f in range(first, hi + 1, major_step):
        gx = frame_to_x(f, tb.x, scroll_x, ppf)
        verts.extend(((gx, tb.y), (gx, tb.top)))
    draw_segments(verts, AETheme.GRAPH_GRID)

    channels = collect_graph_channels(
        scene,
        shown_properties(state.selected_props, state.selected_keyframes),
        state.selected_keyframes,
        float(lo),
        float(hi),
        ppf,
    )
    if not channels:
        draw_text("Select a property or keyframe to show its graph", tb.x + 14.0, tb.y + tb.h * 0.5, size=11, color=AETheme.TEXT_MUTED)
        gpu.state.scissor_test_set(False)
        return

    view = resolve_view(channels, state.graph_view_lock, None if state.graph_auto_height else state.graph_manual_view)
    plot_y, plot_h = plot_area(tb.y, tb.h)

    def to_x(frame: float) -> float:
        return frame_to_x(frame, tb.x, scroll_x, ppf)

    def to_y(value: float) -> float:
        return view.to_y(value, plot_y, plot_h)

    # Horizontal value grid + axis labels
    suffix = PROP_SPECS[channels[0].prop].suffix
    grid_verts = []
    labels = []
    for v in nice_grid_values(view.vmin, view.vmax):
        gy = to_y(v)
        grid_verts.extend(((tb.x, gy), (tb.right, gy)))
        labels.append((format_axis_value(v) + suffix, gy))
    draw_segments(grid_verts, AETheme.GRAPH_GRID)
    for text, gy in labels:
        draw_text(text, tb.x + 6.0, gy + 3.0, size=10, color=AETheme.GRAPH_AXIS_TEXT)

    # Curves (+ dotted extrapolation)
    for ch in channels:
        col = _curve_color(ch, ch.selected)
        if len(ch.samples) >= 2:
            draw_aa_polyline([(to_x(f), to_y(v)) for f, v in ch.samples], col, width=2.6 if ch.selected else 1.7)
        first_key = min(ch.keys, key=lambda k: k.frame)
        last_key = max(ch.keys, key=lambda k: k.frame)
        _dashed_h(tb.x, to_x(first_key.frame), to_y(first_key.value), col)
        _dashed_h(to_x(last_key.frame), tb.right, to_y(last_key.value), col)

    # Bezier handles of selected keys, then keyframe points
    for ch in channels:
        for key in ch.keys:
            if key.selected and key.interpolation == "BEZIER":
                kx, ky = to_x(key.frame), to_y(key.value)
                for (hx, hy), shown in ((key.hl, key.has_left), (key.hr, key.has_right)):
                    if not shown:
                        continue
                    px, py = to_x(hx), to_y(hy)
                    draw_aa_line(kx, ky, px, py, AETheme.GRAPH_HANDLE, width=1.4)
                    draw_aa_circle(px, py, 2.8, AETheme.GRAPH_HANDLE)
    for ch in channels:
        for key in ch.keys:
            kx, ky = to_x(key.frame), to_y(key.value)
            if kx < tb.x - 8.0 or kx > tb.right + 8.0:
                continue
            if key.selected:
                draw_rect(kx - 3.5, ky - 3.5, 7.0, 7.0, AETheme.GRAPH_HANDLE)
            else:
                draw_rect(kx - 3.5, ky - 3.5, 7.0, 7.0, AETheme.GRAPH_KEY_FILL)
                draw_rect_outline(kx - 3.5, ky - 3.5, 7.0, 7.0, AETheme.GRAPH_KEY_BORDER)

    # Transform box around two or more selected keys (8 white handles + center target)
    box = screen_box(selected_screen_points(channels, to_x, to_y))
    if box is not None:
        x1, y1, x2, y2 = box
        draw_rect(x1, y1, x2 - x1, y2 - y1, AETheme.GRAPH_BOX_FILL)
        draw_rect_outline(x1, y1, x2 - x1, y2 - y1, AETheme.GRAPH_BOX_BORDER)
        for hx, hy in box_handle_points(box).values():
            draw_rect(hx - 3.0, hy - 3.0, 6.0, 6.0, AETheme.GRAPH_BOX_HANDLE)
        cx, cy = (x1 + x2) * 0.5, (y1 + y2) * 0.5
        ring = [(cx + math.cos(a * math.pi / 6.0) * 4.5, cy + math.sin(a * math.pi / 6.0) * 4.5) for a in range(13)]
        draw_aa_polyline(ring, AETheme.GRAPH_BOX_HANDLE, width=1.2)
        draw_segments(
            ((cx - 7.0, cy), (cx - 2.5, cy), (cx + 2.5, cy), (cx + 7.0, cy),
             (cx, cy - 7.0), (cx, cy - 2.5), (cx, cy + 2.5), (cx, cy + 7.0)),
            AETheme.GRAPH_BOX_HANDLE,
            width=1.2,
        )
    gpu.state.scissor_test_set(False)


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
        settings.col_switch_w,
        settings.col_num_w,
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
        _draw_layer_drop_line(layout, layers, settings)
        if settings.show_graph_editor:
            _draw_graph_editor(context, layout, settings)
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
        _draw_pick_whip(layout, layers, settings)
        _draw_parent_menu(context, region.width, region.height)
    finally:
        gpu.state.scissor_test_set(False)
        gpu.state.blend_set("NONE")
        gpu.state.line_width_set(1.0)
