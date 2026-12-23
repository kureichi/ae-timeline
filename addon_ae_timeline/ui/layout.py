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
    top_left_bar: Rect
    graph_toggle_btn: Rect
    layer_header: Rect
    layer_body: Rect
    splitter: Rect
    column_divider: Rect
    work_area: Rect
    ruler: Rect
    track_body: Rect
    footer_left: Rect
    footer_right: Rect
    zoom_slider: Rect
    col_divider_1: Rect  # after the switches column (eye / arrow)
    col_divider_2: Rect  # after the label colour / # column, i.e. before Layer Name
    col1_x: float        # x of the first column line, relative to the layer panel's left edge
    col2_x: float        # x of the second column line = where the Layer Name column starts


    graph_auto_btn: Rect


def compute_layout(
    region_width: float,
    region_height: float,
    panel_height: float,
    split_ratio: float,
    col_switch_w: float = AETheme.COL_SWITCH_WIDTH,
    col_num_w: float = AETheme.COL_NUM_WIDTH,
) -> TimelineLayout:
    """Compute all AE Timeline panel rectangles for the current 3D Viewport region."""
    clamped_height = clamp(panel_height, 150.0, max(150.0, region_height - 40.0))
    clamped_split = clamp(split_ratio, 0.22, 0.65)

    panel = Rect(0.0, 0.0, float(region_width), clamped_height)
    resize_grip = Rect(
        0.0,
        clamped_height - AETheme.RESIZE_GRIP_HEIGHT,
        float(region_width),
        AETheme.RESIZE_GRIP_HEIGHT,
    )

    # Header columns the user can widen shift everything after them; the sidebar grows with them.
    col1_w = clamp(col_switch_w, AETheme.COL_SWITCH_WIDTH, AETheme.COL_MAX_WIDTH)
    col2_w = clamp(col_num_w, AETheme.COL_NUM_WIDTH, AETheme.COL_MAX_WIDTH)
    col_extra = (col1_w - AETheme.COL_SWITCH_WIDTH) + (col2_w - AETheme.COL_NUM_WIDTH)
    left_w = min(round(float(region_width) * clamped_split) + col_extra, max(60.0, float(region_width) - 60.0))
    col1_x = col1_w
    col2_x = col1_w + col2_w
    splitter_w = AETheme.SPLITTER_WIDTH
    right_x = left_w + splitter_w
    right_w = max(40.0, float(region_width) - right_x)

    # Top header height = TOP_BAR_HEIGHT (36) + LAYER_HEADER_HEIGHT (22) = 58px
    header_total_h = AETheme.TOP_BAR_HEIGHT + AETheme.LAYER_HEADER_HEIGHT
    body_top_y = max(AETheme.FOOTER_HEIGHT, clamped_height - header_total_h)
    body_h = max(0.0, body_top_y - AETheme.FOOTER_HEIGHT)

    # Left top bar & layer header
    top_left_y = clamped_height - AETheme.TOP_BAR_HEIGHT
    top_left_bar = Rect(0.0, top_left_y, left_w, AETheme.TOP_BAR_HEIGHT)
    layer_header = Rect(0.0, body_top_y, left_w, AETheme.LAYER_HEADER_HEIGHT)

    # Graph Editor icon button at the right end of top_left_bar (next to splitter)
    btn_size = 22.0
    graph_toggle_btn = Rect(
        max(4.0, left_w - btn_size - 6.0),
        top_left_y + (AETheme.TOP_BAR_HEIGHT - btn_size) * 0.5,
        btn_size,
        btn_size,
    )

    # Right work area + time ruler aligned with left header_total_h
    work_area_y = clamped_height - AETheme.WORK_AREA_HEIGHT
    work_area = Rect(right_x, work_area_y, right_w, AETheme.WORK_AREA_HEIGHT)
    ruler = Rect(right_x, body_top_y, right_w, header_total_h - AETheme.WORK_AREA_HEIGHT)

    # Bodies & splitter
    layer_body = Rect(0.0, AETheme.FOOTER_HEIGHT, left_w, body_h)
    track_body = Rect(right_x, AETheme.FOOTER_HEIGHT, right_w, body_h)
    splitter = Rect(left_w, AETheme.FOOTER_HEIGHT, splitter_w, clamped_height - AETheme.FOOTER_HEIGHT)

    # Small divider between "Layer Name" and "Parent & Link" (header row only).
    # Zero-width when the Parent column is hidden (narrow sidebar).
    if left_w > 280.0:
        divider_cx = left_w - AETheme.PARENT_COL_WIDTH - 3.0
        divider_w = AETheme.COLUMN_DIVIDER_HIT_WIDTH
        column_divider = Rect(divider_cx - divider_w * 0.5, body_top_y, divider_w, AETheme.LAYER_HEADER_HEIGHT)
    else:
        column_divider = Rect(0.0, 0.0, 0.0, 0.0)

    col_div_w = AETheme.COLUMN_DIVIDER_HIT_WIDTH
    col_divider_1 = Rect(col1_x - col_div_w * 0.5, body_top_y, col_div_w, AETheme.LAYER_HEADER_HEIGHT)
    col_divider_2 = Rect(col2_x - col_div_w * 0.5, body_top_y, col_div_w, AETheme.LAYER_HEADER_HEIGHT)

    # Footer
    footer_left = Rect(0.0, 0.0, left_w, AETheme.FOOTER_HEIGHT)
    footer_right = Rect(right_x, 0.0, right_w, AETheme.FOOTER_HEIGHT)
    zoom_w = min(130.0, max(60.0, right_w * 0.25))
    zoom_slider = Rect(right_x + 12.0, 3.0, zoom_w, AETheme.FOOTER_HEIGHT - 6.0)
    # Auto-height toggle of the graph editor (magnifier with up/down arrows), right of the zoom slider
    auto_btn_w = 34.0
    graph_auto_btn = Rect(zoom_slider.right + 14.0, 2.0, auto_btn_w, AETheme.FOOTER_HEIGHT - 4.0)
    if graph_auto_btn.right > right_x + right_w - 4.0:
        graph_auto_btn = Rect(0.0, 0.0, 0.0, 0.0)

    return TimelineLayout(
        panel=panel,
        resize_grip=resize_grip,
        top_left_bar=top_left_bar,
        graph_toggle_btn=graph_toggle_btn,
        layer_header=layer_header,
        layer_body=layer_body,
        splitter=splitter,
        column_divider=column_divider,
        work_area=work_area,
        ruler=ruler,
        track_body=track_body,
        footer_left=footer_left,
        footer_right=footer_right,
        zoom_slider=zoom_slider,
        col_divider_1=col_divider_1,
        col_divider_2=col_divider_2,
        col1_x=col1_x,
        col2_x=col2_x,


        graph_auto_btn=graph_auto_btn,
    )


