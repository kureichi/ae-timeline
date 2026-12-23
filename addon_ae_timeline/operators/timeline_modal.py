"""Modal operator, keymap, and draw handler lifecycle for the AE Timeline canvas."""

from __future__ import annotations

import bpy

from types import SimpleNamespace

from ..core.graph_model import (
    GraphView,
    apply_graph_transform,
    box_anchor,
    build_drag_snapshot,
    collect_graph_channels,
    compute_graph_view,
    constrain_handle_axis,
    finalize_graph_transform,
    handle_scales_time,
    handle_scales_value,
    hit_box_handle,
    hit_curve,
    hit_handle,
    hit_key,
    insert_key_on_curve,
    pan_manual_view,
    plot_area,
    point_in_box,
    resolve_view,
    screen_box,
    selected_screen_points,
    set_key_handle,
    shown_properties,
    toggle_handle_break,
    zoom_manual_view,
)
from ..core.keyframe_model import (
    PROP_SPECS,
    SEPARATED_POSITION,
    clear_property_keyframes,
    delete_property_keyframe,
    format_value_components,
    get_all_layer_keyframes,
    get_property_keyframes,
    get_property_values,
    insert_property_keyframe,
    linked_scale_values,
    move_property_keyframe,
    set_easy_ease,
    set_property_value,
    shift_object_keyframes,
)
from ..core.layer_model import (
    TRANSFORM_PROPERTIES,
    apply_stack_order,
    collect_scene_layers,
    layer_range_names,
    move_layer_bars,
    reorder_names,
    sort_by_stack_order,
)
from ..core.parenting import is_same_or_descendant, parent_targets, set_layer_parents
from ..core.state import get_runtime_state
from ..core.time_math import clamp, frame_to_x, x_to_frame
from ..properties.timeline_props import ensure_object_ae_range, sync_scene_layer_visibility
from ..ui.gpu_primitives import measure_text_width
from ..ui.layout import (
    bar_hit_mode,
    compute_layout,
    cursor_for_zone,
    hit_test_zone,
    layer_block_heights,
    layer_drop_target,
    layer_row_bottoms,
    parent_box_rect,
    pickwhip_rect,
    SCALE_CHAIN_SLOT,
    scale_chain_rect,
    value_field_layout,
)
from ..ui.renderer import draw_timeline_callback, parent_menu
from ..ui.theme import AETheme

_ADDON_KEYMAPS: list[tuple[bpy.types.KeyMap, bpy.types.KeyMapItem]] = []

_MOUSE_EVENT_TYPES = {
    "MOUSEMOVE", "INBETWEEN_MOUSEMOVE", "LEFTMOUSE", "RIGHTMOUSE", "MIDDLEMOUSE",
    "WHEELUPMOUSE", "WHEELDOWNMOUSE", "WHEELINMOUSE", "WHEELOUTMOUSE",
    "TRACKPADPAN", "TRACKPADZOOM", "MOUSEROTATE", "WINDOW_DEACTIVATE",
}
_CTRL_KEY_TYPES = {"LEFT_CTRL", "RIGHT_CTRL"}
_CURSOR_EVENT_TYPES = {"MOUSEMOVE", "INBETWEEN_MOUSEMOVE"}
_VALUE_EDIT_CHARS = "0123456789.,-+"

_AE_PROP_SHORTCUTS: dict[str, str] = {
    "P": "Position",
    "S": "Scale",
    "R": "Rotation",
    "A": "Anchor Point",
    "T": "Opacity",
}


def ensure_draw_handler() -> None:
    """Register the SpaceView3D POST_PIXEL draw handler if not already active."""
    state = get_runtime_state()
    if state.draw_handler is None:
        state.draw_handler = bpy.types.SpaceView3D.draw_handler_add(
            draw_timeline_callback,
            (bpy.context,),
            "WINDOW",
            "POST_PIXEL",
        )


def remove_draw_handler() -> None:
    """Safely remove the SpaceView3D draw handler."""
    state = get_runtime_state()
    if state.draw_handler is not None:
        try:
            bpy.types.SpaceView3D.draw_handler_remove(state.draw_handler, "WINDOW")
        except ValueError:
            pass
        state.draw_handler = None


@bpy.app.handlers.persistent
def _on_playback_start(scene: bpy.types.Scene, depsgraph=None) -> None:
    get_runtime_state().play_start_frame = int(scene.frame_current)


@bpy.app.handlers.persistent
def _on_playback_stop(scene: bpy.types.Scene, depsgraph=None) -> None:
    get_runtime_state().play_start_frame = None
    _tag_redraw_view3d(bpy.context)


def _playback_handlers():
    return (
        (bpy.app.handlers.animation_playback_pre, _on_playback_start),
        (bpy.app.handlers.animation_playback_post, _on_playback_stop),
    )


def _layer_is_explicit(obj: bpy.types.Object) -> bool:
    """True when the layer was selected on its own (not only through a property)."""
    state = get_runtime_state()
    return obj.name in state.selected_layers or (obj.select_get() and obj.name not in state.implicit_layers)


def _parent_change_targets(scene: bpy.types.Scene, source: str) -> list[str]:
    """Layers a parent change on ``source``'s row applies to (the whole selection if it is in it)."""
    order = [obj.name for obj in sort_by_stack_order(scene.objects)]
    selected = {obj.name for obj in scene.objects if _layer_is_explicit(obj)}
    return parent_targets(source, selected, order)


def _change_parent(context: bpy.types.Context, source: str, parent_name: str | None) -> bool:
    scene = context.scene
    changed = set_layer_parents(scene, _parent_change_targets(scene, source), parent_name)
    if changed:
        sync_scene_layer_visibility(scene)
        _tag_redraw_view3d(context)
    return bool(changed)


def _tag_redraw_view3d(context: bpy.types.Context) -> None:
    if context.screen is None:
        return
    for area in context.screen.areas:
        if area.type == "VIEW_3D":
            area.tag_redraw()


