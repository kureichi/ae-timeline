"""Operators package for AE Timeline."""

from __future__ import annotations

from . import timeline_modal


def register() -> None:
    timeline_modal.register()


def unregister() -> None:
    timeline_modal.unregister()
