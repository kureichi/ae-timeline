"""Blender 5.x F-Curve / Keyframe mapping for AE-style transform properties."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import bpy

PROP_TO_DATA_PATH: dict[str, str] = {
    "Position": "location",
    "Scale": "scale",
    "Rotation": "rotation_euler",
    "Opacity": "color",
}


@dataclass(frozen=True)
class KeyframeMarker:
    """Represents a grouped AE-style keyframe on a property track at a specific frame."""

    layer_name: str
    prop_name: str
    frame: int
    interpolation: str  # "LINEAR", "BEZIER", "CONSTANT"


def _iter_action_fcurves(anim_data) -> list:
    """Extract F-Curves from a Blender 5.x Action (supporting layered channelbags)."""
    action = getattr(anim_data, "action", None)
    if action is None:
        return []

    # Blender 5.x layered actions
    if hasattr(action, "layers") and len(action.layers) > 0:
        slot = getattr(anim_data, "action_slot", None)
        curves = []
        for layer in action.layers:
            for strip in getattr(layer, "strips", ()):
                if slot is not None and hasattr(strip, "channelbag"):
                    bag = strip.channelbag(slot)
                    if bag is not None:
                        curves.extend(bag.fcurves)
                elif hasattr(strip, "channelbags"):
                    for bag in strip.channelbags:
                        curves.extend(bag.fcurves)
        if curves:
            return curves

    # Direct fcurves attribute fallback
    fcurves = getattr(action, "fcurves", None)
    return list(fcurves) if fcurves is not None else []


def get_property_keyframes(obj: "bpy.types.Object", prop_name: str) -> list[KeyframeMarker]:
    """Return sorted unique-frame KeyframeMarkers for an AE transform property."""
    data_path = PROP_TO_DATA_PATH.get(prop_name)
    if not data_path or obj.animation_data is None:
        return []

    by_frame: dict[int, str] = {}
    for fcurve in _iter_action_fcurves(obj.animation_data):
        if fcurve.data_path != data_path:
            continue
        if prop_name == "Opacity" and fcurve.array_index != 3:
            continue
        for kp in fcurve.keyframe_points:
            frame = int(round(kp.co.x))
            interp = kp.interpolation if kp.interpolation in {"LINEAR", "BEZIER", "CONSTANT"} else "BEZIER"
            # Prefer BEZIER/CONSTANT if any channel has it
            if frame not in by_frame or interp != "LINEAR":
                by_frame[frame] = interp

    return [
        KeyframeMarker(layer_name=obj.name, prop_name=prop_name, frame=f, interpolation=by_frame[f])
        for f in sorted(by_frame.keys())
    ]


def get_all_layer_keyframes(obj: "bpy.types.Object") -> dict[str, list[KeyframeMarker]]:
    """Return {prop_name: [KeyframeMarker, ...]} for all transform properties of obj."""
    result: dict[str, list[KeyframeMarker]] = {}
    for prop_name in PROP_TO_DATA_PATH:
        kfs = get_property_keyframes(obj, prop_name)
        if kfs:
            result[prop_name] = kfs
    return result


def insert_property_keyframe(obj: "bpy.types.Object", prop_name: str, frame: int) -> bool:
    """Insert a keyframe for the given AE property at frame."""
    data_path = PROP_TO_DATA_PATH.get(prop_name)
    if not data_path:
        return False
    if prop_name == "Opacity":
        obj.keyframe_insert(data_path=data_path, index=3, frame=frame)
    else:
        obj.keyframe_insert(data_path=data_path, frame=frame)
    return True


def delete_property_keyframe(obj: "bpy.types.Object", prop_name: str, frame: int) -> bool:
    """Delete keyframe(s) for the given AE property at frame."""
    data_path = PROP_TO_DATA_PATH.get(prop_name)
    if not data_path:
        return False
    try:
        if prop_name == "Opacity":
            obj.keyframe_delete(data_path=data_path, index=3, frame=frame)
        else:
            obj.keyframe_delete(data_path=data_path, frame=frame)
        return True
    except RuntimeError:
        return False


def clear_property_keyframes(obj: "bpy.types.Object", prop_name: str) -> None:
    """Remove all keyframes for the given AE property (stopwatch OFF)."""
    for kp in get_property_keyframes(obj, prop_name):
        delete_property_keyframe(obj, prop_name, kp.frame)


def move_property_keyframe(obj: "bpy.types.Object", prop_name: str, old_frame: int, new_frame: int) -> bool:
    """Move all F-Curve keyframe points of prop_name from old_frame to new_frame."""
    if old_frame == new_frame or obj.animation_data is None:
        return False
    data_path = PROP_TO_DATA_PATH.get(prop_name)
    if not data_path:
        return False

    moved = False
    for fcurve in _iter_action_fcurves(obj.animation_data):
        if fcurve.data_path != data_path:
            continue
        if prop_name == "Opacity" and fcurve.array_index != 3:
            continue
        for kp in fcurve.keyframe_points:
            if int(round(kp.co.x)) == old_frame:
                dx = float(new_frame - old_frame)
                kp.co.x += dx
                kp.handle_left.x += dx
                kp.handle_right.x += dx
                moved = True
        if moved:
            fcurve.update()
    return moved