def hit_test_zone(px: float, py: float, layout: TimelineLayout) -> str:
    """Return the semantic UI zone under cursor (px, py)."""
    if not layout.panel.contains(px, py):
        return "OUTSIDE"
    if layout.resize_grip.contains(px, py):
        return "RESIZE_GRIP"
    if layout.graph_toggle_btn.contains(px, py):
        return "GRAPH_TOGGLE"
    if layout.top_left_bar.contains(px, py):
        return "TOP_LEFT_BAR"
    if layout.splitter.contains(px, py):
        return "SPLITTER"
    if layout.column_divider.w > 0.0 and layout.column_divider.contains(px, py):
        return "COLUMN_DIVIDER"
    if layout.col_divider_1.contains(px, py):
        return "COL_DIVIDER_1"
    if layout.col_divider_2.contains(px, py):
        return "COL_DIVIDER_2"
    if layout.work_area.contains(px, py):
        return "WORK_AREA"
    if layout.ruler.contains(px, py):
        return "RULER"
    if layout.layer_header.contains(px, py):
        return "LAYER_HEADER"
    if layout.layer_body.contains(px, py):
        return "LAYER_BODY"
    if layout.track_body.contains(px, py):
        return "TRACK_BODY"
    if layout.graph_auto_btn.w > 0.0 and layout.graph_auto_btn.contains(px, py):
        return "GRAPH_AUTO"
    if layout.footer_left.contains(px, py) or layout.footer_right.contains(px, py):
        return "FOOTER"
    return "PANEL"


def pickwhip_rect(layer_right: float, row_y: float) -> Rect:
    """Hit box of the parent pick whip icon at the start of the Parent & Link column."""
    return Rect(layer_right - AETheme.PARENT_COL_WIDTH, row_y + 2.0, 18.0, AETheme.ROW_HEIGHT - 4.0)


def parent_box_rect(layer_right: float, row_y: float) -> Rect:
    """Hit/draw box of the parent dropdown, right of the pick whip."""
    x = pickwhip_rect(layer_right, row_y).right + 2.0
    return Rect(x, row_y + 3.0, layer_right - x - 6.0, AETheme.ROW_HEIGHT - 6.0)


MENU_ITEM_H = 20.0
MENU_SEPARATOR_H = 7.0  # gap with a line below the "None" row
MENU_PAD = 4.0


@dataclass(frozen=True)
class DropdownMenu:
    """Geometry of the open parent dropdown."""

    panel: Rect
    items: tuple[Rect, ...]  # one per entry, already scrolled; may lie outside the panel
    max_scroll: float

    def item_at(self, px: float, py: float) -> int | None:
        if not (self.panel.x <= px <= self.panel.right and self.panel.y + MENU_PAD <= py <= self.panel.top - MENU_PAD):
            return None
        return next((i for i, item in enumerate(self.items) if item.contains(px, py)), None)


