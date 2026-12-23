"""Layer model mapping Blender scene objects into AE-style timeline layers."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from .keyframe_model import PROP_SPECS, KeyframeMarker, expand_property_names, get_property_values

if TYPE_CHECKING:
    import bpy

# AE-inspired layer label colors (RGBA)
AE_LABEL_COLORS: tuple[tuple[float, float, float, float], ...] = (
    (0.451, 0.494, 0.788, 1.0),  # Periwinkle Blue (Mesh / Shape)
    (0.320, 0.570, 0.650, 1.0),  # Cyan/Teal (Camera)
    (0.750, 0.560, 0.280, 1.0),  # Amber/Sand (Light)
    (0.722, 0.565, 0.588, 1.0),  # Dusty Rose (Empty / Null)
    (0.380, 0.580, 0.420, 1.0),  # Sage Green (Armature / Curve)
    (0.510, 0.365, 0.294, 1.0),  # Warm Brown (Other)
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
    parent_name: str
    parent_index: int  # stack number of the parent layer, 0 without one
    visible: bool
    selected: bool
    active: bool
    label_color: tuple[float, float, float, float]
    frame_in: int
    frame_out: int
    position: tuple[float, float, float]
    scale: tuple[float, float, float]
    rotation_deg: tuple[float, float, float]
    expanded: bool = False
    properties: tuple[str, ...] = field(default_factory=lambda: TRANSFORM_PROPERTIES)
    keyframes: dict[str, list[KeyframeMarker]] = field(default_factory=dict)
    values: dict[str, tuple[float, ...]] = field(default_factory=dict)  # displayed (scaled) values
    separate_position: bool = False
    link_scale: bool = True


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
    selected_layers: set[str] | None = None,
    visible_props: dict[str, tuple[str, ...]] | None = None,
) -> list[LayerItem]:
    """Collect objects from the active Blender scene as AE-style LayerItems."""
    import math

    from ..properties.timeline_props import ensure_object_ae_range
    from .keyframe_model import get_all_layer_keyframes

    scene = context.scene
    if scene is None:
        return []

    expanded_set = expanded_layers or set()
    selected_set = selected_layers or set()
    props_map = visible_props or {}
    active_obj = getattr(context, "active_object", None)

    layers: list[LayerItem] = []
    ordered = sort_by_stack_order(scene.objects)
    numbers = {obj.name: number for number, obj in enumerate(ordered, start=1)}
    for idx, obj in enumerate(ordered, start=1):
        frame_in, frame_out = ensure_object_ae_range(obj, scene)
        ae = obj.ae_timeline
        rot = obj.rotation_euler
        is_selected = (obj.name in selected_set) or obj.select_get()
        separate = bool(ae.separate_position)
        shown_props = expand_property_names(props_map.get(obj.name, TRANSFORM_PROPERTIES), separate)
        values = {}
        for prop_name in shown_props:
            if prop_name in PROP_SPECS:
                values[prop_name] = get_property_values(obj, prop_name)
        layers.append(
            LayerItem(
                index=idx,
                name=obj.name,
                obj_type=obj.type,
                parent_name=obj.parent.name if obj.parent else "None",
                parent_index=numbers.get(obj.parent.name, 0) if obj.parent else 0,
                visible=bool(ae.enabled),
                selected=is_selected,
                active=(obj == active_obj) and is_selected,
                label_color=_label_color_for_type(obj.type),
                frame_in=frame_in,
                frame_out=frame_out,
                position=(float(obj.location.x), float(obj.location.y), float(obj.location.z)),
                scale=(float(obj.scale.x) * 100.0, float(obj.scale.y) * 100.0, float(obj.scale.z) * 100.0),
                rotation_deg=(math.degrees(rot.x), math.degrees(rot.y), math.degrees(rot.z)),
                expanded=(obj.name in expanded_set),
                properties=shown_props,
                keyframes=get_all_layer_keyframes(obj),
                values=values,
                separate_position=separate,
                link_scale=bool(ae.link_scale),
            )
        )
    return layers


def sort_by_stack_order(objects) -> list:
    """Objects in timeline order, top layer first.

    The sort is stable: objects that were never reordered (order 0, e.g. newly added ones) keep the
    scene's order and sit on top, like new layers in After Effects.
    """
    return sorted(objects, key=lambda obj: obj.ae_timeline.stack_order)


def reorder_names(names: list[str], moving: set[str], insert_at: int) -> list[str]:
    """Move the ``moving`` layers into the gap before ``names[insert_at]``.

    ``insert_at`` is counted in the current list (``len(names)`` = below the last layer). The moved
    layers end up next to each other and keep their relative order, even if they were apart.
    """
    block = [name for name in names if name in moving]
    rest = [name for name in names if name not in moving]
    at = sum(1 for name in names[:insert_at] if name not in moving)
    return rest[:at] + block + rest[at:]


def apply_stack_order(scene, names: list[str]) -> None:
    """Store the stack order (top layer first) on the objects so it is saved with the .blend."""
    for position, name in enumerate(names, start=1):
        obj = scene.objects.get(name)
        if obj is not None:
            obj.ae_timeline.stack_order = position


def layer_range_names(names: list[str], anchor: str, target: str) -> list[str]:
    """Return every layer from ``anchor`` to ``target`` (inclusive) in the given timeline order.

    The result follows the order of ``names`` regardless of which end was clicked first. Returns an
    empty list when either layer is not in ``names``.
    """
    if anchor not in names or target not in names:
        return []
    start = names.index(anchor)
    end = names.index(target)
    if start > end:
        start, end = end, start
    return names[start : end + 1]


def move_layer_bars(scene, targets: dict[str, tuple[int, int]], delta: int, step: int) -> set[str]:
    """Move several layers' duration bars together.

    ``targets`` maps layer name -> its (frame_in, frame_out) when the drag started and ``delta`` is
    the total shift since then. ``step`` is the part of it not yet applied to the keyframes; the
    keyframes of every moved layer follow by that much. Returns the layers whose keys moved.
    """
    from .keyframe_model import shift_object_keyframes

    moved: set[str] = set()
    for name, (initial_in, initial_out) in targets.items():
        obj = scene.objects.get(name)
        if obj is None:
            continue
        obj.ae_timeline.frame_in = initial_in + delta
        obj.ae_timeline.frame_out = initial_out + delta
        if step != 0:
            shift_object_keyframes(obj, step)
            moved.add(name)
    return moved
