"""Blender custom properties for AE Timeline."""

from __future__ import annotations

import bpy
from bpy.props import BoolProperty, FloatProperty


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
        default=280.0,
        min=140.0,
        max=800.0,
    )
    split_ratio: FloatProperty(
        name="Layer Panel Ratio",
        description="Width ratio of the left layer stack panel",
        default=0.34,
        min=0.18,
        max=0.65,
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


def register() -> None:
    bpy.utils.register_class(AETimelineSceneSettings)
    bpy.types.Scene.ae_timeline = bpy.props.PointerProperty(type=AETimelineSceneSettings)


def unregister() -> None:
    if hasattr(bpy.types.Scene, "ae_timeline"):
        del bpy.types.Scene.ae_timeline
    bpy.utils.unregister_class(AETimelineSceneSettings)
