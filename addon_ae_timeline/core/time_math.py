"""Core time and frame coordinate conversion utilities."""

from __future__ import annotations

import math


def frame_to_x(frame: float, track_left_x: float, scroll_x: float, pixels_per_frame: float) -> float:
    """Convert a timeline frame number to screen X coordinate (pixels)."""
    return track_left_x + (frame * pixels_per_frame) - scroll_x


def x_to_frame(x: float, track_left_x: float, scroll_x: float, pixels_per_frame: float) -> float:
    """Convert a screen X coordinate (pixels) to a floating-point frame number."""
    if pixels_per_frame <= 0.0:
        return 0.0
    return (x - track_left_x + scroll_x) / pixels_per_frame


def compute_ruler_step(pixels_per_frame: float, min_major_px: float = 70.0) -> tuple[int, int]:
    """Return (major_step_frames, minor_subdivisions) for clean AE-style ruler ticks."""
    if pixels_per_frame <= 0.0:
        return 10, 5

    raw_step = min_major_px / pixels_per_frame
    nice_steps = (1, 2, 5, 10, 15, 20, 25, 30, 50, 60, 100, 120, 250, 500, 1000)
    major = nice_steps[-1]
    for candidate in nice_steps:
        if candidate >= raw_step:
            major = candidate
            break

    if major == 1:
        subdivisions = 1
    elif major in (2, 4, 6, 12):
        subdivisions = 2
    elif major in (5, 10, 15, 25, 50, 100, 250, 500, 1000):
        subdivisions = 5
    else:
        subdivisions = 4

    return major, subdivisions


def format_timecode(frame: int, fps: float = 24.0) -> str:
    """Format a frame index into AE-style SMPTE-like timecode (HH:MM:SS:FF)."""
    fps_int = max(1, int(round(fps)))
    sign = "-" if frame < 0 else ""
    total_frames = abs(int(frame))
    ff = total_frames % fps_int
    total_seconds = total_frames // fps_int
    ss = total_seconds % 60
    total_minutes = total_seconds // 60
    mm = total_minutes % 60
    hh = total_minutes // 60
    return f"{sign}{hh:02d}:{mm:02d}:{ss:02d}:{ff:02d}"


def clamp(value: float, min_val: float, max_val: float) -> float:
    """Clamp value between min_val and max_val."""
    return max(min_val, min(max_val, value))


def visible_frame_range(
    track_left_x: float,
    track_width: float,
    scroll_x: float,
    pixels_per_frame: float,
) -> tuple[int, int]:
    """Compute inclusive (start_frame, end_frame) visible in the track viewport."""
    start = math.floor(x_to_frame(track_left_x, track_left_x, scroll_x, pixels_per_frame))
    end = math.ceil(x_to_frame(track_left_x + track_width, track_left_x, scroll_x, pixels_per_frame))
    return start, end


def playhead_frames(current: int, play_start: int | None, is_playing: bool) -> tuple[int, int | None]:
    """Return ``(cti_frame, preview_frame)`` for the blue CTI and the red playback line.

    While playing, the CTI stays where playback started and only the preview line advances.
    """
    if is_playing and play_start is not None:
        return play_start, current
    return current, None
