"""Modal operator, keymap, and draw handler lifecycle for the AE Timeline canvas."""

from __future__ import annotations

import bpy

from ..core.layer_model import collect_scene_layers
from ..core.state import get_runtime_state
from ..core.time_math import clamp, frame_to_x, x_to_frame
from ..properties.timeline_props import ensure_object_ae_range, sync_scene_layer_visibility
from ..ui.layout import compute_layout, hit_test_zone
from ..ui.renderer import draw_timeline_callback
from ..ui.theme import AETheme

_ADDON_KEYMAPS: list[tuple[bpy.types.KeyMap, bpy.types.KeyMapItem]] = []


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
            return {"PASS_THROUGH"}

        settings = scene.ae_timeline
        layout = compute_layout(
            region.width,
            region.height,
            settings.panel_height,
            settings.split_ratio,
        )
        mx = float(event.mouse_region_x)
        my = float(event.mouse_region_y)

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

        if state.drag_bar_layer is not None:
            if event.type == "MOUSEMOVE":
                obj = scene.objects.get(state.drag_bar_layer)
                if obj is not None:
                    delta_frames = int(round((mx - state.drag_start_x) / max(0.001, settings.pixels_per_frame)))
                    ae = obj.ae_timeline
                    if state.drag_bar_mode == "MOVE":
                        ae.frame_in = state.drag_initial_frame_in + delta_frames
                        ae.frame_out = state.drag_initial_frame_out + delta_frames
                    elif state.drag_bar_mode == "TRIM_IN":
                        ae.frame_in = min(state.drag_initial_frame_out, state.drag_initial_frame_in + delta_frames)
                    elif state.drag_bar_mode == "TRIM_OUT":
                        ae.frame_out = max(state.drag_initial_frame_in, state.drag_initial_frame_out + delta_frames)
                    sync_scene_layer_visibility(scene)
                _tag_redraw_view3d(context)
                return {"RUNNING_MODAL"}
            if event.type == "LEFTMOUSE" and event.value == "RELEASE":
                state.drag_bar_layer = None
                state.drag_bar_mode = None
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

        if state.is_dragging_splitter:
            if event.type == "MOUSEMOVE":
                ratio = mx / max(1.0, float(region.width))
                settings.split_ratio = clamp(ratio, 0.22, 0.65)
                _tag_redraw_view3d(context)
                return {"RUNNING_MODAL"}
            if event.type == "LEFTMOUSE" and event.value == "RELEASE":
                state.is_dragging_splitter = False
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
            if state.hovered_zone != "OUTSIDE":
                state.hovered_zone = "OUTSIDE"
                state.hovered_layer_name = None
                _tag_redraw_view3d(context)
            return {"PASS_THROUGH"}

        if event.type == "MOUSEMOVE":
            prev_zone = state.hovered_zone
            prev_layer = state.hovered_layer_name
            state.hovered_zone = zone
            state.hovered_layer_name = (
                self._layer_at_y(context, layout.layer_body.top, my, settings.scroll_y)
                if zone in {"LAYER_BODY", "TRACK_BODY"}
                else None
            )
            if state.hovered_zone != prev_zone or state.hovered_layer_name != prev_layer:
                _tag_redraw_view3d(context)
            return {"RUNNING_MODAL"}

        # AE Navigation: Alt + Scroll -> Zoom In/Out; Shift + Scroll -> Horizontal Scroll; Plain Scroll -> Vertical Scroll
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

            if event.shift:
                settings.scroll_x -= direction * 48.0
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

            if zone == "SPLITTER":
                state.is_dragging_splitter = True
                return {"RUNNING_MODAL"}

            if zone == "GRAPH_TOGGLE":
                settings.show_graph_editor = not settings.show_graph_editor
                _tag_redraw_view3d(context)
                return {"RUNNING_MODAL"}

            if zone in {"RULER", "WORK_AREA"}:
                state.is_scrubbing = True
                frame = max(0, int(round(x_to_frame(mx, layout.ruler.x, settings.scroll_x, settings.pixels_per_frame))))
                scene.frame_set(frame)
                sync_scene_layer_visibility(scene)
                _tag_redraw_view3d(context)
                return {"RUNNING_MODAL"}

            if zone == "LAYER_BODY":
                self._handle_layer_click(context, layout, mx, my, settings.scroll_y, event)
                sync_scene_layer_visibility(scene)
                _tag_redraw_view3d(context)
                return {"RUNNING_MODAL"}

            if zone == "TRACK_BODY":
                self._handle_track_click(context, layout, mx, my, settings, event)
                _tag_redraw_view3d(context)
                return {"RUNNING_MODAL"}

            return {"RUNNING_MODAL"}

        return {"PASS_THROUGH"}

    def _layer_at_y(self, context: bpy.types.Context, body_top_y: float, my: float, scroll_y: float) -> str | None:
        state = get_runtime_state()
        layers = collect_scene_layers(context, state.expanded_layers)
        cursor_y = body_top_y + scroll_y
        for layer in layers:
            row_y = cursor_y - AETheme.ROW_HEIGHT
            cursor_y = row_y
            if row_y <= my <= row_y + AETheme.ROW_HEIGHT:
                return layer.name
            if layer.expanded:
                cursor_y -= len(layer.properties) * AETheme.SUB_ROW_HEIGHT
        return None

    def _deselect_all(self, context: bpy.types.Context) -> None:
        state = get_runtime_state()
        state.selected_layers.clear()
        bpy.ops.object.select_all(action="DESELECT")
        context.view_layer.objects.active = None

    def _select_layer_object(self, context: bpy.types.Context, obj: bpy.types.Object, additive: bool = False) -> None:
        state = get_runtime_state()
        if not additive:
            state.selected_layers.clear()
            bpy.ops.object.select_all(action="DESELECT")

        state.selected_layers.add(obj.name)
        if not obj.hide_viewport:
            obj.select_set(True)
            context.view_layer.objects.active = obj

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
        layer_name = self._layer_at_y(context, layout.layer_body.top, my, scroll_y)
        if layer_name is None:
            self._deselect_all(context)
            return

        obj = context.scene.objects.get(layer_name)
        if obj is None:
            return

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
            return

        # Layer Name cell (matches AE: clicking the Layer Name selects the layer)
        lb = layout.layer_body
        name_cell_x = lb.x + 63.0
        name_cell_right = (lb.right - 98.0) if lb.w > 280.0 else (lb.right - 6.0)
        if name_cell_x <= mx <= name_cell_right:
            self._select_layer_object(context, obj, additive=event.shift)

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
        layer_name = self._layer_at_y(context, layout.track_body.top, my, settings.scroll_y)
        if layer_name is None:
            self._deselect_all(context)
            return

        obj = context.scene.objects.get(layer_name)
        if obj is None:
            return

        frame_in, frame_out = ensure_object_ae_range(obj, context.scene)
        bar_x1 = frame_to_x(frame_in, layout.track_body.x, settings.scroll_x, settings.pixels_per_frame)
        bar_x2 = frame_to_x(frame_out, layout.track_body.x, settings.scroll_x, settings.pixels_per_frame)
        bar_x2 = max(bar_x1 + 6.0, bar_x2)

        if bar_x1 - 4.0 <= mx <= bar_x2 + 4.0:
            self._select_layer_object(context, obj, additive=event.shift)
            state.drag_bar_layer = layer_name
            state.drag_start_x = mx
            state.drag_initial_frame_in = frame_in
            state.drag_initial_frame_out = frame_out

            if abs(mx - bar_x1) <= 6.0:
                state.drag_bar_mode = "TRIM_IN"
            elif abs(mx - bar_x2) <= 6.0:
                state.drag_bar_mode = "TRIM_OUT"
            else:
                state.drag_bar_mode = "MOVE"
        else:
            # Clicking empty track area outside duration bar deselects
            self._deselect_all(context)

    def _cleanup(self, context: bpy.types.Context) -> None:
        state = get_runtime_state()
        state.is_running = False
        state.reset_interactions()
        remove_draw_handler()
        _tag_redraw_view3d(context)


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


def unregister() -> None:
    _unregister_keymap()
    state = get_runtime_state()
    state.is_running = False
    state.reset_interactions()
    remove_draw_handler()
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
