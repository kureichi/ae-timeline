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
    is_panning: bool = False
    is_dragging_splitter: bool = False
    is_resizing_height: bool = False

    drag_start_x: float = 0.0
    drag_start_y: float = 0.0
    drag_initial_scroll_x: float = 0.0
    drag_initial_scroll_y: float = 0.0
    drag_initial_split_ratio: float = 0.32
    drag_initial_panel_height: float = 280.0

    hovered_zone: str = "NONE"
    hovered_layer_name: str | None = None
    expanded_layers: set[str] = field(default_factory=set)

    def reset_interactions(self) -> None:
        self.is_scrubbing = False
        self.is_panning = False
        self.is_dragging_splitter = False
        self.is_resizing_height = False
        self.hovered_zone = "NONE"
        self.hovered_layer_name = None


_STATE = TimelineRuntimeState()


def get_runtime_state() -> TimelineRuntimeState:
    """Return the global singleton runtime state."""
    return _STATE
