"""Layout geometry and hit-testing for the docked AE Timeline panel."""

from __future__ import annotations

from dataclasses import dataclass

from ..core.time_math import clamp
from .theme import AETheme


@dataclass(frozen=True)
class Rect:
    """Axis-aligned 2D rectangle in Blender region pixel coordinates (origin bottom-left)."""

    x: float
    y: float
    w: float
    h: float

    @property
    def right(self) -> float:
        return self.x + self.w

    @property
    def top(self) -> float:
        return self.y + self.h

    def contains(self, px: float, py: float) -> bool:
        return self.x <= px <= self.right and self.y <= py <= self.top


@dataclass(frozen=True)
class TimelineLayout:
    """Computed pixel rectangles for every section of the AE Timeline."""

    panel: Rect
    resize_grip: Rect
    top_bar: Rect
    graph_toggle_btn: Rect
    layer_header: Rect
    layer_body: Rect
    splitter: Rect
    ruler: Rect
    track_body: Rect


def compute_layout(
    region_width: float,
    region_height: float,
    panel_height: float,
    split_ratio: float,
) -> TimelineLayout:
    """Compute all AE Timeline panel rectangles for the current 3D Viewport region."""
    clamped_height = clamp(panel_height, 140.0, max(140.0, region_height - 40.0))
    clamped_split = clamp(split_ratio, 0.18, 0.65)

    panel = Rect(0.0, 0.0, float(region_width), clamped_height)
    resize_grip = Rect(
        0.0,
        clamped_height - AETheme.RESIZE_GRIP_HEIGHT,
        float(region_width),
        AETheme.RESIZE_GRIP_HEIGHT,
    )
    top_bar_y = clamped_height - AETheme.TOP_BAR_HEIGHT
    top_bar = Rect(0.0, top_bar_y, float(region_width), AETheme.TOP_BAR_HEIGHT)

    btn_w = 96.0
    btn_h = 20.0
    graph_toggle_btn = Rect(
        max(8.0, float(region_width) - btn_w - 10.0),
        top_bar_y + (AETheme.TOP_BAR_HEIGHT - btn_h) * 0.5,
        btn_w,
        btn_h,
    )

    body_top = top_bar_y
    ruler_y = body_top - AETheme.RULER_HEIGHT
    left_w = round(float(region_width) * clamped_split)
    splitter_w = AETheme.SPLITTER_WIDTH
    right_x = left_w + splitter_w
    right_w = max(40.0, float(region_width) - right_x)

    layer_header = Rect(0.0, ruler_y, left_w, AETheme.RULER_HEIGHT)
    layer_body = Rect(0.0, 0.0, left_w, max(0.0, ruler_y))
    splitter = Rect(left_w, 0.0, splitter_w, body_top)
    ruler = Rect(right_x, ruler_y, right_w, AETheme.RULER_HEIGHT)
    track_body = Rect(right_x, 0.0, right_w, max(0.0, ruler_y))

    return TimelineLayout(
        panel=panel,
        resize_grip=resize_grip,
        top_bar=top_bar,
        graph_toggle_btn=graph_toggle_btn,
        layer_header=layer_header,
        layer_body=layer_body,
        splitter=splitter,
        ruler=ruler,
        track_body=track_body,
    )


def hit_test_zone(px: float, py: float, layout: TimelineLayout) -> str:
    """Return the semantic UI zone under cursor (px, py)."""
    if not layout.panel.contains(px, py):
        return "OUTSIDE"
    if layout.resize_grip.contains(px, py):
        return "RESIZE_GRIP"
    if layout.graph_toggle_btn.contains(px, py):
        return "GRAPH_TOGGLE"
    if layout.top_bar.contains(px, py):
        return "TOP_BAR"
    if layout.splitter.contains(px, py):
        return "SPLITTER"
    if layout.ruler.contains(px, py):
        return "RULER"
    if layout.layer_header.contains(px, py):
        return "LAYER_HEADER"
    if layout.layer_body.contains(px, py):
        return "LAYER_BODY"
    if layout.track_body.contains(px, py):
        return "TRACK_BODY"
    return "PANEL"
