"""AE-style layer parenting on top of Blender object parenting.

Like After Effects, changing a parent never makes a layer jump: its world transform at the current
frame stays the same. While the new parent is a layer, the compensation is stored in
``matrix_parent_inverse`` so the child's values and keyframes are left untouched. Setting the parent
back to "None" has no parent matrix to hold it, so the offset is applied to the values and keyframes.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from .keyframe_model import find_fcurve

if TYPE_CHECKING:
    import bpy

_EPSILON = 1e-6


def is_same_or_descendant(obj, ancestor) -> bool:
    """True when ``obj`` is ``ancestor`` or sits anywhere below it (so it cannot become its parent)."""
    while obj is not None:
        if obj == ancestor:
            return True
        obj = obj.parent
    return False


def parent_targets(source: str, selected: set[str], order: list[str]) -> list[str]:
    """Layers affected by a parent change made on ``source``'s row, in timeline order.

    As in After Effects, using the pick whip or dropdown of a selected layer changes every selected
    layer; on an unselected layer it changes only that one.
    """
    names = selected if source in selected else {source}
    return [name for name in order if name in names]


def parent_menu_entries(ordered, obj) -> list[tuple[str, str, bool]]:
    """Dropdown rows (label, parent name, enabled) for ``obj``; an empty name means "None".

    ``ordered`` are the layers top first. The layer itself and its children are disabled.
    """
    entries = [("None", "", True)]
    entries.extend(
        (f"{number}. {other.name}", other.name, not is_same_or_descendant(other, obj))
        for number, other in enumerate(ordered, start=1)
    )
    return entries


def set_layer_parents(scene, names: list[str], parent_name: str | None) -> list[str]:
    """Parent the layers to ``parent_name`` (None = no parent). Returns the layers that changed.

    Layers that would create a loop (the new parent itself or one of its ancestors) are skipped.
    """
    parent = scene.objects.get(parent_name) if parent_name else None
    if parent_name and parent is None:
        return []
    children = [
        obj for obj in (scene.objects.get(name) for name in names)
        if obj is not None and obj.parent != parent
        and (parent is None or not is_same_or_descendant(parent, obj))
    ]
    if not children:
        return []

    hidden = _evaluate_chains(scene, children + ([parent] if parent is not None else []))
    try:
        # Read every offset before changing anything: one child may sit below another one
        offsets = [_parent_offset(obj) for obj in children]
        parent_world = parent.matrix_world.copy() if parent is not None else None
        for obj, offset in zip(children, offsets):
            obj.parent = parent
            obj.parent_type = "OBJECT"
            if parent is None:
                obj.matrix_parent_inverse.identity()
                _apply_offset(obj, offset)
            else:
                obj.matrix_parent_inverse = parent_world.inverted_safe() @ offset
    finally:
        for obj in hidden:
            obj.hide_viewport = True
    scene.frame_set(scene.frame_current)
    return [obj.name for obj in children]


def _evaluate_chains(scene, objects) -> list:
    """Bring the objects and their ancestors up to date at the current frame.

    Blender does not evaluate hidden objects, and layers outside their in/out range are hidden, so
    they are shown for one evaluation. Returns the objects that have to be hidden again.
    """
    hidden = []
    for obj in objects:
        while obj is not None:
            if obj.hide_viewport:
                obj.hide_viewport = False
                hidden.append(obj)
            obj = obj.parent
    scene.frame_set(scene.frame_current)
    for obj in hidden:
        obj.hide_viewport = False  # the frame handler hides out-of-range layers again
    scene.view_layers[0].update()
    return hidden


def _parent_offset(obj):
    """The matrix currently applied on top of the object's own transform by its parent."""
    from mathutils import Matrix

    if obj.parent is None:
        return Matrix.Identity(4)
    if obj.parent_type == "OBJECT":
        return obj.parent.matrix_world @ obj.matrix_parent_inverse
    return obj.matrix_world @ obj.matrix_basis.inverted_safe()  # bone / vertex parents


def _apply_offset(obj, offset) -> None:
    """Move ``offset`` into the object's own values and keyframes (used when unparenting)."""
    from mathutils import Matrix

    if all(abs(a - b) < _EPSILON for row, ref in zip(offset, Matrix.Identity(4)) for a, b in zip(row, ref)):
        return
    old_rotation = obj.rotation_euler.copy()
    old_scale = obj.scale.copy()
    basis = offset @ obj.matrix_basis
    linear = offset.to_3x3()
    shift = offset.to_translation()

    obj.matrix_basis = basis
    if obj.rotation_mode not in {"QUATERNION", "AXIS_ANGLE"}:
        obj.rotation_euler = basis.to_euler(obj.rotation_mode, old_rotation)

    _transform_location_keys(obj, linear, shift)
    for axis in range(3):
        turn = obj.rotation_euler[axis] - old_rotation[axis]
        _map_keys(obj, "rotation_euler", axis, lambda v, turn=turn: v + turn)
        ratio = obj.scale[axis] / old_scale[axis] if abs(old_scale[axis]) > _EPSILON else 1.0
        _map_keys(obj, "scale", axis, lambda v, ratio=ratio: v * ratio)


def _map_keys(obj, data_path: str, index: int, convert) -> None:
    fcurve = find_fcurve(obj, data_path, index)
    if fcurve is None:
        return
    for kp in fcurve.keyframe_points:
        kp.co.y = convert(kp.co.y)
        kp.handle_left.y = convert(kp.handle_left.y)
        kp.handle_right.y = convert(kp.handle_right.y)
    fcurve.update()


def _transform_location_keys(obj, linear, shift) -> None:
    """Apply ``v -> linear @ v + shift`` to the location animation."""
    curves = [find_fcurve(obj, "location", axis) for axis in range(3)]
    if not any(curves):
        return
    mixes_axes = any(abs(linear[i][j]) > _EPSILON for i in range(3) for j in range(3) if i != j)
    if not mixes_axes:
        for axis in range(3):
            _map_keys(obj, "location", axis, lambda v, a=axis: linear[a][a] * v + shift[a])
        return

    # A rotated offset mixes X / Y / Z, so all three axes need a key on every keyed frame
    frames = sorted({kp.co.x for fc in curves if fc is not None for kp in fc.keyframe_points})
    static = obj.location.copy()  # already transformed
    rest = linear.inverted_safe() @ (static - shift)
    samples = {
        frame: [curves[a].evaluate(frame) if curves[a] is not None else rest[a] for a in range(3)]
        for frame in frames
    }
    for axis in range(3):
        if curves[axis] is None:
            for frame in frames:
                obj.keyframe_insert(data_path="location", index=axis, frame=frame)
            curves[axis] = find_fcurve(obj, "location", axis)
    curves = [find_fcurve(obj, "location", axis) for axis in range(3)]
    for axis, fcurve in enumerate(curves):
        keyed = {kp.co.x for kp in fcurve.keyframe_points}
        for frame in frames:
            if frame not in keyed:
                fcurve.keyframe_points.insert(frame, samples[frame][axis], options={"FAST"})
        fcurve.update()

    for i, frame in enumerate(frames):
        keys = [next(kp for kp in fc.keyframe_points if kp.co.x == frame) for fc in curves]
        for attr in ("handle_left", "handle_right", "co"):
            values = [samples[frame][a] if attr == "co" else getattr(keys[a], attr).y for a in range(3)]
            for axis in range(3):
                getattr(keys[axis], attr).y = sum(linear[axis][j] * values[j] for j in range(3)) + shift[axis]
    for fcurve in curves:
        fcurve.update()
