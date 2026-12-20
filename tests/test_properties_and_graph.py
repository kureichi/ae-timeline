"""Unit tests for property specs, value editing and the Graph Editor data model."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from addon_ae_timeline.core import graph_model as gm
from addon_ae_timeline.core import keyframe_model as km
from addon_ae_timeline.ui.layout import value_field_spans


class _V:
    def __init__(self, x: float, y: float) -> None:
        self.x, self.y = x, y


class _KP:
    def __init__(self, x: float, y: float) -> None:
        self.co = _V(x, y)
        self.handle_left = _V(x - 2, y)
        self.handle_right = _V(x + 2, y)
        self.interpolation = "BEZIER"
        self.handle_left_type = self.handle_right_type = "AUTO_CLAMPED"

    def __setattr__(self, key, value):
        if key in {"co", "handle_left", "handle_right"} and isinstance(value, tuple):
            value = _V(*value)
        object.__setattr__(self, key, value)


class _FC:
    def __init__(self, data_path: str, index: int, points) -> None:
        self.data_path, self.array_index = data_path, index
        self.keyframe_points = [_KP(*p) for p in points]

    def update(self) -> None:
        self.keyframe_points.sort(key=lambda k: k.co.x)

    def evaluate(self, frame: float) -> float:
        a, b = self.keyframe_points[0], self.keyframe_points[-1]
        return a.co.y + (b.co.y - a.co.y) * (frame - a.co.x) / (b.co.x - a.co.x)


class _Obj:
    name = "Cube"

    def __init__(self) -> None:
        self.location = [1.0, 2.0, 3.0]
        self.scale = [1.0, 1.0, 1.0]
        self.rotation_euler = [0.0, 0.0, 0.0]
        self.color = [1.0, 1.0, 1.0, 1.0]
        self.fcurves = [_FC("location", 0, [(1, 0.0), (9, 4.0)]), _FC("location", 1, [(1, 1.0), (9, 1.0)])]
        self.animation_data = NS(action=NS(layers=[], fcurves=self.fcurves))


class TestPropertyValues(unittest.TestCase):
    def test_scale_and_rotation_use_display_units(self) -> None:
        obj = _Obj()
        km.set_property_value(obj, "Scale", 0, 250.0)
        self.assertAlmostEqual(obj.scale[0], 2.5)
        km.set_property_value(obj, "Rotation", 2, 90.0)
        self.assertAlmostEqual(obj.rotation_euler[2], 1.5707963, places=5)
        self.assertAlmostEqual(km.get_property_values(obj, "Rotation")[2], 90.0, places=4)

    def test_opacity_is_clamped(self) -> None:
        obj = _Obj()
        km.set_property_value(obj, "Opacity", 0, 150.0)
        self.assertEqual(obj.color[3], 1.0)
        km.set_property_value(obj, "Opacity", 0, -10.0)
        self.assertEqual(obj.color[3], 0.0)

    def test_separated_position_writes_single_channel(self) -> None:
        obj = _Obj()
        km.set_property_value(obj, "Y Position", 0, -4.0)
        self.assertEqual(obj.location, [1.0, -4.0, 3.0])
        self.assertEqual(km.get_property_values(obj, "Z Position"), (3.0,))

    def test_anchor_point_is_not_editable(self) -> None:
        self.assertIsNone(km.get_property_values(_Obj(), "Anchor Point"))
        self.assertFalse(km.set_property_value(_Obj(), "Anchor Point", 0, 1.0))

    def test_expand_property_names(self) -> None:
        names = ("Anchor Point", "Position", "Scale")
        self.assertEqual(km.expand_property_names(names, False), names)
        self.assertEqual(
            km.expand_property_names(names, True),
            ("Anchor Point", "X Position", "Y Position", "Z Position", "Scale"),
        )

    def test_keyframes_per_dimension(self) -> None:
        obj = _Obj()
        self.assertEqual([k.frame for k in km.get_property_keyframes(obj, "X Position")], [1, 9])
        self.assertEqual([k.frame for k in km.get_property_keyframes(obj, "Z Position")], [])
        self.assertEqual([k.frame for k in km.get_property_keyframes(obj, "Position")], [1, 9])

    def test_format_components(self) -> None:
        self.assertEqual(km.format_value_components("Scale", (100.0, 50.0)), ["100.0", "50.0%"])

    def test_value_field_spans(self) -> None:
        spans = value_field_spans(["1.0", "22.0"], 100.0, lambda t: 6.0 * len(t))
        self.assertEqual(spans[0], (100.0, 118.0))
        self.assertGreater(spans[1][0], spans[0][1])


class TestGraphModel(unittest.TestCase):
    def setUp(self) -> None:
        self.obj = _Obj()
        self.scene = NS(objects={"Cube": self.obj})
        self.selected = {("Cube", "Position", 1), ("Cube", "Position", 9)}

    def test_collect_channels_and_samples(self) -> None:
        channels = gm.collect_graph_channels(self.scene, gm.shown_properties(set(), self.selected), self.selected, 0, 12, 10.0)
        self.assertEqual([c.index for c in channels], [0, 1])
        self.assertTrue(all(k.selected for c in channels for k in c.keys))
        self.assertGreater(len(channels[0].samples), 10)

    def test_view_and_grid(self) -> None:
        channels = gm.collect_graph_channels(self.scene, [("Cube", "Position")], self.selected, 0, 12, 10.0)
        view = gm.compute_graph_view(channels)
        self.assertLess(view.vmin, 0.0)
        self.assertGreater(view.vmax, 4.0)
        grid = gm.nice_grid_values(view.vmin, view.vmax)
        self.assertIn(0.0, grid)
        self.assertEqual(gm.GraphView(0.0, 10.0).from_y(gm.GraphView(0.0, 10.0).to_y(4.0, 20.0, 100.0), 20.0, 100.0), 4.0)

    def test_move_and_finalize(self) -> None:
        entries = gm.build_drag_snapshot(self.scene, self.selected)
        gm.apply_graph_transform(self.scene, entries, 3, 1.0)
        mapping = gm.finalize_graph_transform(self.scene, entries)
        self.assertEqual(mapping[("Cube", "Position", 1)], 4)
        self.assertEqual(self.obj.fcurves[0].keyframe_points[0].co.y, 1.0)

    def test_scale_time_around_anchor(self) -> None:
        entries = gm.build_drag_snapshot(self.scene, self.selected)
        gm.apply_graph_transform(self.scene, entries, 0, 0.0, 2.0, 1.0, 1.0, 0.0)
        gm.finalize_graph_transform(self.scene, entries)
        self.assertEqual([k.co.x for k in self.obj.fcurves[0].keyframe_points], [1.0, 17.0])

    def test_handle_drag_aligns_and_clamps(self) -> None:
        channels = gm.collect_graph_channels(self.scene, [("Cube", "Position")], self.selected)
        gm.set_key_handle(self.scene, channels[0], 0, "R", -5.0, 2.0)
        kp = self.obj.fcurves[0].keyframe_points[0]
        self.assertEqual(kp.handle_right.x, 1.0)  # cannot go left of the key
        self.assertEqual(kp.handle_left_type, "ALIGNED")

    def test_transform_box(self) -> None:
        self.assertIsNone(gm.screen_box([(1.0, 1.0)]))
        box = gm.screen_box([(10.0, 10.0), (110.0, 60.0)])
        self.assertEqual(gm.hit_box_handle(box, 110.0, 35.0), "R")
        self.assertEqual(gm.box_anchor(box, "R"), (10.0, 35.0))
        self.assertEqual(gm.box_anchor(box, "TR"), (10.0, 10.0))
        self.assertTrue(gm.handle_scales_time("TL"))
        self.assertFalse(gm.handle_scales_value("L"))


if __name__ == "__main__":
    unittest.main()
