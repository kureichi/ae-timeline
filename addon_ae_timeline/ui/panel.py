"""Blender N-Panel sidebar UI for toggling and configuring AE Timeline."""

from __future__ import annotations

import bpy


class AE_TIMELINE_PT_sidebar(bpy.types.Panel):
    """Sidebar panel in 3D Viewport to toggle and configure AE Timeline."""

    bl_label = "AE Timeline"
    bl_idname = "AE_TIMELINE_PT_sidebar"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "AE Timeline"

    def draw(self, context: bpy.types.Context) -> None:
        layout = self.layout
        settings = context.scene.ae_timeline

        row = layout.row(align=True)
        row.scale_y = 1.4
        icon = "PAUSE" if settings.is_active else "PLAY"
        label = "Hide AE Timeline" if settings.is_active else "Show AE Timeline"
        row.operator("ae_timeline.toggle_timeline", text=label, icon=icon, depress=settings.is_active)

        col = layout.column(align=True)
        col.enabled = settings.is_active
        col.separator()
        col.prop(settings, "panel_height")
        col.prop(settings, "split_ratio")
        col.prop(settings, "pixels_per_frame")
        col.prop(settings, "show_graph_editor")


def register() -> None:
    bpy.utils.register_class(AE_TIMELINE_PT_sidebar)


def unregister() -> None:
    bpy.utils.unregister_class(AE_TIMELINE_PT_sidebar)
