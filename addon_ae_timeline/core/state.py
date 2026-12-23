"""Transient runtime state for the AE Timeline canvas and modal interactions."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class TimelineRuntimeState:
    """Holds non-persistent UI interaction state and draw handler references."""

    draw_handler: Any = None
    is_running: bool = False
    is_scrubbing: bool = False
    play_start_frame: int | None = None  # frame where the running playback began
    is_panning: bool = False
    is_dragging_splitter: bool = False
    drag_col: int = 0               # 1 / 2 while a header column line is dragged
    drag_initial_col_w: float = 0.0
    is_resizing_height: bool = False
    is_dragging_keyframes: bool = False
    is_box_selecting: bool = False
    box_zone: str = ""
    splitter_grip: str = ""  # "SPLITTER" or "COLUMN_DIVIDER": which grip started the sidebar drag
    cursor_kind: str = ""    # window modal cursor currently applied ("" = default)
    box_start_x: float = 0.0
    box_start_y: float = 0.0
    box_end_x: float = 0.0
    box_end_y: float = 0.0

    # Property value scrubbing / text editing: (layer, property, component)
    is_dragging_value: bool = False
    value_target: tuple[str, str, int] | None = None
    value_start_x: float = 0.0
    value_start: float = 0.0
    value_start_all: tuple[float, ...] = ()  # all components of the property when the drag started
    value_moved: bool = False
    editing_value: tuple[str, str, int] | None = None
    edit_text: str = ""
    hovered_value: tuple[str, str, int] | None = None

    # Graph Editor drag: "", "MOVE", "SCALE" or "HANDLE"
    graph_drag: str = ""
    graph_entries: list = field(default_factory=list)
    graph_view_lock: tuple[float, float] | None = None  # frozen (vmin, vmax) while dragging
    graph_handle_info: tuple | None = None               # (channel, point_index, side)
    graph_box_handle: str = ""
    graph_anchor: tuple[float, float] = (0.0, 0.0)       # screen anchor for scaling
    graph_start: tuple[float, float] = (0.0, 0.0)        # mouse position at drag start
    graph_moved: bool = False
    graph_auto_height: bool = True  # fit the value axis to the shown curves (AE auto-zoom graph height)
    graph_manual_view: tuple[float, float] | None = None  # value range used when auto-height is off

    # Layer duration bar drag state ("MOVE", "TRIM_IN", "TRIM_OUT", or None)
    drag_bar_layer: str | None = None
    drag_bar_mode: str | None = None
    drag_initial_frame_in: int = 1
    drag_initial_frame_out: int = 250
    drag_bar_last_delta: int = 0  # frames the layer's keyframes already followed
    drag_bar_targets: dict[str, tuple[int, int]] = field(default_factory=dict)  # layer -> initial (in, out) of every layer moved together

    # Layer reorder drag (dragging a layer name up or down)
    layer_drag_anchor: str | None = None  # layer under the pointer when the drag started
    layer_drag_names: set[str] = field(default_factory=set)  # every layer being moved
    layer_drag_moved: bool = False  # False while it is still just a click
    layer_drag_y: float = 0.0
    layer_drag_select_on_click: bool = False  # plain click inside a multi-selection

    # Parent pick whip drag
    whip_source: str | None = None  # layer whose pick whip is being dragged
    whip_target: str | None = None  # layer under the pointer that can become the parent
    whip_x: float = 0.0
    whip_y: float = 0.0
    hovered_whip: str | None = None

    # Parent dropdown
    menu_layer: str | None = None  # layer whose dropdown is open
    menu_anchor: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)  # x, y, w, h of its box
    menu_hover: int | None = None
    menu_scroll: float = 0.0

    # Keyframe drag state
    drag_kf_last_delta: int = 0

    drag_start_x: float = 0.0
    drag_start_y: float = 0.0
    drag_initial_scroll_x: float = 0.0
    drag_initial_scroll_y: float = 0.0
    drag_initial_split_ratio: float = 0.38
    drag_initial_panel_height: float = 300.0

    hovered_zone: str = "NONE"
    hovered_layer_name: str | None = None
    expanded_layers: set[str] = field(default_factory=set)
    visible_props: dict[str, tuple[str, ...]] = field(default_factory=dict)
    selected_layers: set[str] = field(default_factory=set)
    selection_anchor: str | None = None  # layer clicked last without Shift; start of a Shift range
    selected_keyframes: set[tuple[str, str, int]] = field(default_factory=set)
    selected_props: set[tuple[str, str]] = field(default_factory=set)
    # Layers that became selected only because one of their properties was selected first.
    # They get a white border around the name instead of the full selected-name pill.
    implicit_layers: set[str] = field(default_factory=set)

    def clear_prop_selection(self) -> None:
        """Forget selected properties and the layers that were selected only through them."""
        self.selected_props.clear()
        self.implicit_layers.clear()

    def clear_layer_drag(self) -> None:
        self.layer_drag_anchor = None
        self.layer_drag_names = set()
        self.layer_drag_moved = False
        self.layer_drag_select_on_click = False

    def clear_pick_whip(self) -> None:
        self.whip_source = None
        self.whip_target = None

    def close_parent_menu(self) -> None:
        self.menu_layer = None
        self.menu_hover = None
        self.menu_scroll = 0.0

    def reset_interactions(self) -> None:
        self.is_scrubbing = False
        self.is_panning = False
        self.is_dragging_splitter = False
        self.drag_col = 0
        self.splitter_grip = ""
        self.is_resizing_height = False
        self.is_dragging_keyframes = False
        self.is_box_selecting = False
        self.box_zone = ""
        self.is_dragging_value = False
        self.value_target = None
        self.editing_value = None
        self.edit_text = ""
        self.hovered_value = None
        self.graph_drag = ""
        self.graph_entries = []
        self.graph_view_lock = None
        self.graph_handle_info = None
        self.graph_box_handle = ""
        self.graph_moved = False
        self.drag_kf_last_delta = 0
        self.drag_bar_layer = None
        self.drag_bar_mode = None
        self.drag_bar_last_delta = 0
        self.drag_bar_targets = {}
        self.clear_layer_drag()
        self.clear_pick_whip()
        self.close_parent_menu()
        self.hovered_whip = None
        self.hovered_zone = "NONE"
        self.hovered_layer_name = None


_STATE = TimelineRuntimeState()


def get_runtime_state() -> TimelineRuntimeState:
    """Return the global singleton runtime state."""
    return _STATE
