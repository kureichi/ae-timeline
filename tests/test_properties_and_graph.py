"""Unit tests for property specs, value editing and the Graph Editor data model."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from addon_ae_timeline.core import graph_model as gm
from addon_ae_timeline.core import keyframe_model as km
from addon_ae_timeline.core.layer_model import move_layer_bars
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


class _KPList(list):
    def insert(self, frame, value, *args):  # mimics fcurve.keyframe_points.insert(frame, value)
        kp = _KP(frame, value)
        self.append(kp)
        return kp


class _FC:
    def __init__(self, data_path: str, index: int, points) -> None:
        self.data_path, self.array_index = data_path, index
        self.keyframe_points = _KPList(_KP(*p) for p in points)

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


class TestGraphEditorUx(unittest.TestCase):
    def setUp(self) -> None:
        self.obj = _Obj()
        self.scene = NS(objects={"Cube": self.obj})
        self.selected = {("Cube", "Position", 1), ("Cube", "Position", 9)}

    def test_first_key_has_no_left_and_last_no_right_handle(self) -> None:
        ch = gm.collect_graph_channels(self.scene, [("Cube", "Position")], self.selected)[0]
        self.assertFalse(ch.keys[0].has_left)
        self.assertTrue(ch.keys[0].has_right)
        self.assertTrue(ch.keys[-1].has_left)
        self.assertFalse(ch.keys[-1].has_right)
        # hidden handles cannot be grabbed
        x_of = lambda f: f * 10.0
        y_of = lambda v: v * 10.0
        first = ch.keys[0]
        self.assertIsNone(gm.hit_handle([ch], x_of(first.hl[0]), y_of(first.hl[1]), x_of, y_of))
        self.assertIsNotNone(gm.hit_handle([ch], x_of(first.hr[0]), y_of(first.hr[1]), x_of, y_of))

    def test_dragged_left_handle_is_marked_selected(self) -> None:
        ch = gm.collect_graph_channels(self.scene, [("Cube", "Position")], self.selected)[0]
        gm.set_key_handle(self.scene, ch, 1, "L", 5.0, 2.0)
        kp = self.obj.fcurves[0].keyframe_points[1]
        self.assertTrue(kp.select_left_handle)
        self.assertFalse(kp.select_right_handle)
        self.assertEqual(kp.handle_left.x, 5.0)

    def test_alt_toggles_break_and_free_handles_stay_free(self) -> None:
        ch = gm.collect_graph_channels(self.scene, [("Cube", "Position")], self.selected)[0]
        self.assertTrue(gm.toggle_handle_break(self.scene, ch, 0))
        kp = self.obj.fcurves[0].keyframe_points[0]
        self.assertEqual((kp.handle_left_type, kp.handle_right_type), ("FREE", "FREE"))
        gm.set_key_handle(self.scene, ch, 0, "R", 3.0, 1.0)
        self.assertEqual(kp.handle_left_type, "FREE")  # dragging keeps them independent
        self.assertFalse(gm.toggle_handle_break(self.scene, ch, 0))
        self.assertEqual(kp.handle_left_type, "ALIGNED")

    def test_shift_constrain_picks_closest_axis(self) -> None:
        self.assertEqual(gm.constrain_handle_axis((10.0, 10.0), (50.0, 14.0)), (50.0, 10.0))  # horizontal
        self.assertEqual(gm.constrain_handle_axis((10.0, 10.0), (13.0, 60.0)), (10.0, 60.0))  # vertical

    def test_manual_zoom_keeps_pointer_value(self) -> None:
        ch = gm.collect_graph_channels(self.scene, [("Cube", "Position")], self.selected, 0, 12, 10.0)
        base = gm.compute_graph_view(ch)
        vmin, vmax = gm.zoom_manual_view(base, 2.0, 0.25)
        self.assertAlmostEqual(vmax - vmin, base.span / 2.0)
        anchor = base.vmin + 0.25 * base.span
        self.assertAlmostEqual((anchor - vmin) / (vmax - vmin), 0.25)

    def test_manual_zoom_out_is_bounded(self) -> None:
        base = gm.GraphView(0.0, 10.0)
        vmin, vmax = gm.zoom_manual_view(base, 1e-9, 0.5, fit=base)
        self.assertAlmostEqual(vmax - vmin, 10.0 * gm.GRAPH_MAX_SPAN_FACTOR)

    def test_manual_pan_shifts_the_value_range(self) -> None:
        base = gm.GraphView(0.0, 10.0)
        self.assertEqual(gm.pan_manual_view(base, 0.25), (2.5, 12.5))
        self.assertEqual(gm.pan_manual_view(base, -0.5), (-5.0, 5.0))
        self.assertAlmostEqual(gm.pan_manual_view(base, 0.25)[1] - gm.pan_manual_view(base, 0.25)[0], base.span)

    def test_auto_height_ignores_manual_range(self) -> None:
        ch = gm.collect_graph_channels(self.scene, [("Cube", "Position")], self.selected, 0, 12, 10.0)
        self.assertEqual(gm.resolve_view(ch, None, None).span, gm.compute_graph_view(ch).span)
        self.assertEqual(gm.resolve_view(ch, None, (5.0, 6.0)).span, 1.0)

    def test_locked_view_wins_over_manual(self) -> None:
        view = gm.resolve_view([], (1.0, 3.0), (5.0, 9.0))
        self.assertEqual((view.vmin, view.vmax), (1.0, 3.0))

    def test_shift_object_keyframes_moves_everything(self) -> None:
        km.shift_object_keyframes(self.obj, 5)
        self.assertEqual([k.co.x for k in self.obj.fcurves[0].keyframe_points], [6.0, 14.0])
        self.assertEqual(self.obj.fcurves[0].keyframe_points[0].handle_right.x, 8.0)
        km.shift_object_keyframes(self.obj, -5)
        self.assertEqual([k.co.x for k in self.obj.fcurves[1].keyframe_points], [1.0, 9.0])


class TestRotationSplit(unittest.TestCase):
    def test_rotation_always_expands_to_xyz(self) -> None:
        names = km.expand_property_names(("Position", "Scale", "Rotation", "Opacity"), False)
        self.assertEqual(
            names, ("Position", "Scale", "X Rotation", "Y Rotation", "Z Rotation", "Opacity")
        )

    def test_position_and_rotation_both_split(self) -> None:
        names = km.expand_property_names(("Position", "Rotation"), True)
        self.assertEqual(len(names), 6)

    def test_split_rows_edit_single_axis(self) -> None:
        spec = km.PROP_SPECS["Y Rotation"]
        self.assertEqual(spec.indices, (1,))
        self.assertEqual(spec.data_path, "rotation_euler")


class TestHandleClamp(unittest.TestCase):
    def test_right_handle_stops_at_next_key(self) -> None:
        x, y = gm.clamp_handle_to_neighbour(10.0, 0.0, 50.0, 8.0, "R", 30.0)
        self.assertEqual(x, 30.0)
        self.assertAlmostEqual(y, 4.0)  # slope preserved: 8 * (20 / 40)

    def test_left_handle_stops_at_previous_key(self) -> None:
        x, y = gm.clamp_handle_to_neighbour(10.0, 0.0, -20.0, -6.0, "L", 0.0)
        self.assertEqual(x, 0.0)
        self.assertAlmostEqual(y, -2.0)

    def test_handle_inside_range_unchanged(self) -> None:
        self.assertEqual(gm.clamp_handle_to_neighbour(10.0, 1.0, 20.0, 3.0, "R", 30.0), (20.0, 3.0))

    def test_no_neighbour_means_no_upper_limit(self) -> None:
        self.assertEqual(gm.clamp_handle_to_neighbour(10.0, 0.0, 99.0, 2.0, "R", None), (99.0, 2.0))

    def test_handle_cannot_cross_its_own_key(self) -> None:
        x, _ = gm.clamp_handle_to_neighbour(10.0, 0.0, 4.0, 1.0, "R", 30.0)
        self.assertEqual(x, 10.0)


class TestScaleChain(unittest.TestCase):
    def test_all_components_scale_by_same_factor(self) -> None:
        self.assertEqual(km.linked_scale_values((100.0, 50.0, 200.0), 0, 150.0), (150.0, 75.0, 300.0))

    def test_edited_component_is_exact(self) -> None:
        out = km.linked_scale_values((30.0, 60.0, 90.0), 1, 20.0)
        self.assertEqual(out[1], 20.0)
        self.assertAlmostEqual(out[0], 10.0)

    def test_zero_base_sets_all_equal(self) -> None:
        self.assertEqual(km.linked_scale_values((0.0, 40.0, 40.0), 0, 25.0), (25.0, 25.0, 25.0))


class TestCurveKeyframe(unittest.TestCase):
    def setUp(self) -> None:
        self.obj = _Obj()
        self.scene = NS(objects=NS(get=lambda name: self.obj if name == "Cube" else None))
        self.channels = gm.collect_graph_channels(self.scene, [("Cube", "Position")], set())

    def test_hit_curve_finds_line_and_frame(self) -> None:
        # X channel runs 0 -> 4 over frames 1..9; ppf 10, value scale 10 px
        to_x, to_y = (lambda f: f * 10.0), (lambda v: 100.0 + v * 10.0)
        hit = gm.hit_curve(self.scene, self.channels, 50.0, 120.0, to_x, to_y, lambda x: x / 10.0)
        self.assertIsNotNone(hit)
        self.assertEqual(hit[0].index, 0)
        self.assertEqual(hit[1], 5)

    def test_hit_curve_misses_far_pointer(self) -> None:
        to_x, to_y = (lambda f: f * 10.0), (lambda v: 100.0 + v * 10.0)
        self.assertIsNone(gm.hit_curve(self.scene, self.channels, 50.0, 400.0, to_x, to_y, lambda x: x / 10.0))

    def test_insert_key_keeps_curve_value_on_all_channels(self) -> None:
        self.assertTrue(gm.insert_key_on_curve(self.scene, "Cube", "Position", 5))
        fx, fy = self.obj.fcurves
        self.assertEqual(len(fx.keyframe_points), 3)
        self.assertEqual(len(fy.keyframe_points), 3)
        new = [k for k in fx.keyframe_points if k.co.x == 5.0][0]
        self.assertAlmostEqual(new.co.y, 2.0)

    def test_insert_key_skips_existing_frame(self) -> None:
        self.assertFalse(gm.insert_key_on_curve(self.scene, "Cube", "Position", 1))
        self.assertEqual(len(self.obj.fcurves[0].keyframe_points), 2)


class TestMultiLayerMove(unittest.TestCase):
    def _scene(self):
        a, b = _Obj(), _Obj()
        a.name, b.name = "A", "B"
        for o, (fi, fo) in ((a, (0, 10)), (b, (5, 20))):
            o.ae_timeline = NS(frame_in=fi, frame_out=fo)
        scene = NS(objects=NS(get=lambda n: {"A": a, "B": b}.get(n)))
        return scene, a, b

    def test_all_selected_layers_move_by_same_delta(self) -> None:
        scene, a, b = self._scene()
        moved = move_layer_bars(scene, {"A": (0, 10), "B": (5, 20)}, 7, 7)
        self.assertEqual(moved, {"A", "B"})
        self.assertEqual((a.ae_timeline.frame_in, a.ae_timeline.frame_out), (7, 17))
        self.assertEqual((b.ae_timeline.frame_in, b.ae_timeline.frame_out), (12, 27))

    def test_keyframes_of_every_layer_follow(self) -> None:
        scene, a, b = self._scene()
        move_layer_bars(scene, {"A": (0, 10), "B": (5, 20)}, 3, 3)
        for o in (a, b):
            self.assertEqual([k.co.x for k in o.fcurves[0].keyframe_points], [4.0, 12.0])

    def test_no_key_shift_without_a_step(self) -> None:
        scene, a, _b = self._scene()
        self.assertEqual(move_layer_bars(scene, {"A": (0, 10)}, 3, 0), set())
        self.assertEqual([k.co.x for k in a.fcurves[0].keyframe_points], [1.0, 9.0])

    def test_unknown_layer_is_skipped(self) -> None:
        scene, _a, _b = self._scene()
        self.assertEqual(move_layer_bars(scene, {"Gone": (0, 1)}, 1, 1), set())


class TestAntiAliasGeometry(unittest.TestCase):
    def test_polyline_mesh_feathers_edges(self) -> None:
        from addon_ae_timeline.ui import aa_geometry as aa

        verts, cols, idx = aa.build_polyline_mesh([(0, 0), (10, 5), (20, 0)], (1, 0, 0, 1), 2.0)
        self.assertEqual(len(verts), 12)
        self.assertEqual(sorted({c[3] for c in cols}), [0.0, 1])
        self.assertLess(max(max(t) for t in idx), len(verts))

    def test_horizontal_line_width(self) -> None:
        from addon_ae_timeline.ui import aa_geometry as aa

        verts, _, _ = aa.build_polyline_mesh([(0, 0), (10, 0)], (1, 1, 1, 1), 2.0, 1.0)
        self.assertEqual(sorted(round(abs(v[1]), 2) for v in verts[:4]), [0.5, 0.5, 1.5, 1.5])

    def test_degenerate_input_is_empty(self) -> None:
        from addon_ae_timeline.ui import aa_geometry as aa

        self.assertEqual(aa.build_polyline_mesh([(1, 1), (1, 1)], (1, 1, 1, 1))[0], [])

    def test_circle_mesh(self) -> None:
        from addon_ae_timeline.ui import aa_geometry as aa

        verts, cols, idx = aa.build_circle_mesh(5, 5, 3, (1, 1, 0, 1), 12)
        self.assertEqual(len(verts), 25)
        self.assertLess(max(max(t) for t in idx), len(verts))
        self.assertEqual(cols[0][3], 1)


if __name__ == "__main__":
    unittest.main()
