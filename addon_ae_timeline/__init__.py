"""Blender After Effects Timeline Add-on for Blender 5.x LTS."""

from __future__ import annotations

bl_info = {
    "name": "AE Timeline",
    "author": "AE Timeline Contributors",
    "version": (0, 1, 0),
    "blender": (5, 0, 0),
    "location": "View3D > Sidebar > AE Timeline",
    "description": "Adobe After Effects-style timeline and animation workflow inside Blender 5.x",
    "category": "Animation",
}

def register() -> None:
    from . import operators
    from .properties import timeline_props
    from .ui import panel

    timeline_props.register()
    operators.register()
    panel.register()


def unregister() -> None:
    from . import operators
    from .properties import timeline_props
    from .ui import panel

    panel.unregister()
    operators.unregister()
    timeline_props.unregister()
