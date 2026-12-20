"""Blender 3D Viewport Header toggle button for AE Timeline."""

from __future__ import annotations

import bpy


def draw_view3d_header_button(self, context: bpy.types.Context) -> None:
    """Append an always-visible AE Timeline toggle button next to 3D Viewport menus."""
    scene = getattr(context, "scene", None)
    if scene is None or not hasattr(scene, "ae_timeline"):
        return
    settings = scene.ae_timeline
    layout = self.layout
    row = layout.row(align=True)
    row.operator(
        "ae_timeline.toggle_timeline",
        text="AE Timeline",
        icon="TIME",
        depress=settings.is_active,
    )


def register() -> None:
    bpy.types.VIEW3D_MT_editor_menus.append(draw_view3d_header_button)


def unregister() -> None:
    bpy.types.VIEW3D_MT_editor_menus.remove(draw_view3d_header_button)
