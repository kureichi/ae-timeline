"""Adobe After Effects-inspired dark color palette and metrics."""

from __future__ import annotations

RGBA = tuple[float, float, float, float]


class AETheme:
    """Color constants and sizing metrics for the AE Timeline UI."""

    # Backgrounds
    BG_PANEL: RGBA = (0.137, 0.137, 0.137, 0.96)       # #232323
    BG_HEADER: RGBA = (0.106, 0.106, 0.106, 0.98)      # #1B1B1B
    BG_RULER: RGBA = (0.118, 0.118, 0.118, 0.98)       # #1E1E1E
    BG_ROW_EVEN: RGBA = (0.149, 0.149, 0.149, 0.95)    # #262626
    BG_ROW_ODD: RGBA = (0.165, 0.165, 0.165, 0.95)     # #2A2A2A
    BG_ROW_SUB: RGBA = (0.125, 0.125, 0.125, 0.95)     # #202020
    BG_ROW_SELECTED: RGBA = (0.180, 0.255, 0.345, 0.95)
    BG_ROW_HOVER: RGBA = (0.200, 0.200, 0.215, 0.95)

    # Borders & Dividers
    BORDER_DARK: RGBA = (0.070, 0.070, 0.070, 1.0)     # #121212
    BORDER_SUBTLE: RGBA = (0.220, 0.220, 0.220, 1.0)   # #383838
    SPLITTER: RGBA = (0.090, 0.090, 0.090, 1.0)
    SPLITTER_HOVER: RGBA = (0.290, 0.620, 1.000, 0.85)

    # Ruler & Work Area
    TICK_MAJOR: RGBA = (0.450, 0.450, 0.450, 1.0)
    TICK_MINOR: RGBA = (0.270, 0.270, 0.270, 1.0)
    GRID_VERTICAL: RGBA = (0.200, 0.200, 0.200, 0.35)
    WORK_AREA_BG: RGBA = (0.230, 0.230, 0.230, 0.85)
    WORK_AREA_HANDLE: RGBA = (0.290, 0.620, 1.000, 1.0)

    # Playhead / CTI (AE Blue)
    PLAYHEAD: RGBA = (0.243, 0.608, 1.000, 1.0)        # #3E9BFF
    PLAYHEAD_LINE: RGBA = (0.243, 0.608, 1.000, 0.85)

    # Text
    TEXT_PRIMARY: RGBA = (0.820, 0.820, 0.820, 1.0)
    TEXT_SECONDARY: RGBA = (0.560, 0.560, 0.560, 1.0)
    TEXT_MUTED: RGBA = (0.400, 0.400, 0.400, 1.0)
    TEXT_ACCENT: RGBA = (0.290, 0.639, 1.000, 1.0)     # #4AA3FF

    # Buttons / Switches
    BTN_BG: RGBA = (0.200, 0.200, 0.200, 1.0)
    BTN_ACTIVE: RGBA = (0.243, 0.540, 0.880, 1.0)
    EYE_ON: RGBA = (0.780, 0.780, 0.780, 1.0)
    EYE_OFF: RGBA = (0.300, 0.300, 0.300, 1.0)

    # Layout Metrics (px)
    TOP_BAR_HEIGHT: float = 28.0
    RULER_HEIGHT: float = 34.0
    ROW_HEIGHT: float = 22.0
    SUB_ROW_HEIGHT: float = 20.0
    SPLITTER_WIDTH: float = 4.0
    RESIZE_GRIP_HEIGHT: float = 6.0
