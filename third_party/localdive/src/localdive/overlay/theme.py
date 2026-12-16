"""Visual tokens and system preferences for the duplex overlay."""

from __future__ import annotations

import functools
import sys
from enum import Enum

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QGuiApplication, QPainter, QPalette, QPen

TRANSITION_MS = 180
PULSE_MS = 1200

PILL_HEIGHT = 64
PILL_RADIUS = 28
CARD_RADIUS = 22
CONTROL_RADIUS = 16
LABEL_RADIUS = 10
PANEL_MARGIN = 10
DOT_SIZE = 8
FONT_PX = 13
FONT_SMALL_PX = 11
FONT_WEIGHT = QFont.Weight.Medium
SHADOW_PASSES = 5

RING_RADIUS = 18
GHOST_FADE_MS = 220
GHOST_LINGER_MS = 420


class Status(str, Enum):
    IDLE = "idle"
    LISTENING = "listening"
    THINKING = "thinking"
    ACTING = "acting"
    SPEAKING = "speaking"
    ERROR = "error"


class Palette:
    """Semantic colours for one system appearance."""

    def __init__(self, is_dark: bool = True) -> None:
        self.is_dark = is_dark
        if is_dark:
            self.panel = QColor(20, 23, 29, 238)
            self.panel_opaque = QColor("#14171D")
            self.panel_alt = QColor(29, 33, 41, 246)
            self.border = QColor(255, 255, 255, 34)
            self.border_strong = QColor(255, 255, 255, 62)
            self.text = QColor("#F4F6F9")
            self.text_dim = QColor("#B3BAC5")
            self.control = QColor(255, 255, 255, 18)
            self.control_hover = QColor(255, 255, 255, 30)
            self.control_active = QColor("#DCE7FA")
            self.control_text = QColor("#14233A")
            self.field = QColor(8, 10, 14, 105)
            self.shadow = QColor(3, 5, 9, 48)
            self.callout_bg = QColor(20, 23, 29, 244)
        else:
            self.panel = QColor(250, 251, 253, 242)
            self.panel_opaque = QColor("#FAFBFD")
            self.panel_alt = QColor(242, 245, 249, 248)
            self.border = QColor(25, 32, 43, 35)
            self.border_strong = QColor(25, 32, 43, 58)
            self.text = QColor("#171A1F")
            self.text_dim = QColor("#555E6B")
            self.control = QColor(23, 34, 51, 15)
            self.control_hover = QColor(23, 34, 51, 26)
            self.control_active = QColor("#1D4F91")
            self.control_text = QColor("#F6F8FC")
            self.field = QColor(255, 255, 255, 210)
            self.shadow = QColor(48, 61, 82, 35)
            self.callout_bg = QColor(250, 251, 253, 248)

        self.accent = QColor("#4D8DFF") if is_dark else QColor("#1D5FBF")
        self.idle = QColor("#87919F") if is_dark else QColor("#687384")
        self.listening = QColor("#42C68A") if is_dark else QColor("#18794E")
        self.thinking = QColor("#72A7FF") if is_dark else QColor("#245EA8")
        self.acting = QColor("#F0AC4D") if is_dark else QColor("#9A5B00")
        self.speaking = QColor("#BD91FF") if is_dark else QColor("#7046A8")
        self.error = QColor("#FF7770") if is_dark else QColor("#B42318")
        self.danger = QColor("#A52A24") if is_dark else QColor("#A42620")
        self.danger_text = QColor("#FFFFFF")
        self.ring = QColor("#F0AC4D") if is_dark else QColor("#9A5B00")

    @classmethod
    def for_mode(cls, mode: str) -> Palette:
        return cls(is_dark=mode.lower() == "dark")

    @classmethod
    def system(cls) -> Palette:
        app = QGuiApplication.instance()
        if app is None:
            return cls(True)
        try:
            scheme = app.styleHints().colorScheme()
            if scheme == Qt.ColorScheme.Light:
                return cls(False)
            if scheme == Qt.ColorScheme.Dark:
                return cls(True)
        except (AttributeError, RuntimeError):
            pass
        return cls(app.palette().color(QPalette.ColorRole.Window).lightness() < 128)

    def for_status(self, status: Status) -> QColor:
        return {
            Status.IDLE: self.idle,
            Status.LISTENING: self.listening,
            Status.THINKING: self.thinking,
            Status.ACTING: self.acting,
            Status.SPEAKING: self.speaking,
            Status.ERROR: self.error,
        }[status]


def _font_stack() -> list[str]:
    system = QFontDatabase.systemFont(QFontDatabase.SystemFont.GeneralFont).family()
    return [
        system,
        "SF Pro Text",
        "Segoe UI Variable",
        "Segoe UI",
        "Helvetica Neue",
        "Cantarell",
        "Noto Sans",
        "DejaVu Sans",
    ]


@functools.lru_cache(maxsize=16)
def font(pixel_size: int = FONT_PX, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    """Return the platform UI font at an explicit pixel size."""
    result = QFont()
    result.setFamilies(_font_stack())
    result.setPixelSize(pixel_size)
    result.setWeight(weight)
    return result


def rgba(color: QColor, alpha: int) -> QColor:
    result = QColor(color)
    result.setAlpha(alpha)
    return result


_reduced: bool | None = None
_os_reduced: bool | None = None


def set_reduced_motion(value: bool | None) -> None:
    global _reduced
    _reduced = value


def reduced_motion() -> bool:
    global _os_reduced
    if _reduced is not None:
        return _reduced
    if _os_reduced is None:
        _os_reduced = _os_prefers_reduced_motion()
    return _os_reduced


def motion_duration() -> int:
    return 0 if reduced_motion() else TRANSITION_MS


def _os_prefers_reduced_motion() -> bool:
    if sys.platform == "darwin":
        try:
            from AppKit import NSWorkspace

            return bool(NSWorkspace.sharedWorkspace().accessibilityDisplayShouldReduceMotion())
        except Exception:
            return False
    if sys.platform == "win32":
        try:
            import ctypes

            enabled = ctypes.c_int(1)
            get_client_area_animation = 0x1042
            if not ctypes.windll.user32.SystemParametersInfoW(
                get_client_area_animation, 0, ctypes.byref(enabled), 0
            ):
                return False
            return not enabled.value
        except Exception:
            return False
    return False


def draw_shadow(painter: QPainter, body: QRect, radius: int, color: QColor) -> None:
    """Paint a compact stack of tinted shadow passes."""
    painter.setPen(Qt.PenStyle.NoPen)
    for step in range(SHADOW_PASSES, 0, -1):
        grow = step * 2
        shadow = QColor(color)
        shadow.setAlpha(max(3, color.alpha() // (step + 1)))
        painter.setBrush(shadow)
        painter.drawRoundedRect(
            body.adjusted(-grow, -grow + 4, grow, grow + 7),
            radius + grow,
            radius + grow,
        )


def draw_glass(painter: QPainter, body: QRect, radius: int, bg: QColor, border: QColor) -> None:
    painter.setBrush(bg)
    painter.setPen(QPen(border, 1.0))
    painter.drawRoundedRect(body.adjusted(0, 0, -1, -1), radius, radius)
    highlight = QColor(255, 255, 255, 22 if bg.lightness() < 128 else 95)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(highlight, 1.0))
    painter.drawRoundedRect(body.adjusted(1, 1, -2, -2), radius - 1, radius - 1)


def placeholder_color(widget, color: QColor) -> None:
    palette = widget.palette()
    palette.setColor(QPalette.ColorRole.PlaceholderText, color)
    widget.setPalette(palette)
