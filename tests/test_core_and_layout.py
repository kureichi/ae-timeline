"""Unit tests for pure-Python core math and layout geometry."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from addon_ae_timeline.core.state import TimelineRuntimeState
from addon_ae_timeline.core.time_math import (
    compute_ruler_step,
    format_timecode,
    frame_to_x,
    visible_frame_range,
    x_to_frame,
)
from addon_ae_timeline.ui.layout import compute_layout, hit_test_zone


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


class TestRuntimeState(unittest.TestCase):
    def test_reset_interactions(self) -> None:
        state = TimelineRuntimeState(is_scrubbing=True, is_panning=True, hovered_zone="RULER")
        state.reset_interactions()
        self.assertFalse(state.is_scrubbing)
        self.assertFalse(state.is_panning)
        self.assertEqual(state.hovered_zone, "NONE")


if __name__ == "__main__":
    unittest.main()
