"""Blender 5.x F-Curve / Keyframe mapping for AE-style transform properties."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import bpy

_VALID_INTERP = {"LINEAR", "BEZIER", "CONSTANT"}


@dataclass(frozen=True)
class PropSpec:
    """Maps one AE property row onto Blender data channels and its display format."""

    data_path: str
    indices: tuple[int, ...]
    scale: float = 1.0       # displayed value = raw value * scale
    decimals: int = 1
    suffix: str = ""
    step: float = 1.0        # displayed units changed per dragged pixel
    min_raw: float | None = None
    max_raw: float | None = None


_DEG = math.degrees(1.0)

PROP_SPECS: dict[str, PropSpec] = {
    "Position": PropSpec("location", (0, 1, 2), 1.0, 2, "", 0.05),
    "X Position": PropSpec("location", (0,), 1.0, 2, "", 0.05),
    "Y Position": PropSpec("location", (1,), 1.0, 2, "", 0.05),
    "Z Position": PropSpec("location", (2,), 1.0, 2, "", 0.05),
    "Scale": PropSpec("scale", (0, 1, 2), 100.0, 1, "%", 1.0),
    "Rotation": PropSpec("rotation_euler", (0, 1, 2), _DEG, 1, "\u00b0", 1.0),
    "X Rotation": PropSpec("rotation_euler", (0,), _DEG, 1, "\u00b0", 1.0),
    "Y Rotation": PropSpec("rotation_euler", (1,), _DEG, 1, "\u00b0", 1.0),
    "Z Rotation": PropSpec("rotation_euler", (2,), _DEG, 1, "\u00b0", 1.0),
    "Opacity": PropSpec("color", (3,), 100.0, 1, "%", 1.0, 0.0, 1.0),
}

PROP_TO_DATA_PATH: dict[str, str] = {name: spec.data_path for name, spec in PROP_SPECS.items()}

SEPARATED_POSITION: tuple[str, ...] = ("X Position", "Y Position", "Z Position")
SPLIT_ROTATION: tuple[str, ...] = ("X Rotation", "Y Rotation", "Z Rotation")


@dataclass(frozen=True)
class KeyframeMarker:
    """Represents a grouped AE-style keyframe on a property track at a specific frame."""

    layer_name: str
    prop_name: str
    frame: int
    interpolation: str  # "LINEAR", "BEZIER", "CONSTANT"


def expand_property_names(names: tuple[str, ...], separate_position: bool) -> tuple[str, ...]:
    """Expand grouped names into the rows that are shown.

    Rotation always becomes X/Y/Z Rotation rows (like a 3D layer in After Effects); Position
    becomes X/Y/Z Position rows only when dimensions are separated.
    """
    out: list[str] = []
    for name in names:
        if name == "Position" and separate_position:
            out.extend(SEPARATED_POSITION)
        elif name == "Rotation":
            out.extend(SPLIT_ROTATION)
        else:
            out.append(name)
    return tuple(out)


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


def object_fcurves(obj: "bpy.types.Object") -> list:
    """All F-Curves of an object (empty when it has no animation)."""
    if getattr(obj, "animation_data", None) is None:
        return []
    return _iter_action_fcurves(obj.animation_data)


def find_fcurve(obj: "bpy.types.Object", data_path: str, index: int):
    """Return the F-Curve for (data_path, index) or None."""
    for fcurve in object_fcurves(obj):
        if fcurve.data_path == data_path and fcurve.array_index == index:
            return fcurve
    return None


def property_fcurves(obj: "bpy.types.Object", prop_name: str) -> list:
    """F-Curves that belong to one AE property row (one per channel)."""
    spec = PROP_SPECS.get(prop_name)
    if spec is None:
        return []
    return [
        fc for fc in object_fcurves(obj)
        if fc.data_path == spec.data_path and fc.array_index in spec.indices
    ]


def _channel_keys(obj: "bpy.types.Object") -> dict[tuple[str, int], dict[int, str]]:
    """One pass over all F-Curves: {(data_path, array_index): {frame: interpolation}}."""
    result: dict[tuple[str, int], dict[int, str]] = {}
    for fcurve in object_fcurves(obj):
        by_frame = result.setdefault((fcurve.data_path, fcurve.array_index), {})
        for kp in fcurve.keyframe_points:
            frame = int(round(kp.co.x))
            interp = kp.interpolation if kp.interpolation in _VALID_INTERP else "BEZIER"
            # Prefer BEZIER/CONSTANT if any channel has it
            if frame not in by_frame or interp != "LINEAR":
                by_frame[frame] = interp
    return result


def _markers_for(obj, prop_name: str, channels: dict[tuple[str, int], dict[int, str]]) -> list[KeyframeMarker]:
    spec = PROP_SPECS[prop_name]
    by_frame: dict[int, str] = {}
    for idx in spec.indices:
        for frame, interp in channels.get((spec.data_path, idx), {}).items():
            if frame not in by_frame or interp != "LINEAR":
                by_frame[frame] = interp
    return [
        KeyframeMarker(layer_name=obj.name, prop_name=prop_name, frame=f, interpolation=by_frame[f])
        for f in sorted(by_frame)
    ]


def get_property_keyframes(obj: "bpy.types.Object", prop_name: str) -> list[KeyframeMarker]:
    """Return sorted unique-frame KeyframeMarkers for an AE transform property."""
    if prop_name not in PROP_SPECS or getattr(obj, "animation_data", None) is None:
        return []
    return _markers_for(obj, prop_name, _channel_keys(obj))


def get_all_layer_keyframes(obj: "bpy.types.Object") -> dict[str, list[KeyframeMarker]]:
    """Return {prop_name: [KeyframeMarker, ...]} for all transform properties of obj."""
    if getattr(obj, "animation_data", None) is None:
        return {}
    channels = _channel_keys(obj)
    result: dict[str, list[KeyframeMarker]] = {}
    for prop_name in PROP_SPECS:
        kfs = _markers_for(obj, prop_name, channels)
        if kfs:
            result[prop_name] = kfs
    return result


# ---------------------------------------------------------------- values


def get_property_values(obj: "bpy.types.Object", prop_name: str) -> tuple[float, ...] | None:
    """Displayed (scaled) values of a property, or None when it has no editable value."""
    spec = PROP_SPECS.get(prop_name)
    if spec is None:
        return None
    vec = getattr(obj, spec.data_path)
    return tuple(float(vec[i]) * spec.scale for i in spec.indices)


def linked_scale_values(base: tuple[float, ...], comp: int, new_value: float) -> tuple[float, ...]:
    """Scale chain on: resize every component by the same factor as the edited one.

    ``base`` are the displayed values before the edit. When the edited component was 0 the ratio
    is undefined, so all components simply take the new value.
    """
    old = base[comp]
    if abs(old) < 1e-9:
        return tuple(new_value for _ in base)
    factor = new_value / old
    out = [v * factor for v in base]
    out[comp] = new_value
    return tuple(out)


def set_property_value(obj: "bpy.types.Object", prop_name: str, comp: int, display_value: float) -> bool:
    """Set one displayed component of a property (clamped to the property's range)."""
    spec = PROP_SPECS.get(prop_name)
    if spec is None or not (0 <= comp < len(spec.indices)):
        return False
    raw = display_value / spec.scale
    if spec.min_raw is not None:
        raw = max(spec.min_raw, raw)
    if spec.max_raw is not None:
        raw = min(spec.max_raw, raw)
    getattr(obj, spec.data_path)[spec.indices[comp]] = raw
    return True


def format_value_components(prop_name: str, values: tuple[float, ...]) -> list[str]:
    """Text of each component; the unit suffix goes on the last one (AE style)."""
    spec = PROP_SPECS.get(prop_name)
    if spec is None:
        return [f"{v:.1f}" for v in values]
    texts = [f"{v:.{spec.decimals}f}" for v in values]
    if texts:
        texts[-1] += spec.suffix
    return texts


# ---------------------------------------------------------------- keyframe ops


def insert_property_keyframe(obj: "bpy.types.Object", prop_name: str, frame: int) -> bool:
    """Insert a keyframe for every channel of the AE property at frame."""
    spec = PROP_SPECS.get(prop_name)
    if spec is None:
        return False
    for idx in spec.indices:
        obj.keyframe_insert(data_path=spec.data_path, index=idx, frame=frame)
    return True


def delete_property_keyframe(obj: "bpy.types.Object", prop_name: str, frame: int) -> bool:
    """Delete keyframe(s) for the given AE property at frame."""
    spec = PROP_SPECS.get(prop_name)
    if spec is None:
        return False
    deleted = False
    for idx in spec.indices:
        try:
            obj.keyframe_delete(data_path=spec.data_path, index=idx, frame=frame)
            deleted = True
        except RuntimeError:
            continue
    return deleted


def clear_property_keyframes(obj: "bpy.types.Object", prop_name: str) -> None:
    """Remove all keyframes for the given AE property (stopwatch OFF)."""
    for kp in get_property_keyframes(obj, prop_name):
        delete_property_keyframe(obj, prop_name, kp.frame)


def move_property_keyframe(obj: "bpy.types.Object", prop_name: str, old_frame: int, new_frame: int) -> bool:
    """Move all F-Curve keyframe points of prop_name from old_frame to new_frame."""
    if old_frame == new_frame or getattr(obj, "animation_data", None) is None:
        return False

    moved = False
    for fcurve in property_fcurves(obj, prop_name):
        changed = False
        for kp in fcurve.keyframe_points:
            if int(round(kp.co.x)) == old_frame:
                dx = float(new_frame - old_frame)
                kp.co.x += dx
                kp.handle_left.x += dx
                kp.handle_right.x += dx
                changed = True
        if changed:
            fcurve.update()
            moved = True
    return moved


def set_easy_ease(obj: "bpy.types.Object", prop_name: str, frame: int) -> bool:
    """AE 'Easy Ease' (F9): smooth bezier with auto-clamped handles at the keyframe."""
    changed_any = False
    for fcurve in property_fcurves(obj, prop_name):
        changed = False
        for kp in fcurve.keyframe_points:
            if int(round(kp.co.x)) == frame:
                kp.interpolation = "BEZIER"
                kp.handle_left_type = "AUTO_CLAMPED"
                kp.handle_right_type = "AUTO_CLAMPED"
                changed = True
        if changed:
            fcurve.update()
            changed_any = True
    return changed_any


def shift_object_keyframes(obj: "bpy.types.Object", step: int) -> None:
    """Move every keyframe (and its handles) of the layer by ``step`` frames."""
    if step == 0:
        return
    for fcurve in object_fcurves(obj):
        for kp in fcurve.keyframe_points:
            kp.co.x += step
            kp.handle_left.x += step
            kp.handle_right.x += step
        fcurve.update()
