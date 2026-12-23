"""Unit tests for pure-Python core math and layout geometry."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from addon_ae_timeline.core.layer_model import (
    apply_stack_order,
    layer_range_names,
    reorder_names,
    sort_by_stack_order,
)
from addon_ae_timeline.core.state import TimelineRuntimeState
from addon_ae_timeline.core.time_math import (
    compute_ruler_step,
    format_timecode,
    frame_to_x,
    playhead_frames,
    visible_frame_range,
    x_to_frame,
)
from addon_ae_timeline.ui.theme import AETheme
from addon_ae_timeline.ui.layout import (
    bar_hit_mode,
    compute_layout,
    cursor_for_zone,
    hit_test_zone,
    layer_drop_target,
    value_field_layout,
    value_start_x,
)


class TestTimeMath(unittest.TestCase):
    def test_frame_x_roundtrip(self) -> None:
        track_left = 300.0
        scroll_x = -40.0
        ppf = 12.0
        for frame in (-10, 0, 1, 24, 150):
            x = frame_to_x(frame, track_left, scroll_x, ppf)
            recovered = x_to_frame(x, track_left, scroll_x, ppf)
            self.assertAlmostEqual(recovered, frame, places=6)

    def test_compute_ruler_step(self) -> None:
        major_zoomed_in, sub_in = compute_ruler_step(40.0)
        self.assertGreaterEqual(major_zoomed_in, 1)
        self.assertGreaterEqual(sub_in, 1)

        major_zoomed_out, sub_out = compute_ruler_step(2.0)
        self.assertGreater(major_zoomed_out, major_zoomed_in)
        self.assertGreaterEqual(sub_out, 1)

    def test_playhead_frames(self) -> None:
        # Playing: the CTI holds at the start frame, the preview line follows the current frame
        self.assertEqual(playhead_frames(30, 10, True), (10, 30))
        # Stopped: the CTI is at the current frame and there is no preview line
        self.assertEqual(playhead_frames(30, 10, False), (30, None))
        # Playback whose start was never seen falls back to a normal CTI
        self.assertEqual(playhead_frames(30, None, True), (30, None))

    def test_format_timecode(self) -> None:
        self.assertEqual(format_timecode(0, 24.0), "00:00:00:00")
        self.assertEqual(format_timecode(24, 24.0), "00:00:01:00")
        self.assertEqual(format_timecode(25, 24.0), "00:00:01:01")
        self.assertEqual(format_timecode(-5, 24.0), "-00:00:00:05")

    def test_visible_frame_range(self) -> None:
        start, end = visible_frame_range(300.0, 600.0, 0.0, 10.0)
        self.assertEqual(start, 0)
        self.assertEqual(end, 60)


class TestLayoutAndHitTest(unittest.TestCase):
    def test_layout_zones(self) -> None:
        layout = compute_layout(1200.0, 800.0, 300.0, 0.38)
        self.assertEqual(layout.panel.w, 1200.0)
        self.assertEqual(layout.panel.h, 300.0)
        self.assertEqual(hit_test_zone(600.0, 500.0, layout), "OUTSIDE")
        self.assertEqual(hit_test_zone(50.0, layout.top_left_bar.y + 10.0, layout), "TOP_LEFT_BAR")
        self.assertEqual(hit_test_zone(layout.splitter.x + 1.0, 100.0, layout), "SPLITTER")
        self.assertEqual(hit_test_zone(layout.work_area.x + 20.0, layout.work_area.y + 6.0, layout), "WORK_AREA")
        self.assertEqual(hit_test_zone(layout.ruler.x + 20.0, layout.ruler.y + 10.0, layout), "RULER")
        self.assertEqual(hit_test_zone(layout.layer_body.x + 20.0, 50.0, layout), "LAYER_BODY")
        self.assertEqual(hit_test_zone(layout.track_body.x + 20.0, 50.0, layout), "TRACK_BODY")
        self.assertEqual(hit_test_zone(50.0, 10.0, layout), "FOOTER")


class TestColumnDividerAndCursors(unittest.TestCase):
    def test_column_divider_zone(self) -> None:
        layout = compute_layout(1200.0, 800.0, 300.0, 0.38)
        cd = layout.column_divider
        self.assertGreater(cd.w, 0.0)
        self.assertLess(cd.right, layout.splitter.x)
        self.assertEqual(hit_test_zone(cd.x + cd.w * 0.5, cd.y + 4.0, layout), "COLUMN_DIVIDER")

    def test_column_divider_hidden_on_narrow_sidebar(self) -> None:
        layout = compute_layout(600.0, 800.0, 300.0, 0.30)  # left panel ~180px
        self.assertEqual(layout.column_divider.w, 0.0)

    def test_wider_sidebar_shrinks_track_area(self) -> None:
        narrow = compute_layout(1200.0, 800.0, 300.0, 0.30)
        wide = compute_layout(1200.0, 800.0, 300.0, 0.50)
        self.assertGreater(wide.layer_body.w, narrow.layer_body.w)
        self.assertLess(wide.track_body.w, narrow.track_body.w)

    def test_cursor_for_zone(self) -> None:
        self.assertEqual(cursor_for_zone("SPLITTER"), "MOVE_X")
        self.assertEqual(cursor_for_zone("COLUMN_DIVIDER"), "MOVE_X")
        self.assertEqual(cursor_for_zone("RESIZE_GRIP"), "MOVE_Y")
        self.assertEqual(cursor_for_zone("TRACK_BODY"), "")

    def test_bar_hit_mode(self) -> None:
        self.assertEqual(bar_hit_mode(101.0, 100.0, 300.0), "TRIM_IN")
        self.assertEqual(bar_hit_mode(298.0, 100.0, 300.0), "TRIM_OUT")
        self.assertEqual(bar_hit_mode(200.0, 100.0, 300.0), "MOVE")
        self.assertIsNone(bar_hit_mode(50.0, 100.0, 300.0))
        self.assertIsNone(bar_hit_mode(400.0, 100.0, 300.0))


class TestRuntimeState(unittest.TestCase):
    def test_reset_interactions(self) -> None:
        state = TimelineRuntimeState(is_scrubbing=True, is_panning=True, hovered_zone="RULER")
        state.reset_interactions()
        self.assertFalse(state.is_scrubbing)
        self.assertFalse(state.is_panning)
        self.assertEqual(state.hovered_zone, "NONE")

    def test_clear_prop_selection_also_clears_implicit_layers(self) -> None:
        state = TimelineRuntimeState()
        state.selected_props.add(("Cube", "Position"))
        state.implicit_layers.add("Cube")
        state.clear_prop_selection()
        self.assertFalse(state.selected_props)
        self.assertFalse(state.implicit_layers)

    def test_reset_clears_splitter_grip_but_keeps_selection(self) -> None:
        state = TimelineRuntimeState(is_dragging_splitter=True, splitter_grip="COLUMN_DIVIDER")
        state.selected_props.add(("Cube", "Position"))
        state.reset_interactions()
        self.assertEqual(state.splitter_grip, "")
        self.assertIn(("Cube", "Position"), state.selected_props)

    def test_layer_range_names(self) -> None:
        names = ["a", "b", "c", "d", "e"]
        self.assertEqual(layer_range_names(names, "b", "d"), ["b", "c", "d"])
        self.assertEqual(layer_range_names(names, "d", "b"), ["b", "c", "d"])
        self.assertEqual(layer_range_names(names, "c", "c"), ["c"])
        self.assertEqual(layer_range_names(names, "a", "e"), names)
        self.assertEqual(layer_range_names(names, "b", "missing"), [])
        self.assertEqual(layer_range_names(names, "missing", "b"), [])


class TestResizableColumns(unittest.TestCase):
    def test_default_column_lines(self) -> None:
        layout = compute_layout(1200.0, 800.0, 300.0, 0.38)
        self.assertEqual((layout.col1_x, layout.col2_x), (35.0, 63.0))

    def test_every_header_line_has_a_drag_zone(self) -> None:
        layout = compute_layout(1200.0, 800.0, 300.0, 0.38)
        y = layout.layer_header.y + 5.0
        self.assertEqual(hit_test_zone(layout.col1_x, y, layout), "COL_DIVIDER_1")
        self.assertEqual(hit_test_zone(layout.col2_x, y, layout), "COL_DIVIDER_2")
        self.assertEqual(hit_test_zone(layout.column_divider.x + 4.0, y, layout), "COLUMN_DIVIDER")
        for zone in ("COL_DIVIDER_1", "COL_DIVIDER_2", "COLUMN_DIVIDER"):
            self.assertEqual(cursor_for_zone(zone), "MOVE_X")

    def test_widening_a_column_grows_the_sidebar_and_shifts_name(self) -> None:
        base = compute_layout(1200.0, 800.0, 300.0, 0.38)
        wide = compute_layout(1200.0, 800.0, 300.0, 0.38, 55.0, 28.0)
        self.assertEqual(wide.col1_x, 55.0)
        self.assertEqual(wide.col2_x, 83.0)
        self.assertEqual(wide.layer_body.w, base.layer_body.w + 20.0)

    def test_column_widths_never_shrink_below_default(self) -> None:
        layout = compute_layout(1200.0, 800.0, 300.0, 0.38, 5.0, 5.0)
        self.assertEqual((layout.col1_x, layout.col2_x), (35.0, 63.0))


class TestValuePlacement(unittest.TestCase):
    def test_values_start_after_the_divider(self) -> None:
        self.assertEqual(value_start_x(460.0, 40.0), 460.0 - AETheme.PARENT_COL_WIDTH - 3.0 + 6.0)

    def test_long_values_slide_left_to_fit(self) -> None:
        self.assertEqual(value_start_x(460.0, 120.0), 460.0 - 120.0 - 6.0)

    def test_field_layout_spans_follow_start(self) -> None:
        x0, spans = value_field_layout(["1", "22"], 460.0, lambda t: 6.0 * len(t))
        self.assertEqual(spans[0][0], x0)


class TestLayerReorder(unittest.TestCase):
    NAMES = ["a", "b", "c", "d", "e"]

    def test_single_layer_moves_up_and_down(self) -> None:
        self.assertEqual(reorder_names(self.NAMES, {"d"}, 1), ["a", "d", "b", "c", "e"])
        self.assertEqual(reorder_names(self.NAMES, {"b"}, 4), ["a", "c", "d", "b", "e"])
        self.assertEqual(reorder_names(self.NAMES, {"a"}, 5), ["b", "c", "d", "e", "a"])

    def test_multiple_layers_move_together_and_keep_their_order(self) -> None:
        self.assertEqual(reorder_names(self.NAMES, {"b", "d"}, 0), ["b", "d", "a", "c", "e"])
        self.assertEqual(reorder_names(self.NAMES, {"b", "d"}, 5), ["a", "c", "e", "b", "d"])
        self.assertEqual(reorder_names(self.NAMES, {"a", "e"}, 2), ["b", "a", "e", "c", "d"])

    def test_dropping_in_place_changes_nothing(self) -> None:
        for insert_at in (1, 2, 3):
            self.assertEqual(reorder_names(self.NAMES, {"b", "c"}, insert_at), self.NAMES)

    def test_stored_order_and_new_layers_on_top(self) -> None:
        class Objects(dict):
            def __iter__(self):
                return iter(self.values())

        def layer(name):
            return SimpleNamespace(name=name, ae_timeline=SimpleNamespace(stack_order=0))

        scene = SimpleNamespace(objects=Objects({n: layer(n) for n in "abc"}))
        self.assertEqual([o.name for o in sort_by_stack_order(scene.objects)], ["a", "b", "c"])
        apply_stack_order(scene, ["c", "a", "b"])
        scene.objects["d"] = layer("d")
        self.assertEqual([o.name for o in sort_by_stack_order(scene.objects)], ["d", "c", "a", "b"])

    def test_drop_target_uses_the_middle_of_each_layer(self) -> None:
        heights = [20.0, 100.0, 20.0]  # the second layer is expanded
        self.assertEqual(layer_drop_target(500.0, heights, 200.0), (0, 200.0))
        self.assertEqual(layer_drop_target(185.0, heights, 200.0), (1, 180.0))
        self.assertEqual(layer_drop_target(131.0, heights, 200.0), (1, 180.0))
        self.assertEqual(layer_drop_target(129.0, heights, 200.0), (2, 80.0))
        self.assertEqual(layer_drop_target(0.0, heights, 200.0), (3, 60.0))


if __name__ == "__main__":
    unittest.main()