class AE_TIMELINE_OT_canvas_modal(bpy.types.Operator):
    """Interactive modal controller for the docked AE Timeline overlay."""

    bl_idname = "ae_timeline.canvas_modal"
    bl_label = "AE Timeline Canvas"
    bl_options = {"INTERNAL"}

    def invoke(self, context: bpy.types.Context, event: bpy.types.Event):
        if context.area is None or context.area.type != "VIEW_3D":
            self.report({"WARNING"}, "AE Timeline must be opened in a 3D Viewport.")
            return {"CANCELLED"}

        state = get_runtime_state()
        if state.is_running:
            return {"CANCELLED"}

        ensure_draw_handler()
        state.is_running = True
        state.reset_interactions()
        context.scene.ae_timeline.is_active = True
        sync_scene_layer_visibility(context.scene)
        context.window_manager.modal_handler_add(self)
        _tag_redraw_view3d(context)
        return {"RUNNING_MODAL"}

    def modal(self, context: bpy.types.Context, event: bpy.types.Event):
        scene = getattr(context, "scene", None)
        state = get_runtime_state()

        if scene is None or not hasattr(scene, "ae_timeline") or not scene.ae_timeline.is_active:
            self._cleanup(context)
            return {"FINISHED"}

        region = context.region
        if region is None or context.area is None or context.area.type != "VIEW_3D":
            self._set_cursor(context, "")
            return {"PASS_THROUGH"}

        settings = scene.ae_timeline
        layout = compute_layout(
            region.width,
            region.height,
            settings.panel_height,
            settings.split_ratio,
            settings.col_switch_w,
            settings.col_num_w,
        )
        mx = float(event.mouse_region_x)
        my = float(event.mouse_region_y)

        # Typing a property value (click on a blue number): swallow the keyboard
        if state.editing_value is not None:
            if event.type == "LEFTMOUSE" and event.value == "PRESS":
                self._commit_value_edit(context)  # then handle the click normally
            elif event.type not in _MOUSE_EVENT_TYPES and not event.type.startswith("TIMER"):
                if event.value == "PRESS":
                    if event.type == "ESC":
                        state.editing_value = None
                        state.edit_text = ""
                    elif event.type in {"RET", "NUMPAD_ENTER", "TAB"}:
                        self._commit_value_edit(context)
                    elif event.type == "BACK_SPACE":
                        state.edit_text = state.edit_text[:-1]
                    elif event.unicode and event.unicode in _VALUE_EDIT_CHARS:
                        state.edit_text += "." if event.unicode == "," else event.unicode
                    _tag_redraw_view3d(context)
                return {"RUNNING_MODAL"}

        # The open parent dropdown takes all input until it is closed
        if state.menu_layer is not None and not event.type.startswith("TIMER"):
            return self._parent_menu_event(context, event, mx, my)

        # The cursor follows the active drag (and returns to normal when it ends) instead of
        # keeping whatever hover cursor was set before the drag started.
        if event.type in _CURSOR_EVENT_TYPES:
            active = self._active_drag_cursor(state)
            if active is not None:
                self._set_cursor(context, active)

        # Handle active drag states first
        if state.is_scrubbing:
            if event.type == "MOUSEMOVE":
                frame = max(0, int(round(x_to_frame(mx, layout.ruler.x, settings.scroll_x, settings.pixels_per_frame))))
                scene.frame_set(frame)
                sync_scene_layer_visibility(scene)
                _tag_redraw_view3d(context)
                return {"RUNNING_MODAL"}
            if event.type == "LEFTMOUSE" and event.value == "RELEASE":
                state.is_scrubbing = False
                return {"RUNNING_MODAL"}

        if state.is_dragging_keyframes:
            if event.type == "MOUSEMOVE":
                delta_frames = int(round((mx - state.drag_start_x) / max(0.001, settings.pixels_per_frame)))
                step = delta_frames - state.drag_kf_last_delta
                if step != 0:
                    updated: set[tuple[str, str, int]] = set()
                    for lname, pname, kf_frame in sorted(state.selected_keyframes):
                        obj = scene.objects.get(lname)
                        new_frame = max(0, kf_frame + step)
                        if obj is not None and new_frame != kf_frame:
                            move_property_keyframe(obj, pname, kf_frame, new_frame)
                            updated.add((lname, pname, new_frame))
                        else:
                            updated.add((lname, pname, kf_frame))
                    state.selected_keyframes = updated
                    state.drag_kf_last_delta = delta_frames
                    scene.frame_set(scene.frame_current)
                    _tag_redraw_view3d(context)
                return {"RUNNING_MODAL"}
            if event.type == "LEFTMOUSE" and event.value == "RELEASE":
                state.is_dragging_keyframes = False
                state.drag_kf_last_delta = 0
                return {"RUNNING_MODAL"}

        if state.is_dragging_value:
            if event.type == "MOUSEMOVE":
                layer_name, prop_name, comp = state.value_target
                obj = scene.objects.get(layer_name)
                dx = mx - state.value_start_x
                if abs(dx) >= 3.0:
                    state.value_moved = True
                if state.value_moved and obj is not None:
                    multiplier = 10.0 if event.shift else (0.1 if event.ctrl else 1.0)
                    step = PROP_SPECS[prop_name].step * multiplier
                    self._apply_value(
                        context, obj, prop_name, comp, state.value_start + dx * step, state.value_start_all
                    )
                    _tag_redraw_view3d(context)
                return {"RUNNING_MODAL"}
            if event.type == "LEFTMOUSE" and event.value == "RELEASE":
                layer_name, prop_name, comp = state.value_target
                state.is_dragging_value = False
                if state.value_moved:
                    self._undo_push("AE Timeline: Edit Value")
                else:
                    # A plain click opens the text field
                    obj = scene.objects.get(layer_name)
                    values = get_property_values(obj, prop_name) if obj is not None else None
                    if values is not None:
                        state.editing_value = (layer_name, prop_name, comp)
                        state.edit_text = f"{values[comp]:.{PROP_SPECS[prop_name].decimals}f}"
                state.value_target = None
                _tag_redraw_view3d(context)
                return {"RUNNING_MODAL"}

        if state.graph_drag:
            if event.type == "MOUSEMOVE":
                self._graph_drag_move(context, layout, settings, mx, my, shift=event.shift)
                _tag_redraw_view3d(context)
                return {"RUNNING_MODAL"}
            if event.type == "LEFTMOUSE" and event.value == "RELEASE":
                self._graph_drag_finish(context)
                _tag_redraw_view3d(context)
                return {"RUNNING_MODAL"}

        if state.is_box_selecting:
            if event.type == "MOUSEMOVE":
                state.box_end_x = mx
                state.box_end_y = my
                if abs(mx - state.box_start_x) >= 4.0 or abs(my - state.box_start_y) >= 4.0:
                    self._apply_box_selection(context, layout, settings, additive=event.shift)
                _tag_redraw_view3d(context)
                return {"RUNNING_MODAL"}
            if event.type == "LEFTMOUSE" and event.value == "RELEASE":
                state.box_end_x = mx
                state.box_end_y = my
                if abs(mx - state.box_start_x) < 4.0 and abs(my - state.box_start_y) < 4.0:
                    if not event.shift:
                        if settings.show_graph_editor and state.box_zone == "TRACK_BODY":
                            # Graph editor: only drop the keyframe selection, keep the shown properties
                            self._clear_graph_keyframe_selection()
                        else:
                            self._deselect_all(context)
                else:
                    self._apply_box_selection(context, layout, settings, additive=event.shift)
                state.is_box_selecting = False
                state.box_zone = ""
                _tag_redraw_view3d(context)
                return {"RUNNING_MODAL"}

        if state.layer_drag_anchor is not None:
            if event.type == "MOUSEMOVE":
                if abs(my - state.drag_start_y) >= 4.0:
                    state.layer_drag_moved = True
                    self._set_cursor(context, "HAND")
                state.layer_drag_y = my
                _tag_redraw_view3d(context)
                return {"RUNNING_MODAL"}
            if event.type == "LEFTMOUSE" and event.value == "RELEASE":
                self._finish_layer_drag(context, layout, settings, my)
                _tag_redraw_view3d(context)
                return {"RUNNING_MODAL"}
            if event.type in {"ESC", "RIGHTMOUSE"} and event.value == "PRESS":
                state.clear_layer_drag()
                self._set_cursor(context, "")
                _tag_redraw_view3d(context)
                return {"RUNNING_MODAL"}
            if event.type not in _MOUSE_EVENT_TYPES and not event.type.startswith("TIMER"):
                return {"RUNNING_MODAL"}  # no shortcuts in the middle of a drag (wheel still scrolls)

        if state.whip_source is not None:
            if event.type == "MOUSEMOVE":
                self._move_pick_whip(context, layout, settings, mx, my)
                _tag_redraw_view3d(context)
                return {"RUNNING_MODAL"}
            if event.type == "LEFTMOUSE" and event.value == "RELEASE":
                self._move_pick_whip(context, layout, settings, mx, my)
                if state.whip_target and _change_parent(context, state.whip_source, state.whip_target):
                    self._undo_push("AE Timeline: Parent Layers")
                state.clear_pick_whip()
                _tag_redraw_view3d(context)
                return {"RUNNING_MODAL"}
            if event.type in {"ESC", "RIGHTMOUSE"} and event.value == "PRESS":
                state.clear_pick_whip()
                _tag_redraw_view3d(context)
                return {"RUNNING_MODAL"}
            if event.type not in _MOUSE_EVENT_TYPES and not event.type.startswith("TIMER"):
                return {"RUNNING_MODAL"}  # no shortcuts in the middle of a drag (wheel still scrolls)

        if state.drag_bar_layer is not None:
            if event.type == "MOUSEMOVE":
                delta_frames = int(round((mx - state.drag_start_x) / max(0.001, settings.pixels_per_frame)))
                if state.drag_bar_mode == "MOVE":
                    # Every selected layer travels together, keyframes included
                    step = delta_frames - state.drag_bar_last_delta
                    moved_names = move_layer_bars(scene, state.drag_bar_targets, delta_frames, step)
                    if step != 0:
                        state.selected_keyframes = {
                            (ln, pn, fr + step if ln in moved_names else fr)
                            for ln, pn, fr in state.selected_keyframes
                        }
                        state.drag_bar_last_delta = delta_frames
                        scene.frame_set(scene.frame_current)
                else:
                    obj = scene.objects.get(state.drag_bar_layer)
                    if obj is not None:
                        ae = obj.ae_timeline
                        if state.drag_bar_mode == "TRIM_IN":
                            ae.frame_in = min(state.drag_initial_frame_out, state.drag_initial_frame_in + delta_frames)
                        elif state.drag_bar_mode == "TRIM_OUT":
                            ae.frame_out = max(state.drag_initial_frame_in, state.drag_initial_frame_out + delta_frames)
                sync_scene_layer_visibility(scene)
                _tag_redraw_view3d(context)
                return {"RUNNING_MODAL"}
            if event.type == "LEFTMOUSE" and event.value == "RELEASE":
                if state.drag_bar_last_delta != 0:
                    self._undo_push("AE Timeline: Move Layer")
                state.drag_bar_layer = None
                state.drag_bar_mode = None
                state.drag_bar_last_delta = 0
                state.drag_bar_targets = {}
                return {"RUNNING_MODAL"}

        if state.is_panning:
            if event.type == "MOUSEMOVE":
                dx = mx - state.drag_start_x
                dy = my - state.drag_start_y
                settings.scroll_x = state.drag_initial_scroll_x - dx
                settings.scroll_y = max(0.0, state.drag_initial_scroll_y + dy)
                _tag_redraw_view3d(context)
                return {"RUNNING_MODAL"}
            if event.type == "MIDDLEMOUSE" and event.value == "RELEASE":
                state.is_panning = False
                return {"RUNNING_MODAL"}

        if state.drag_col:
            if event.type == "MOUSEMOVE":
                width = clamp(
                    state.drag_initial_col_w + (mx - state.drag_start_x),
                    AETheme.COL_SWITCH_WIDTH if state.drag_col == 1 else AETheme.COL_NUM_WIDTH,
                    AETheme.COL_MAX_WIDTH,
                )
                if state.drag_col == 1:
                    settings.col_switch_w = width
                else:
                    settings.col_num_w = width
                _tag_redraw_view3d(context)
                return {"RUNNING_MODAL"}
            if event.type == "LEFTMOUSE" and event.value == "RELEASE":
                state.drag_col = 0
                return {"RUNNING_MODAL"}

        if state.is_dragging_splitter:
            if event.type == "MOUSEMOVE":
                ratio = state.drag_initial_split_ratio + (mx - state.drag_start_x) / max(1.0, float(region.width))
                settings.split_ratio = clamp(ratio, 0.22, 0.65)
                _tag_redraw_view3d(context)
                return {"RUNNING_MODAL"}
            if event.type == "LEFTMOUSE" and event.value == "RELEASE":
                state.is_dragging_splitter = False
                state.splitter_grip = ""
                return {"RUNNING_MODAL"}

        if state.is_resizing_height:
            if event.type == "MOUSEMOVE":
                dy = my - state.drag_start_y
                settings.panel_height = clamp(
                    state.drag_initial_panel_height + dy,
                    150.0,
                    max(150.0, float(region.height) - 40.0),
                )
                _tag_redraw_view3d(context)
                return {"RUNNING_MODAL"}
            if event.type == "LEFTMOUSE" and event.value == "RELEASE":
                state.is_resizing_height = False
                return {"RUNNING_MODAL"}

        zone = hit_test_zone(mx, my, layout)
        if zone == "OUTSIDE":
            self._set_cursor(context, "")
            state.hovered_whip = None
            if state.hovered_zone != "OUTSIDE":
                state.hovered_zone = "OUTSIDE"
                state.hovered_layer_name = None
                _tag_redraw_view3d(context)
            return {"PASS_THROUGH"}

        if event.type == "MOUSEMOVE" or event.type in _CTRL_KEY_TYPES:
            prev_zone = state.hovered_zone
            prev_layer = state.hovered_layer_name
            state.hovered_zone = zone
            hovered_prop: str | None = None
            if zone in {"LAYER_BODY", "TRACK_BODY"}:
                hovered_layer, hovered_prop = self._row_at_y(context, layout.layer_body.top, my, settings.scroll_y)
                state.hovered_layer_name = hovered_layer
            else:
                state.hovered_layer_name = None
            hovered_value = None
            if zone == "LAYER_BODY" and state.hovered_layer_name and hovered_prop is not None:
                hover_obj = scene.objects.get(state.hovered_layer_name)
                comp = self._value_field_at(hover_obj, hovered_prop, mx, layout) if hover_obj is not None else None
                if comp is not None:
                    hovered_value = (state.hovered_layer_name, hovered_prop, comp)
            hovered_whip = None
            if zone == "LAYER_BODY" and state.hovered_layer_name and hovered_prop is None and layout.layer_body.w > 280.0:
                icon = pickwhip_rect(layout.layer_body.right, 0.0)
                if icon.x <= mx <= icon.right:
                    hovered_whip = state.hovered_layer_name
            if hovered_whip != state.hovered_whip:
                state.hovered_whip = hovered_whip
                _tag_redraw_view3d(context)
            if hovered_value != state.hovered_value:
                state.hovered_value = hovered_value
                _tag_redraw_view3d(context)
            self._set_cursor(
                context,
                "SCROLL_X"
                if hovered_value is not None
                else self._hover_cursor_kind(
                    context, zone, state.hovered_layer_name, hovered_prop, layout, settings, mx, my, event.ctrl
                ),
            )
            if state.hovered_zone != prev_zone or state.hovered_layer_name != prev_layer:
                _tag_redraw_view3d(context)
            # Ctrl presses only refresh the cursor; the key itself still reaches Blender
            return {"RUNNING_MODAL"} if event.type == "MOUSEMOVE" else {"PASS_THROUGH"}

        # AE Keyboard Shortcuts while cursor is inside the AE Timeline panel
        if event.value == "PRESS" and not event.ctrl and not event.alt:
            if event.type in _AE_PROP_SHORTCUTS:
                self._apply_property_shortcut(_AE_PROP_SHORTCUTS[event.type], additive=event.shift)
                _tag_redraw_view3d(context)
                return {"RUNNING_MODAL"}

            if event.type == "HOME" and settings.show_graph_editor:
                # Fit the value axis to the shown curves again
                if not state.graph_auto_height:
                    state.graph_manual_view = self._auto_fit_range(context, layout, settings)
                _tag_redraw_view3d(context)
                return {"RUNNING_MODAL"}

            if event.type == "F9" and state.selected_keyframes:
                # AE Easy Ease on the selected keyframes
                for lname, pname, frame in list(state.selected_keyframes):
                    obj = scene.objects.get(lname)
                    if obj is not None:
                        set_easy_ease(obj, pname, frame)
                scene.frame_set(scene.frame_current)
                self._undo_push("AE Timeline: Easy Ease")
                _tag_redraw_view3d(context)
                return {"RUNNING_MODAL"}

            if event.type == "U":
                self._reveal_animated_properties(context)
                _tag_redraw_view3d(context)
                return {"RUNNING_MODAL"}

            if event.type in {"DEL", "BACK_SPACE"} and state.selected_keyframes:
                self._delete_selected_keyframes(context)
                _tag_redraw_view3d(context)
                return {"RUNNING_MODAL"}

        # During playback a click anywhere on the time side pauses and moves the CTI there
        if (
            event.type == "LEFTMOUSE"
            and event.value == "PRESS"
            and zone in {"RULER", "WORK_AREA", "TRACK_BODY"}
            and context.screen.is_animation_playing
        ):
            bpy.ops.screen.animation_cancel(restore_frame=False)
            self._begin_scrub(context, layout, settings, mx)
            return {"RUNNING_MODAL"}

        # Graph editor: Ctrl + Left Click on a graph line adds a keyframe there
        if (
            event.type == "LEFTMOUSE"
            and event.value == "PRESS"
            and event.ctrl
            and zone == "TRACK_BODY"
            and settings.show_graph_editor
        ):
            g = self._graph_context(context, layout, settings)
            hit = self._curve_under_pointer(context, g, layout, settings, mx, my)
            if hit is not None:
                channel, frame = hit
                frame = max(0, frame)
                insert_key_on_curve(scene, channel.layer, channel.prop, frame)
                state.selected_props.add((channel.layer, channel.prop))
                state.selected_keyframes = {(channel.layer, channel.prop, frame)}
                self._undo_push("AE Timeline: Add Keyframe")
                _tag_redraw_view3d(context)
            return {"RUNNING_MODAL"}

        # Right click on a Position row: context menu with "Separate Dimensions"
        if event.type == "RIGHTMOUSE" and event.value == "PRESS" and zone == "LAYER_BODY":
            menu_layer, menu_prop = self._row_at_y(context, layout.layer_body.top, my, settings.scroll_y)
            if menu_layer is not None and menu_prop in {"Position", *SEPARATED_POSITION}:
                self._open_position_menu(context, menu_layer)
                return {"RUNNING_MODAL"}

        # AE Navigation: Alt + Scroll -> Zoom In/Out; Shift + Scroll -> Horizontal Scroll; Plain Scroll -> Vertical Scroll;
        # Ctrl + Scroll (graph editor, auto-height off) -> vertical value zoom
        if event.type in {"WHEELUPMOUSE", "WHEELDOWNMOUSE"}:
            direction = 1.0 if event.type == "WHEELUPMOUSE" else -1.0

            if event.alt:
                factor = 1.15 if direction > 0 else (1.0 / 1.15)
                old_ppf = settings.pixels_per_frame
                new_ppf = clamp(old_ppf * factor, 1.0, 80.0)
                anchor_x = max(layout.track_body.x, mx)
                anchor_frame = x_to_frame(anchor_x, layout.track_body.x, settings.scroll_x, old_ppf)
                settings.pixels_per_frame = new_ppf
                settings.scroll_x = anchor_frame * new_ppf - (anchor_x - layout.track_body.x)
                _tag_redraw_view3d(context)
                return {"RUNNING_MODAL"}

            if event.ctrl and settings.show_graph_editor and zone == "TRACK_BODY":
                # Graph editor: Ctrl + Scroll zooms the value axis, only with auto-height off
                if not state.graph_auto_height:
                    g = self._graph_context(context, layout, settings)
                    if g.channels:
                        factor = 1.15 if direction > 0 else (1.0 / 1.15)
                        anchor_t = clamp((my - g.plot_y) / max(1.0, g.plot_h), 0.0, 1.0)
                        state.graph_manual_view = zoom_manual_view(
                            g.view, factor, anchor_t, compute_graph_view(g.channels)
                        )
                        _tag_redraw_view3d(context)
                return {"RUNNING_MODAL"}

            if event.shift:
                settings.scroll_x -= direction * 48.0
                _tag_redraw_view3d(context)
                return {"RUNNING_MODAL"}

            # The graph editor has its own vertical navigation; never scroll the sidebar from it
            if settings.show_graph_editor and zone == "TRACK_BODY":
                if not state.graph_auto_height:
                    g = self._graph_context(context, layout, settings)
                    if g.channels:
                        delta = direction * 22.0 / max(1.0, g.plot_h)
                        state.graph_manual_view = pan_manual_view(g.view, delta)
                        _tag_redraw_view3d(context)
                return {"RUNNING_MODAL"}

            settings.scroll_y = max(0.0, settings.scroll_y - direction * 22.0)
            _tag_redraw_view3d(context)
            return {"RUNNING_MODAL"}

        # Middle mouse pan
        if event.type == "MIDDLEMOUSE" and event.value == "PRESS":
            state.is_panning = True
            state.drag_start_x = mx
            state.drag_start_y = my
            state.drag_initial_scroll_x = settings.scroll_x
            state.drag_initial_scroll_y = settings.scroll_y
            return {"RUNNING_MODAL"}

        # Left mouse interactions
        if event.type == "LEFTMOUSE" and event.value == "PRESS":
            if zone == "RESIZE_GRIP":
                state.is_resizing_height = True
                state.drag_start_y = my
                state.drag_initial_panel_height = settings.panel_height
                return {"RUNNING_MODAL"}

            if zone in {"SPLITTER", "COLUMN_DIVIDER"}:
                state.is_dragging_splitter = True
                state.splitter_grip = zone
                state.drag_start_x = mx
                state.drag_initial_split_ratio = settings.split_ratio
                return {"RUNNING_MODAL"}

            if zone in {"COL_DIVIDER_1", "COL_DIVIDER_2"}:
                state.drag_col = 1 if zone == "COL_DIVIDER_1" else 2
                state.drag_start_x = mx
                state.drag_initial_col_w = settings.col_switch_w if state.drag_col == 1 else settings.col_num_w
                return {"RUNNING_MODAL"}

            if zone == "GRAPH_TOGGLE":
                settings.show_graph_editor = not settings.show_graph_editor
                _tag_redraw_view3d(context)
                return {"RUNNING_MODAL"}

            if zone == "GRAPH_AUTO" and settings.show_graph_editor:
                self._toggle_graph_auto_height(context, layout, settings)
                _tag_redraw_view3d(context)
                return {"RUNNING_MODAL"}

            if zone in {"RULER", "WORK_AREA"}:
                self._begin_scrub(context, layout, settings, mx)
                return {"RUNNING_MODAL"}

            if zone == "LAYER_BODY":
                self._handle_layer_click(context, layout, mx, my, settings.scroll_y, event)
                sync_scene_layer_visibility(scene)
                _tag_redraw_view3d(context)
                return {"RUNNING_MODAL"}

            if zone == "TRACK_BODY":
                if settings.show_graph_editor:
                    self._handle_graph_click(context, layout, mx, my, settings, event)
                else:
                    self._handle_track_click(context, layout, mx, my, settings, event)
                _tag_redraw_view3d(context)
                return {"RUNNING_MODAL"}

            return {"RUNNING_MODAL"}

        return {"PASS_THROUGH"}

    def _begin_scrub(self, context: bpy.types.Context, layout, settings, mx: float) -> None:
        """Move the CTI under the pointer and keep following it until the button is released."""
        get_runtime_state().is_scrubbing = True
        frame = max(0, int(round(x_to_frame(mx, layout.ruler.x, settings.scroll_x, settings.pixels_per_frame))))
        context.scene.frame_set(frame)
        sync_scene_layer_visibility(context.scene)
        _tag_redraw_view3d(context)

    # ------------------------------------------------------------ graph editor

    def _graph_context(self, context: bpy.types.Context, layout, settings) -> SimpleNamespace:
        """Channels + value<->screen mapping shared by graph hit-testing and dragging."""
        state = get_runtime_state()
        tb = layout.track_body
        channels = collect_graph_channels(
            context.scene,
            shown_properties(state.selected_props, state.selected_keyframes),
            state.selected_keyframes,
        )
        view = resolve_view(channels, state.graph_view_lock, None if state.graph_auto_height else state.graph_manual_view)
        plot_y, plot_h = plot_area(tb.y, tb.h)
        return SimpleNamespace(
            channels=channels,
            view=view,
            plot_y=plot_y,
            plot_h=plot_h,
            to_x=lambda f: frame_to_x(f, tb.x, settings.scroll_x, settings.pixels_per_frame),
            to_y=lambda v: view.to_y(v, plot_y, plot_h),
        )

    def _begin_graph_drag(self, context, mode: str, g, mx: float, my: float) -> None:
        state = get_runtime_state()
        state.graph_drag = mode
        state.graph_moved = False
        state.graph_start = (mx, my)
        state.graph_view_lock = (g.view.vmin, g.view.vmax)
        if mode in {"MOVE", "SCALE"}:
            state.graph_entries = build_drag_snapshot(context.scene, state.selected_keyframes)

    def _handle_graph_click(self, context, layout, mx: float, my: float, settings, event) -> None:
        state = get_runtime_state()
        g = self._graph_context(context, layout, settings)

        hit = hit_handle(g.channels, mx, my, g.to_x, g.to_y)
        if hit is not None:
            ch, key, side = hit
            if event.alt:
                # Alt: break / straighten the handles, then keep dragging with the new mode
                toggle_handle_break(context.scene, ch, key.point_index)
                context.scene.frame_set(context.scene.frame_current)
            state.graph_handle_info = (ch, key.point_index, side)
            self._begin_graph_drag(context, "HANDLE", g, mx, my)
            return

        hit = hit_key(g.channels, mx, my, g.to_x, g.to_y)
        if hit is not None:
            ch, key = hit
            ident = (ch.layer, ch.prop, key.frame)
            if event.shift:
                if ident in state.selected_keyframes:
                    state.selected_keyframes.discard(ident)
                    return
                state.selected_keyframes.add(ident)
            elif ident not in state.selected_keyframes:
                state.selected_keyframes = {ident}
            self._begin_graph_drag(context, "MOVE", g, mx, my)
            return

        box = screen_box(selected_screen_points(g.channels, g.to_x, g.to_y))
        if box is not None:
            handle = hit_box_handle(box, mx, my)
            if handle:
                state.graph_box_handle = handle
                state.graph_anchor = box_anchor(box, handle)
                self._begin_graph_drag(context, "SCALE", g, mx, my)
                return
            if point_in_box(box, mx, my):
                self._begin_graph_drag(context, "MOVE", g, mx, my)
                return

        self._start_box_select("TRACK_BODY", mx, my)

    def _graph_drag_move(self, context, layout, settings, mx: float, my: float, shift: bool = False) -> None:
        state = get_runtime_state()
        scene = context.scene
        tb = layout.track_body
        ppf = max(0.001, settings.pixels_per_frame)
        view = GraphView(*state.graph_view_lock)
        plot_y, plot_h = plot_area(tb.y, tb.h)
        sx0, sy0 = state.graph_start
        if abs(mx - sx0) >= 2.0 or abs(my - sy0) >= 2.0:
            state.graph_moved = True
        if not state.graph_moved:
            return

        if state.graph_drag == "HANDLE":
            ch, point_index, side = state.graph_handle_info
            hx, hy = mx, my
            key = next((k for k in ch.keys if k.point_index == point_index), None)
            if shift and key is not None:
                key_xy = (
                    frame_to_x(key.frame, tb.x, settings.scroll_x, ppf),
                    view.to_y(key.value, plot_y, plot_h),
                )
                hx, hy = constrain_handle_axis(key_xy, (mx, my))
            frame_x = x_to_frame(hx, tb.x, settings.scroll_x, ppf)
            set_key_handle(scene, ch, point_index, side, frame_x, view.from_y(hy, plot_y, plot_h))
        elif state.graph_drag == "MOVE":
            dx = int(round((mx - sx0) / ppf))
            dy = (my - sy0) * view.span / max(1.0, plot_h)
            apply_graph_transform(scene, state.graph_entries, dx, dy)
        elif state.graph_drag == "SCALE":
            ax_s, ay_s = state.graph_anchor
            handle = state.graph_box_handle
            sx = sy = 1.0
            if handle_scales_time(handle) and abs(sx0 - ax_s) >= 4.0:
                sx = (mx - ax_s) / (sx0 - ax_s)
            if handle_scales_value(handle) and abs(sy0 - ay_s) >= 4.0:
                sy = (my - ay_s) / (sy0 - ay_s)
            apply_graph_transform(
                scene,
                state.graph_entries,
                0,
                0.0,
                sx,
                sy,
                x_to_frame(ax_s, tb.x, settings.scroll_x, ppf),
                view.from_y(ay_s, plot_y, plot_h),
            )
        scene.frame_set(scene.frame_current)

    def _graph_drag_finish(self, context) -> None:
        state = get_runtime_state()
        if state.graph_drag in {"MOVE", "SCALE"} and state.graph_moved:
            mapping = finalize_graph_transform(context.scene, state.graph_entries)
            state.selected_keyframes = {
                (layer, prop, mapping.get((layer, prop, frame), frame))
                for layer, prop, frame in state.selected_keyframes
            }
        if state.graph_moved:
            context.scene.frame_set(context.scene.frame_current)
            self._undo_push("AE Timeline: Edit Graph")
        state.graph_drag = ""
        state.graph_entries = []
        state.graph_view_lock = None
        state.graph_handle_info = None
        state.graph_box_handle = ""
        state.graph_moved = False

    def _curve_under_pointer(self, context, g, layout, settings, mx: float, my: float):
        """(channel, frame) of a graph line under the pointer, ignoring spots on a keyframe."""
        if not g.channels or hit_key(g.channels, mx, my, g.to_x, g.to_y) is not None:
            return None
        tb = layout.track_body
        return hit_curve(
            context.scene, g.channels, mx, my, g.to_x, g.to_y,
            lambda px: x_to_frame(px, tb.x, settings.scroll_x, settings.pixels_per_frame),
        )

    def _auto_fit_range(self, context, layout, settings) -> tuple[float, float] | None:
        """The auto-height value range of the graph as (vmin, vmax), or None without curves."""
        g = self._graph_context(context, layout, settings)
        if not g.channels:
            return None
        fit = compute_graph_view(g.channels)
        return fit.vmin, fit.vmax

    def _toggle_graph_auto_height(self, context, layout, settings) -> None:
        """Switch auto-height; turning it off freezes the current range for manual zooming."""
        state = get_runtime_state()
        if state.graph_auto_height:
            state.graph_manual_view = self._auto_fit_range(context, layout, settings)
        state.graph_auto_height = not state.graph_auto_height

    def _graph_hover_cursor(self, context, layout, settings, mx: float, my: float) -> str:
        g = self._graph_context(context, layout, settings)
        if not g.channels:
            return None
        fit = compute_graph_view(g.channels)
        return fit.vmin, fit.vmax

    def _toggle_graph_auto_height(self, context, layout, settings) -> None:
        """Switch auto-height; turning it off freezes the current range for manual zooming."""
        state = get_runtime_state()
        if state.graph_auto_height:
            state.graph_manual_view = self._auto_fit_range(context, layout, settings)
        state.graph_auto_height = not state.graph_auto_height

    def _graph_hover_cursor(self, context, layout, settings, mx: float, my: float, ctrl: bool = False) -> str:
        g = self._graph_context(context, layout, settings)
        if ctrl and self._curve_under_pointer(context, g, layout, settings, mx, my) is not None:
            return "COPY"  # arrow with a plus: Ctrl + click adds a keyframe here
        box = screen_box(selected_screen_points(g.channels, g.to_x, g.to_y))
        if box is None:
            return ""
        handle = hit_box_handle(box, mx, my)
        if handle is None:
            return ""
        if handle in {"L", "R"}:
            return "MOVE_X"
        if handle in {"T", "B"}:
            return "MOVE_Y"
        return "SCROLL_XY"

    def _open_position_menu(self, context: bpy.types.Context, layer_name: str) -> None:
        obj = context.scene.objects.get(layer_name)
        if obj is None:
            return
        separated = bool(obj.ae_timeline.separate_position)

        def draw(menu, _context) -> None:
            op = menu.layout.operator(
                "ae_timeline.toggle_separate_dimensions",
                text="Separate Dimensions",
                icon="CHECKBOX_HLT" if separated else "CHECKBOX_DEHLT",
            )
            op.layer_name = layer_name

        context.window_manager.popup_menu(draw, title="Position")

    def _move_pick_whip(self, context, layout, settings, mx: float, my: float) -> None:
        """Follow the pointer and find the layer row that can become the parent."""
        state = get_runtime_state()
        state.whip_x, state.whip_y = mx, my
        state.whip_target = None
        lb = layout.layer_body
        if not lb.contains(mx, my):
            return
        layers = collect_scene_layers(context, state.expanded_layers, state.selected_layers, state.visible_props)
        first_top = lb.top + settings.scroll_y
        blocks = zip(layers, layer_row_bottoms(layers, first_top), layer_block_heights(layers))
        for layer, row_y, height in blocks:
            block_top = row_y + AETheme.ROW_HEIGHT
            if block_top - height <= my <= block_top:  # the layer row or one of its properties
                candidate = context.scene.objects.get(layer.name)
                targets = _parent_change_targets(context.scene, state.whip_source)
                if candidate is not None and any(
                    not is_same_or_descendant(candidate, context.scene.objects.get(name)) for name in targets
                ):
                    state.whip_target = layer.name
                return

    def _open_parent_menu(self, context, layout, scroll_y: float, layer_name: str) -> None:
        """Open the parent dropdown under the box of ``layer_name``."""
        state = get_runtime_state()
        layers = collect_scene_layers(context, state.expanded_layers, state.selected_layers, state.visible_props)
        lb = layout.layer_body
        for layer, row_y in zip(layers, layer_row_bottoms(layers, lb.top + scroll_y)):
            if layer.name == layer_name:
                box = parent_box_rect(lb.right, row_y)
                state.close_parent_menu()
                state.menu_layer = layer_name
                state.menu_anchor = (box.x, box.y, box.w, box.h)
                state.hovered_whip = None
                self._set_cursor(context, "")
                return

    def _parent_menu_event(self, context, event, mx: float, my: float) -> set[str]:
        """Input while the dropdown is open.

        An entry is picked by clicking it, or by pressing on the box and releasing on the entry.
        Clicking anywhere else, Esc or a right click closes the dropdown.
        """
        state = get_runtime_state()
        region = context.region
        menu = parent_menu(context, region.width, region.height)
        if menu is None:  # the layer no longer exists
            state.close_parent_menu()
            return {"PASS_THROUGH"}
        entries, geo = menu
        index = geo.item_at(mx, my)

        if event.type in {"MOUSEMOVE", "INBETWEEN_MOUSEMOVE"}:
            if index != state.menu_hover:
                state.menu_hover = index
                _tag_redraw_view3d(context)
        elif event.type in {"WHEELUPMOUSE", "WHEELDOWNMOUSE"}:
            step = -40.0 if event.type == "WHEELUPMOUSE" else 40.0
            state.menu_scroll = clamp(state.menu_scroll + step, 0.0, geo.max_scroll)
            _tag_redraw_view3d(context)
        elif event.type == "LEFTMOUSE" and event.value in {"PRESS", "RELEASE"}:
            if index is not None:
                _label, name, enabled = entries[index]
                if enabled:
                    source = state.menu_layer
                    state.close_parent_menu()
                    if _change_parent(context, source, name or None):
                        self._undo_push("AE Timeline: Parent Layers")
                    _tag_redraw_view3d(context)
            elif event.value == "PRESS" and not geo.panel.contains(mx, my):
                state.close_parent_menu()
                _tag_redraw_view3d(context)
                if not (0.0 <= mx <= region.width and 0.0 <= my <= region.height):
                    return {"PASS_THROUGH"}  # a click in another editor still works
        elif event.type in {"ESC", "RIGHTMOUSE"} and event.value == "PRESS":
            state.close_parent_menu()
            _tag_redraw_view3d(context)
        return {"RUNNING_MODAL"}

    def _undo_push(self, message: str) -> None:
        try:
            bpy.ops.ed.undo_push(message=message)
        except RuntimeError:
            pass

    def _value_field_at(self, obj: bpy.types.Object, prop_name: str, mx: float, layout) -> int | None:
        """Index of the blue value component under mx in a property row, or None."""
        if layout.layer_body.w <= 280.0:
            return None
        values = get_property_values(obj, prop_name)
        if values is None:
            return None
        texts = format_value_components(prop_name, values)
        slot = SCALE_CHAIN_SLOT if prop_name == "Scale" else 0.0
        _x0, spans = value_field_layout(texts, layout.layer_body.right, lambda t: measure_text_width(t, 10), slot)
        for i, (x0, x1) in enumerate(spans):
            if x0 - 3.0 <= mx <= x1 + 3.0:
                return i
        return None

    def _apply_value(
        self,
        context: bpy.types.Context,
        obj: bpy.types.Object,
        prop_name: str,
        comp: int,
        value: float,
        base: tuple[float, ...] | None = None,
    ) -> None:
        """Write a property value; with the stopwatch on, also key it at the current frame.

        With the Scale chain on, the other components follow ``base`` (the values before the edit
        started) so scrubbing keeps their ratio.
        """
        if prop_name == "Scale" and obj.ae_timeline.link_scale:
            start = base if base else get_property_values(obj, prop_name)
            for i, v in enumerate(linked_scale_values(start, comp, value)):
                set_property_value(obj, prop_name, i, v)
        elif not set_property_value(obj, prop_name, comp, value):
            return
        if get_property_keyframes(obj, prop_name):
            insert_property_keyframe(obj, prop_name, int(context.scene.frame_current))
        obj.update_tag()

    def _commit_value_edit(self, context: bpy.types.Context) -> None:
        state = get_runtime_state()
        target, text = state.editing_value, state.edit_text
        state.editing_value = None
        state.edit_text = ""
        if target is None:
            return
        try:
            value = float(text)
        except ValueError:
            return
        layer_name, prop_name, comp = target
        obj = context.scene.objects.get(layer_name)
        if obj is not None:
            self._apply_value(context, obj, prop_name, comp, value)
            self._undo_push("AE Timeline: Edit Value")

    @staticmethod
    def _active_drag_cursor(state) -> str | None:
        """Cursor to show while a drag is running, or None when no drag is active."""
        if state.is_resizing_height:
            return "MOVE_Y"
        if state.is_dragging_splitter:
            return "MOVE_X"
        if state.is_dragging_value:
            return "SCROLL_X"
        if state.whip_source is not None:
            return ""
        if state.layer_drag_anchor is not None:
            return "HAND" if state.layer_drag_moved else ""
        if state.drag_bar_layer is not None:
            return "MOVE_X" if state.drag_bar_mode in {"TRIM_IN", "TRIM_OUT"} else ""
        if (
            state.is_scrubbing
            or state.is_dragging_keyframes
            or state.is_box_selecting
            or state.is_panning
            or state.graph_drag
        ):
            return ""
        return None

    def _set_cursor(self, context: bpy.types.Context, kind: str) -> None:
        """Apply a window modal cursor ("MOVE_X", "MOVE_Y") or restore the default with ""."""
        state = get_runtime_state()
        window = getattr(context, "window", None)
        if window is None or kind == state.cursor_kind:
            return
        if state.cursor_kind:
            window.cursor_modal_restore()
        if kind:
            window.cursor_modal_set(kind)
        state.cursor_kind = kind

    def _hover_cursor_kind(
        self,
        context: bpy.types.Context,
        zone: str,
        layer_name: str | None,
        prop_name: str | None,
        layout,
        settings,
        mx: float,
        my: float,
        ctrl: bool = False,
    ) -> str:
        """Cursor for the hovered spot: resize arrows on grips and on layer bar edges."""
        kind = cursor_for_zone(zone)
        if not kind and zone == "TRACK_BODY" and settings.show_graph_editor:
            return self._graph_hover_cursor(context, layout, settings, mx, my, ctrl)
        if kind or zone != "TRACK_BODY" or layer_name is None or prop_name is not None:
            return kind
        obj = context.scene.objects.get(layer_name)
        if obj is None:
            return ""
        frame_in, frame_out = ensure_object_ae_range(obj, context.scene)
        x1 = frame_to_x(frame_in, layout.track_body.x, settings.scroll_x, settings.pixels_per_frame)
        x2 = frame_to_x(frame_out, layout.track_body.x, settings.scroll_x, settings.pixels_per_frame)
        return "MOVE_X" if bar_hit_mode(mx, x1, x2) in {"TRIM_IN", "TRIM_OUT"} else ""

    def _row_at_y(
        self,
        context: bpy.types.Context,
        body_top_y: float,
        my: float,
        scroll_y: float,
    ) -> tuple[str | None, str | None]:
        """Return (layer_name, prop_name_or_None) at screen Y."""
        state = get_runtime_state()
        layers = collect_scene_layers(context, state.expanded_layers, state.selected_layers, state.visible_props)
        cursor_y = body_top_y + scroll_y
        for layer in layers:
            row_y = cursor_y - AETheme.ROW_HEIGHT
            cursor_y = row_y
            if row_y <= my <= row_y + AETheme.ROW_HEIGHT:
                return layer.name, None
            if layer.expanded:
                for prop_name in layer.properties:
                    sub_y = cursor_y - AETheme.SUB_ROW_HEIGHT
                    cursor_y = sub_y
                    if sub_y <= my <= sub_y + AETheme.SUB_ROW_HEIGHT:
                        return layer.name, prop_name
        return None, None

    def _apply_property_shortcut(self, prop_name: str, additive: bool = False) -> None:
        """AE-style P/S/R/A/T shortcut to solo/toggle transform properties on selected layers."""
        state = get_runtime_state()
        if not state.selected_layers:
            return
        for lname in state.selected_layers:
            current = state.visible_props.get(lname, TRANSFORM_PROPERTIES)
            if additive:
                if lname not in state.expanded_layers:
                    state.expanded_layers.add(lname)
                    state.visible_props[lname] = (prop_name,)
                elif prop_name in current:
                    remaining = tuple(p for p in current if p != prop_name)
                    if remaining:
                        state.visible_props[lname] = remaining
                    else:
                        state.expanded_layers.discard(lname)
                else:
                    ordered = tuple(p for p in TRANSFORM_PROPERTIES if p in current or p == prop_name)
                    state.visible_props[lname] = ordered
            else:
                if lname in state.expanded_layers and current == (prop_name,):
                    state.expanded_layers.discard(lname)
                else:
                    state.expanded_layers.add(lname)
                    state.visible_props[lname] = (prop_name,)

    def _reveal_animated_properties(self, context: bpy.types.Context) -> None:
        """AE-style 'U' shortcut to reveal only properties that have keyframes."""
        state = get_runtime_state()
        targets = state.selected_layers if state.selected_layers else {obj.name for obj in context.scene.objects}
        for lname in targets:
            obj = context.scene.objects.get(lname)
            if obj is None:
                continue
            anim_map = get_all_layer_keyframes(obj)
            anim_props = tuple(p for p in TRANSFORM_PROPERTIES if p in anim_map)
            if anim_props:
                state.expanded_layers.add(lname)
                state.visible_props[lname] = anim_props
            else:
                state.expanded_layers.discard(lname)

    def _delete_selected_keyframes(self, context: bpy.types.Context) -> None:
        state = get_runtime_state()
        scene = context.scene
        for lname, pname, frame in list(state.selected_keyframes):
            obj = scene.objects.get(lname)
            if obj is not None:
                delete_property_keyframe(obj, pname, frame)
        state.selected_keyframes.clear()
        scene.frame_set(scene.frame_current)

    def _clear_graph_keyframe_selection(self) -> None:
        """Drop the keyframe selection but keep their properties shown in the graph.

        The graph displays properties that are selected or that own selected keyframes. Keyframes
        selected in the normal view are not backed by a property selection, so clearing them
        directly would make the whole graph vanish; promote their properties first.
        """
        state = get_runtime_state()
        state.selected_props |= {(layer, prop) for layer, prop, _frame in state.selected_keyframes}
        state.selected_keyframes.clear()

    def _deselect_all(self, context: bpy.types.Context) -> None:
        state = get_runtime_state()
        state.selected_layers.clear()
        state.selection_anchor = None
        state.selected_keyframes.clear()
        state.clear_prop_selection()
        bpy.ops.object.select_all(action="DESELECT")
        context.view_layer.objects.active = None

    def _select_layer_object(self, context: bpy.types.Context, obj: bpy.types.Object, additive: bool = False) -> None:
        state = get_runtime_state()
        if not additive:
            state.selected_layers.clear()
            state.clear_prop_selection()
            bpy.ops.object.select_all(action="DESELECT")
            state.selection_anchor = obj.name

        state.selected_layers.add(obj.name)
        if not obj.hide_viewport:
            obj.select_set(True)
            context.view_layer.objects.active = obj

    def _select_layer_range(self, context: bpy.types.Context, obj: bpy.types.Object) -> None:
        """Select every layer between the last clicked layer (anchor) and ``obj``, inclusive."""
        state = get_runtime_state()
        layers = collect_scene_layers(context, state.expanded_layers, state.selected_layers, state.visible_props)
        range_names = layer_range_names([layer.name for layer in layers], state.selection_anchor or "", obj.name)
        if not range_names:
            # No usable anchor (e.g. after deselecting or deleting the anchor): fall back to plain add
            self._select_layer_object(context, obj, additive=True)
            state.selection_anchor = obj.name
            return

        state.selected_layers.clear()
        state.clear_prop_selection()
        bpy.ops.object.select_all(action="DESELECT")
        for name in range_names:
            target = context.scene.objects.get(name)
            if target is None:
                continue
            state.selected_layers.add(name)
            if not target.hide_viewport:
                target.select_set(True)
        if not obj.hide_viewport:
            context.view_layer.objects.active = obj

    def _implicit_select_layer(self, context: bpy.types.Context, obj: bpy.types.Object) -> None:
        """Select a layer because one of its properties was selected first (border-only visual)."""
        state = get_runtime_state()
        if _layer_is_explicit(obj):
            return
        state.implicit_layers.add(obj.name)
        if not obj.hide_viewport:
            obj.select_set(True)
            context.view_layer.objects.active = obj

    def _select_property(
        self,
        context: bpy.types.Context,
        obj: bpy.types.Object,
        prop_name: str,
        additive: bool,
    ) -> None:
        state = get_runtime_state()
        key = (obj.name, prop_name)
        if additive:
            if key in state.selected_props:
                state.selected_props.discard(key)
                if not any(k[0] == obj.name for k in state.selected_props):
                    state.implicit_layers.discard(obj.name)
                return
            state.selected_props.add(key)
            self._implicit_select_layer(context, obj)
            return

        explicit = _layer_is_explicit(obj)
        state.selected_keyframes.clear()
        state.clear_prop_selection()
        if not explicit:
            state.selected_layers.clear()
            bpy.ops.object.select_all(action="DESELECT")
        state.selected_props = {key}
        if not explicit:
            self._implicit_select_layer(context, obj)

    def _start_box_select(self, zone: str, mx: float, my: float) -> None:
        state = get_runtime_state()
        state.is_box_selecting = True
        state.box_zone = zone
        state.box_start_x = mx
        state.box_start_y = my
        state.box_end_x = mx
        state.box_end_y = my

    def _apply_box_selection(self, context: bpy.types.Context, layout, settings, additive: bool = False) -> None:
        state = get_runtime_state()
        bx1 = min(state.box_start_x, state.box_end_x)
        bx2 = max(state.box_start_x, state.box_end_x)
        by1 = min(state.box_start_y, state.box_end_y)
        by2 = max(state.box_start_y, state.box_end_y)

        layers = collect_scene_layers(context, state.expanded_layers, state.selected_layers, state.visible_props)
        cursor_y = layout.layer_body.top + settings.scroll_y

        if state.box_zone == "TRACK_BODY" and settings.show_graph_editor:
            g = self._graph_context(context, layout, settings)
            if not additive:
                self._clear_graph_keyframe_selection()
            for ch in g.channels:
                for key in ch.keys:
                    kx, ky = g.to_x(key.frame), g.to_y(key.value)
                    if bx1 <= kx <= bx2 and by1 <= ky <= by2:
                        state.selected_keyframes.add((ch.layer, ch.prop, key.frame))
            return

        if state.box_zone == "TRACK_BODY":
            if not additive:
                state.selected_keyframes.clear()
                state.clear_prop_selection()
            for layer in layers:
                cursor_y -= AETheme.ROW_HEIGHT
                if not layer.expanded:
                    continue
                for prop_name in layer.properties:
                    sub_y = cursor_y - AETheme.SUB_ROW_HEIGHT
                    cursor_y = sub_y
                    sub_cy = sub_y + AETheme.SUB_ROW_HEIGHT * 0.5
                    if by1 <= sub_cy <= by2:
                        for kf in layer.keyframes.get(prop_name, []):
                            kx = frame_to_x(kf.frame, layout.track_body.x, settings.scroll_x, settings.pixels_per_frame)
                            if bx1 <= kx <= bx2:
                                state.selected_keyframes.add((layer.name, prop_name, kf.frame))
            return

        if state.box_zone == "LAYER_BODY":
            if not additive:
                state.selected_layers.clear()
                state.clear_prop_selection()
                bpy.ops.object.select_all(action="DESELECT")
            for layer in layers:
                row_y = cursor_y - AETheme.ROW_HEIGHT
                cursor_y = row_y
                if row_y + AETheme.ROW_HEIGHT >= by1 and row_y <= by2:
                    state.selected_layers.add(layer.name)
                    obj = context.scene.objects.get(layer.name)
                    if obj is not None and not obj.hide_viewport:
                        obj.select_set(True)
                        context.view_layer.objects.active = obj
                if layer.expanded:
                    for prop_name in layer.properties:
                        sub_y = cursor_y - AETheme.SUB_ROW_HEIGHT
                        cursor_y = sub_y
                        if sub_y + AETheme.SUB_ROW_HEIGHT >= by1 and sub_y <= by2:
                            state.selected_props.add((layer.name, prop_name))
                            prop_obj = context.scene.objects.get(layer.name)
                            if prop_obj is not None:
                                self._implicit_select_layer(context, prop_obj)

    def _handle_layer_click(
        self,
        context: bpy.types.Context,
        layout,
        mx: float,
        my: float,
        scroll_y: float,
        event: bpy.types.Event,
    ) -> None:
        state = get_runtime_state()
        layer_name, prop_name = self._row_at_y(context, layout.layer_body.top, my, scroll_y)
        if layer_name is None:
            self._start_box_select("LAYER_BODY", mx, my)
            return

        obj = context.scene.objects.get(layer_name)
        if obj is None:
            return

        # Expanded property sub-row interactions (< ◇ > navigator & Stopwatch)
        if prop_name is not None:
            current_frame = int(context.scene.frame_current)
            kfs = get_property_keyframes(obj, prop_name)

            # '<' previous keyframe
            if 8.0 <= mx < 17.5:
                prev_frames = [kf.frame for kf in kfs if kf.frame < current_frame]
                if prev_frames:
                    context.scene.frame_set(prev_frames[-1])
                return

            # '◇' add/remove keyframe at current frame
            if 17.5 <= mx < 28.0:
                if any(kf.frame == current_frame for kf in kfs):
                    delete_property_keyframe(obj, prop_name, current_frame)
                else:
                    insert_property_keyframe(obj, prop_name, current_frame)
                return

            # '>' next keyframe
            if 28.0 <= mx <= 38.0:
                next_frames = [kf.frame for kf in kfs if kf.frame > current_frame]
                if next_frames:
                    context.scene.frame_set(next_frames[0])
                return

            # Stopwatch toggle (just left of the Layer Name column start)
            if layout.col2_x - 8.0 <= mx <= layout.col2_x + 7.0:
                if kfs:
                    clear_property_keyframes(obj, prop_name)
                    state.selected_keyframes = {
                        k for k in state.selected_keyframes if not (k[0] == layer_name and k[1] == prop_name)
                    }
                else:
                    insert_property_keyframe(obj, prop_name, current_frame)
                return

            # Scale chain toggle (left of the values)
            if prop_name == "Scale" and layout.layer_body.w > 280.0:
                texts = format_value_components(prop_name, get_property_values(obj, prop_name))
                chain_x0, _spans = value_field_layout(
                    texts, layout.layer_body.right, lambda t: measure_text_width(t, 10), SCALE_CHAIN_SLOT
                )
                chain = scale_chain_rect(chain_x0, 0.0, AETheme.SUB_ROW_HEIGHT)
                if chain.x <= mx <= chain.right:
                    obj.ae_timeline.link_scale = not obj.ae_timeline.link_scale
                    self._undo_push("AE Timeline: Toggle Scale Link")
                    return

            # Blue value number: drag to scrub, click to type
            comp = self._value_field_at(obj, prop_name, mx, layout)
            if comp is not None:
                state.is_dragging_value = True
                state.value_target = (layer_name, prop_name, comp)
                state.value_start_x = mx
                state.value_start_all = get_property_values(obj, prop_name)
                state.value_start = state.value_start_all[comp]
                state.value_moved = False
                return

            # Property name / value area: select the property row (shift = toggle)
            if mx > layout.col2_x + 7.0:
                self._select_property(context, obj, prop_name, additive=event.shift)
                return

            self._start_box_select("LAYER_BODY", mx, my)
            return

        # Parent layer row interactions
        # Eye visibility toggle (x: 4..22)
        if 4.0 <= mx <= 22.0:
            ensure_object_ae_range(obj, context.scene)
            obj.ae_timeline.enabled = not obj.ae_timeline.enabled
            return

        # Disclosure arrow (x: 23..35)
        if 23.0 <= mx <= 35.0:
            if layer_name in state.expanded_layers:
                state.expanded_layers.remove(layer_name)
            else:
                state.expanded_layers.add(layer_name)
                state.visible_props[layer_name] = TRANSFORM_PROPERTIES
            return

        lb = layout.layer_body
        # Parent & Link: neither the pick whip nor the dropdown changes the layer selection
        if lb.w > 280.0:
            icon = pickwhip_rect(lb.right, 0.0)
            if icon.x <= mx <= icon.right:
                state.whip_source = layer_name
                state.whip_target = None
                state.whip_x, state.whip_y = mx, my
                return
            box = parent_box_rect(lb.right, 0.0)
            if box.x <= mx <= box.right:
                self._open_parent_menu(context, layout, scroll_y, layer_name)
                return

        # Layer Name cell (matches AE: clicking the Layer Name selects the layer)
        name_cell_x = lb.x + layout.col2_x
        name_cell_right = (lb.right - AETheme.PARENT_COL_WIDTH - 6.0) if lb.w > 280.0 else (lb.right - 6.0)
        if name_cell_x <= mx <= name_cell_right:
            self._begin_layer_drag(context, obj, my, additive=event.shift)
        else:
            self._start_box_select("LAYER_BODY", mx, my)

    def _begin_layer_drag(self, context, obj: bpy.types.Object, my: float, additive: bool) -> None:
        """Press on a layer name: select it and get ready to drag the selection up or down."""
        state = get_runtime_state()
        # Pressing an already selected layer keeps the selection so the whole group can be dragged;
        # if the mouse is released without moving, only that layer stays selected.
        keep_selection = not additive and _layer_is_explicit(obj)
        if additive:
            self._select_layer_range(context, obj)
        elif not keep_selection:
            self._select_layer_object(context, obj)
        else:
            state.selection_anchor = obj.name
        state.layer_drag_anchor = obj.name
        state.layer_drag_names = {o.name for o in context.scene.objects if _layer_is_explicit(o)} | {obj.name}
        state.layer_drag_select_on_click = keep_selection
        state.layer_drag_moved = False
        state.layer_drag_y = my
        state.drag_start_y = my

    def _finish_layer_drag(self, context, layout, settings, my: float) -> None:
        state = get_runtime_state()
        if state.layer_drag_moved:
            layers = collect_scene_layers(context, state.expanded_layers, state.selected_layers, state.visible_props)
            insert_at, _gap_y = layer_drop_target(
                my, layer_block_heights(layers), layout.layer_body.top + settings.scroll_y
            )
            names = [layer.name for layer in layers]
            new_names = reorder_names(names, state.layer_drag_names, insert_at)
            if new_names != names:
                apply_stack_order(context.scene, new_names)
                self._undo_push("AE Timeline: Reorder Layers")
        elif state.layer_drag_select_on_click:
            obj = context.scene.objects.get(state.layer_drag_anchor)
            if obj is not None:
                self._select_layer_object(context, obj)
        state.clear_layer_drag()
        self._set_cursor(context, "")

    def _handle_track_click(
        self,
        context: bpy.types.Context,
        layout,
        mx: float,
        my: float,
        settings,
        event: bpy.types.Event,
    ) -> None:
        state = get_runtime_state()
        layer_name, prop_name = self._row_at_y(context, layout.track_body.top, my, settings.scroll_y)
        if layer_name is None:
            self._start_box_select("TRACK_BODY", mx, my)
            return

        obj = context.scene.objects.get(layer_name)
        if obj is None:
            return

        # Sub-row keyframe click & drag (or box-select when clicking empty space)
        if prop_name is not None:
            kfs = get_property_keyframes(obj, prop_name)
            hit_kf = None
            for kf in kfs:
                kx = frame_to_x(kf.frame, layout.track_body.x, settings.scroll_x, settings.pixels_per_frame)
                if abs(mx - kx) <= 9.0:
                    hit_kf = (layer_name, prop_name, kf.frame)
                    break

            if hit_kf is not None:
                if event.shift:
                    if hit_kf in state.selected_keyframes:
                        state.selected_keyframes.remove(hit_kf)
                    else:
                        state.selected_keyframes.add(hit_kf)
                elif hit_kf not in state.selected_keyframes:
                    state.selected_keyframes = {hit_kf}
                    state.clear_prop_selection()
                state.is_dragging_keyframes = True
                state.drag_start_x = mx
                state.drag_kf_last_delta = 0
            else:
                self._start_box_select("TRACK_BODY", mx, my)
            return

        # Parent layer duration bar click & drag (or box-select outside bar)
        frame_in, frame_out = ensure_object_ae_range(obj, context.scene)
        bar_x1 = frame_to_x(frame_in, layout.track_body.x, settings.scroll_x, settings.pixels_per_frame)
        bar_x2 = frame_to_x(frame_out, layout.track_body.x, settings.scroll_x, settings.pixels_per_frame)

        bar_mode = bar_hit_mode(mx, bar_x1, bar_x2)
        if bar_mode is not None:
            # Grabbing a bar of an already selected layer keeps the whole selection so the group moves together
            if event.shift:
                self._select_layer_range(context, obj)
            elif not _layer_is_explicit(obj):
                self._select_layer_object(context, obj)
            else:
                state.selection_anchor = obj.name
            state.drag_bar_targets = {}
            if bar_mode == "MOVE":
                for target in context.scene.objects:
                    if target.name == layer_name or _layer_is_explicit(target):
                        state.drag_bar_targets[target.name] = ensure_object_ae_range(target, context.scene)
            state.drag_bar_layer = layer_name
            state.drag_start_x = mx
            state.drag_initial_frame_in = frame_in
            state.drag_initial_frame_out = frame_out
            state.drag_bar_mode = bar_mode
            state.drag_bar_last_delta = 0
        else:
            self._start_box_select("TRACK_BODY", mx, my)

    def _cleanup(self, context: bpy.types.Context) -> None:
        state = get_runtime_state()
        self._set_cursor(context, "")
        state.is_running = False
        state.reset_interactions()
        remove_draw_handler()
        _tag_redraw_view3d(context)


