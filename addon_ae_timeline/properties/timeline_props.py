"""Blender custom properties for AE Timeline (Scene & Object levels)."""

from __future__ import annotations

import bpy
from bpy.props import BoolProperty, FloatProperty, IntProperty


class AETimelineObjectSettings(bpy.types.PropertyGroup):
    """Per-object After Effects layer timing and visibility settings."""

    initialized: BoolProperty(
        name="Initialized",
        default=False,
    )
    enabled: BoolProperty(
        name="Layer Enabled",
        description="AE-style layer visibility switch (eye icon)",
        default=True,
    )
    link_scale: BoolProperty(
        name="Link Scale",
        description="Keep the three Scale values together: changing one changes the others (After Effects chain)",
        default=True,
    )
    separate_position: BoolProperty(
        name="Separate Dimensions",
        description="Show Position as independent X / Y / Z Position properties (After Effects)",
        default=False,
    )
    stack_order: IntProperty(
        name="Stack Order",
        description="Position of the layer in the timeline stack (0 = never reordered, listed on top)",
        default=0,
        min=0,
    )
    frame_in: IntProperty(
        name="In Frame",
        description="Start frame where this layer becomes visible",
        default=1,
    )
    frame_out: IntProperty(
        name="Out Frame",
        description="End frame where this layer remains visible",
        default=250,
    )


class AETimelineSceneSettings(bpy.types.PropertyGroup):
    """Scene-level settings for the After Effects Timeline overlay."""

    is_active: BoolProperty(
        name="AE Timeline Active",
        description="Toggle the After Effects-style timeline canvas in the 3D Viewport",
        default=False,
    )
    panel_height: FloatProperty(
        name="Timeline Height",
        description="Height of the docked AE Timeline panel in pixels",
        default=300.0,
        min=150.0,
        max=800.0,
    )
    split_ratio: FloatProperty(
        name="Layer Panel Ratio",
        description="Width ratio of the left layer stack panel",
        default=0.38,
        min=0.22,
        max=0.65,
    )
    col_switch_w: FloatProperty(
        name="Switches Column Width",
        description="Width of the eye / arrow column of the layer panel",
        default=35.0,
        min=35.0,
        max=160.0,
    )
    col_num_w: FloatProperty(
        name="Label Column Width",
        description="Width of the label colour and # column of the layer panel",
        default=28.0,
        min=28.0,
        max=160.0,
    )
    pixels_per_frame: FloatProperty(
        name="Zoom (px/frame)",
        description="Horizontal zoom level in pixels per frame",
        default=8.0,
        min=1.0,
        max=80.0,
    )
    scroll_x: FloatProperty(
        name="Horizontal Scroll",
        description="Horizontal scroll offset in pixels",
        default=-40.0,
    )
    scroll_y: FloatProperty(
        name="Vertical Scroll",
        description="Vertical scroll offset in pixels",
        default=0.0,
        min=0.0,
    )
    show_graph_editor: BoolProperty(
        name="Graph Editor Mode",
        description="Toggle curve/graph editor view inside the timeline",
        default=False,
    )


def ensure_object_ae_range(obj: bpy.types.Object, scene: bpy.types.Scene) -> tuple[int, int]:
    """Ensure an object has initialized AE in/out frames and return (frame_in, frame_out)."""
    ae = obj.ae_timeline
    if not ae.initialized:
        ae.frame_in = int(scene.frame_start)
        ae.frame_out = int(scene.frame_end)
        ae.enabled = not obj.hide_viewport
        ae.initialized = True
    return int(ae.frame_in), int(ae.frame_out)


def sync_scene_layer_visibility(scene: bpy.types.Scene | None) -> None:
    """Show/hide objects in viewport depending on whether playhead hits their in/out range."""
    if scene is None or not hasattr(scene, "ae_timeline"):
        return
    if not scene.ae_timeline.is_active:
        return

    current = int(scene.frame_current)
    for obj in scene.objects:
        if not hasattr(obj, "ae_timeline"):
            continue
        frame_in, frame_out = ensure_object_ae_range(obj, scene)
        in_range = frame_in <= current <= frame_out
        should_show = obj.ae_timeline.enabled and in_range
        target_hide = not should_show
        if obj.hide_viewport != target_hide:
            obj.hide_viewport = target_hide


@bpy.app.handlers.persistent
def _on_frame_change_post(scene: bpy.types.Scene, depsgraph=None) -> None:
    sync_scene_layer_visibility(scene)


def register() -> None:
    bpy.utils.register_class(AETimelineObjectSettings)
    bpy.utils.register_class(AETimelineSceneSettings)
    bpy.types.Object.ae_timeline = bpy.props.PointerProperty(type=AETimelineObjectSettings)
    bpy.types.Scene.ae_timeline = bpy.props.PointerProperty(type=AETimelineSceneSettings)
    if _on_frame_change_post not in bpy.app.handlers.frame_change_post:
        bpy.app.handlers.frame_change_post.append(_on_frame_change_post)


def unregister() -> None:
    if _on_frame_change_post in bpy.app.handlers.frame_change_post:
        bpy.app.handlers.frame_change_post.remove(_on_frame_change_post)
    if hasattr(bpy.types.Scene, "ae_timeline"):
        del bpy.types.Scene.ae_timeline
    if hasattr(bpy.types.Object, "ae_timeline"):
        del bpy.types.Object.ae_timeline
    bpy.utils.unregister_class(AETimelineSceneSettings)
    bpy.utils.unregister_class(AETimelineObjectSettings)
