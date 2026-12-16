"""Foreground-window accessibility sources."""

from __future__ import annotations

import sys

from localdive.a11y.base import NullSource
from localdive.a11y.types import Element, ElementSource, Snapshot

__all__ = ["Element", "ElementSource", "NullSource", "Snapshot", "make_source"]


def make_source() -> ElementSource:
    """Create the platform source, or explain a missing optional backend."""
    try:
        if sys.platform == "win32":
            from localdive.a11y.uia import UiaSource

            return UiaSource()
        if sys.platform == "darwin":
            from localdive.a11y.ax import AxSource

            return AxSource()
        if sys.platform.startswith("linux"):
            from localdive.a11y.atspi import AtspiSource

            return AtspiSource()
    except (ImportError, ValueError) as exc:
        return NullSource(f"Accessibility backend is unavailable: {exc}")
    return NullSource(f"No accessibility backend is available for {sys.platform}")