class AE_TIMELINE_OT_toggle_separate_dimensions(bpy.types.Operator):
    """Split Position into independent X / Y / Z Position properties (After Effects)."""

    bl_idname = "ae_timeline.toggle_separate_dimensions"
    bl_label = "Separate Dimensions"
    bl_options = {"UNDO", "INTERNAL"}

    layer_name: bpy.props.StringProperty(name="Layer", default="")

    def execute(self, context: bpy.types.Context):
        obj = context.scene.objects.get(self.layer_name)
        if obj is None:
            return {"CANCELLED"}

        obj.ae_timeline.separate_position = not obj.ae_timeline.separate_position

        # Selections that point at the old Position rows no longer exist
        state = get_runtime_state()
        position_rows = {"Position", *SEPARATED_POSITION}
        state.selected_props = {
            k for k in state.selected_props if not (k[0] == obj.name and k[1] in position_rows)
        }
        state.selected_keyframes = {
            k for k in state.selected_keyframes if not (k[0] == obj.name and k[1] in position_rows)
        }
        _tag_redraw_view3d(context)
        return {"FINISHED"}


class AE_TIMELINE_OT_set_parent(bpy.types.Operator):
    """Parent this layer (or every selected layer) to another layer, keeping it in place."""

    bl_idname = "ae_timeline.set_parent"
    bl_label = "Parent & Link"
    bl_options = {"UNDO", "INTERNAL"}

    layer_name: bpy.props.StringProperty(name="Layer", default="")
    parent_name: bpy.props.StringProperty(name="Parent", default="")  # empty = None

    def execute(self, context: bpy.types.Context):
        changed = _change_parent(context, self.layer_name, self.parent_name or None)
        return {"FINISHED"} if changed else {"CANCELLED"}


