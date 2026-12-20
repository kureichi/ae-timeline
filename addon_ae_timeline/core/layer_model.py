"""Layer model mapping Blender scene objects into AE-style timeline layers."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import bpy

# AE-inspired layer label colors (RGBA)
AE_LABEL_COLORS: tuple[tuple[float, float, float, float], ...] = (
    (0.49, 0.42, 0.67, 1.0),  # Lavender (Mesh)
    (0.32, 0.57, 0.65, 1.0),  # Cyan/Teal (Camera)
    (0.75, 0.56, 0.28, 1.0),  # Amber/Sand (Light)
    (0.55, 0.35, 0.45, 1.0),  # Rose (Empty / Null)
    (0.38, 0.58, 0.42, 1.0),  # Sage Green (Armature / Curve)
    (0.45, 0.45, 0.50, 1.0),  # Neutral Slate (Other)
)

TRANSFORM_PROPERTIES: tuple[str, ...] = (
    "Anchor Point",
    "Position",
    "Scale",
    "Rotation",
    "Opacity",
)


@dataclass
class LayerItem:
    """Represents one 3D object row in the AE-style layer stack."""

    index: int
    name: str
    obj_type: str
    visible: bool
    selected: bool
    active: bool
    label_color: tuple[float, float, float, float]
    frame_in: int
    frame_out: int
    expanded: bool = False
    properties: tuple[str, ...] = field(default_factory=lambda: TRANSFORM_PROPERTIES)


def _label_color_for_type(obj_type: str) -> tuple[float, float, float, float]:
    mapping = {
        "MESH": AE_LABEL_COLORS[0],
        "CAMERA": AE_LABEL_COLORS[1],
        "LIGHT": AE_LABEL_COLORS[2],
        "EMPTY": AE_LABEL_COLORS[3],
        "ARMATURE": AE_LABEL_COLORS[4],
        "CURVE": AE_LABEL_COLORS[4],
    }
    return mapping.get(obj_type, AE_LABEL_COLORS[5])


def collect_scene_layers(
    context: "bpy.types.Context",
    expanded_layers: set[str] | None = None,
) -> list[LayerItem]:
    """Collect objects from the active Blender scene as AE-style LayerItems."""
    scene = context.scene
    if scene is None:
        return []

    expanded_set = expanded_layers or set()
    active_obj = getattr(context, "active_object", None)
    frame_in = int(scene.frame_start)
    frame_out = int(scene.frame_end)

    layers: list[LayerItem] = []
    for idx, obj in enumerate(scene.objects, start=1):
        layers.append(
            LayerItem(
                index=idx,
                name=obj.name,
                obj_type=obj.type,
                visible=not obj.hide_viewport,
                selected=obj.select_get(),
                active=(obj == active_obj),
                label_color=_label_color_for_type(obj.type),
                frame_in=frame_in,
                frame_out=frame_out,
                expanded=(obj.name in expanded_set),
            )
        )
    return layers