def dropdown_menu(anchor: Rect, count: int, width: float, region_w: float, region_h: float,
                  scroll: float = 0.0) -> DropdownMenu:
    """Place a menu below ``anchor``, or above it when there is more room there.

    It never covers ``anchor``: releasing the click that opened it must not pick an entry.
    """
    content = count * MENU_ITEM_H + (MENU_SEPARATOR_H if count > 1 else 0.0) + MENU_PAD * 2
    below = anchor.y - 4.0
    above = region_h - anchor.top - 4.0
    opens_down = content <= below or below >= above
    height = max(0.0, min(content, below if opens_down else above))
    x = max(0.0, min(anchor.x, region_w - width))
    y = anchor.y - 2.0 - height if opens_down else anchor.top + 2.0
    panel = Rect(x, y, width, height)
    max_scroll = max(0.0, content - height)
    cursor = panel.top - MENU_PAD + max(0.0, min(scroll, max_scroll))
    items = []
    for index in range(count):
        cursor -= MENU_ITEM_H
        items.append(Rect(x, cursor, width, MENU_ITEM_H))
        if index == 0:
            cursor -= MENU_SEPARATOR_H
    return DropdownMenu(panel, tuple(items), max_scroll)


def layer_row_bottoms(layers, first_top: float) -> list[float]:
    """Bottom y of every layer's own row, listed top to bottom starting at ``first_top``."""
    bottoms: list[float] = []
    y = first_top
    for height in layer_block_heights(layers):
        bottoms.append(y - AETheme.ROW_HEIGHT)
        y -= height
    return bottoms


def layer_drop_target(my: float, block_heights, first_top: float) -> tuple[int, float]:
    """Gap where dragged layers would be dropped: (insert index, y of that gap).

    ``block_heights`` is the height of every layer including its expanded property rows, listed top
    to bottom starting at ``first_top``. The upper half of a block drops above it, the lower half below.
    """
    y = first_top
    for index, height in enumerate(block_heights):
        if my > y - height * 0.5:
            return index, y
        y -= height
    return len(block_heights), y


def layer_block_heights(layers) -> list[float]:
    """Pixel height of each layer row together with its visible property rows."""
    return [
        AETheme.ROW_HEIGHT + (AETheme.SUB_ROW_HEIGHT * len(layer.properties) if layer.expanded else 0.0)
        for layer in layers
    ]


# Blender window cursor names (``Window.cursor_set``) for resizable zones.
_ZONE_CURSORS: dict[str, str] = {
    "SPLITTER": "MOVE_X",
    "COLUMN_DIVIDER": "MOVE_X",
    "COL_DIVIDER_1": "MOVE_X",
    "COL_DIVIDER_2": "MOVE_X",
    "RESIZE_GRIP": "MOVE_Y",
}

BAR_EDGE_HIT_PX = 6.0
BAR_MIN_WIDTH_PX = 6.0


def cursor_for_zone(zone: str) -> str:
    """Return the Blender cursor name for a hovered zone ("" means default arrow)."""
    return _ZONE_CURSORS.get(zone, "")


def bar_hit_mode(mx: float, bar_x1: float, bar_x2: float, edge_px: float = BAR_EDGE_HIT_PX) -> str | None:
    """Classify a mouse X against a layer duration bar: "TRIM_IN", "TRIM_OUT", "MOVE" or None."""
    bar_x2 = max(bar_x1 + BAR_MIN_WIDTH_PX, bar_x2)
    if mx < bar_x1 - 4.0 or mx > bar_x2 + 4.0:
        return None
    if abs(mx - bar_x1) <= edge_px:
        return "TRIM_IN"
    if abs(mx - bar_x2) <= edge_px:
        return "TRIM_OUT"
    return "MOVE"


def value_field_spans(texts, x_start: float, measure) -> list[tuple[float, float]]:
    """X span (start, end) of each comma-separated value component drawn from x_start."""
    spans: list[tuple[float, float]] = []
    sep_w = float(measure(", "))
    x = x_start
    for text in texts:
        w = float(measure(text))
        spans.append((x, x + w))
        x += w + sep_w
    return spans


def value_start_x(layer_right: float, total_w: float, chain_slot: float = 0.0) -> float:
    """Left edge of a property's blue values.

    They start just after the Layer Name / Parent divider (where AE shows them), and slide left
    when the numbers would otherwise run past the sidebar edge.
    """
    divider_x = layer_right - AETheme.PARENT_COL_WIDTH - 3.0
    return min(divider_x + 6.0 + chain_slot, layer_right - total_w - 6.0)


def value_field_layout(texts, layer_right: float, measure, chain_slot: float = 0.0):
    """(x_start, spans) of a property's value components inside the layer panel."""
    base = value_field_spans(texts, 0.0, measure)
    total_w = base[-1][1] if base else 0.0
    x0 = value_start_x(layer_right, total_w, chain_slot)
    return x0, value_field_spans(texts, x0, measure)


SCALE_CHAIN_SLOT = 19.0  # room taken by the Scale chain toggle in front of the values


def scale_chain_rect(value_x: float, sub_y: float, row_h: float) -> Rect:
    """Hit/draw box of the Scale chain toggle, just left of the first value number."""
    size = 14.0
    return Rect(value_x - size - 5.0, sub_y + (row_h - size) * 0.5, size, size)