class AE_TIMELINE_OT_toggle(bpy.types.Operator):
    """Toggle the After Effects-style timeline overlay in the 3D Viewport."""

    bl_idname = "ae_timeline.toggle_timeline"
    bl_label = "Toggle AE Timeline"
    bl_description = "Show or hide the docked After Effects-style timeline (Alt+Shift+T)"

    def execute(self, context: bpy.types.Context):
        settings = context.scene.ae_timeline
        state = get_runtime_state()

        if settings.is_active:
            settings.is_active = False
            state.is_running = False
            state.reset_interactions()
            remove_draw_handler()
            _tag_redraw_view3d(context)
            return {"FINISHED"}

        settings.is_active = True
        ensure_draw_handler()
        sync_scene_layer_visibility(context.scene)
        if not state.is_running:
            bpy.ops.ae_timeline.canvas_modal("INVOKE_DEFAULT")
        _tag_redraw_view3d(context)
        return {"FINISHED"}


CLASSES = (
    AE_TIMELINE_OT_canvas_modal,
    AE_TIMELINE_OT_toggle,
    AE_TIMELINE_OT_toggle_separate_dimensions,
    AE_TIMELINE_OT_set_parent,
)


def _register_keymap() -> None:
    wm = bpy.context.window_manager
    kc = wm.keyconfigs.addon
    if kc is None:
        return
    km = kc.keymaps.new(name="3D View", space_type="VIEW_3D")
    kmi = km.keymap_items.new("ae_timeline.toggle_timeline", type="T", value="PRESS", alt=True, shift=True)
    _ADDON_KEYMAPS.append((km, kmi))


def _unregister_keymap() -> None:
    for km, kmi in _ADDON_KEYMAPS:
        km.keymap_items.remove(kmi)
    _ADDON_KEYMAPS.clear()


def register() -> None:
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    _register_keymap()
    for handlers, callback in _playback_handlers():
        if callback not in handlers:
            handlers.append(callback)


def unregister() -> None:
    _unregister_keymap()
    for handlers, callback in _playback_handlers():
        if callback in handlers:
            handlers.remove(callback)
    state = get_runtime_state()
    state.play_start_frame = None
    if state.cursor_kind and bpy.context.window is not None:
        bpy.context.window.cursor_modal_restore()
    state.cursor_kind = ""
    state.is_running = False
    state.reset_interactions()
    remove_draw_handler()
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
