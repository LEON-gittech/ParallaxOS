"""Pointer layers: one transparent, click-through window per screen that points at things."""

from __future__ import annotations

import sys
from collections.abc import Sequence

from PySide6.QtCore import (
    QEasingCurve,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    Qt,
    QTimer,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QPainter, QPen, QPolygonF, QScreen
from PySide6.QtWidgets import QWidget

from localdive.overlay import theme
from localdive.overlay.theme import (
    GHOST_FADE_MS,
    GHOST_LINGER_MS,
    LABEL_RADIUS,
    RING_RADIUS,
    Palette,
    font,
    motion_duration,
    rgba,
)

WDA_EXCLUDEFROMCAPTURE = 0x11
WDA_MONITOR = 0x01


class PointerLayer(QWidget):
    """Draws a pulsing ring, a highlight box, a label callout and a ghost cursor on one screen.

    Coordinates passed in are global screen coordinates. ``to_local`` maps them onto this
    window, which covers exactly one screen.
    """

    glide_finished = Signal()

    def __init__(
        self,
        screen: QScreen,
        palette: Palette | None = None,
        *,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._p = palette if palette is not None else Palette()
        geometry = screen.geometry()
        try:
            self._dpr = max(1.0, float(screen.devicePixelRatio()))
        except (AttributeError, TypeError):
            self._dpr = 1.0
        self._physical_geometry = QRect(
            geometry.x(),
            geometry.y(),
            round(geometry.width() * self._dpr),
            round(geometry.height() * self._dpr),
        )
        self._origin = self._physical_geometry.topLeft()
        self._screen_name = screen.name()
        if parent is None:
            self.setWindowFlags(
                Qt.WindowType.Tool
                | Qt.WindowType.FramelessWindowHint
                | Qt.WindowType.WindowStaysOnTopHint
                | Qt.WindowType.WindowTransparentForInput
            )
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            self.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow)
            self.setWindowTitle("localdive-pointer")
            self.setGeometry(geometry)
        else:
            # Embedded (screenshots, tests): transparent over the parent, clicks pass through.
            self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
            self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            self.setGeometry(QRect(geometry.topLeft(), geometry.size()))
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFont(font(theme.FONT_SMALL_PX, theme.FONT_WEIGHT))
        self._ring: QPoint | None = None
        self._label = ""
        self._box: QRect | None = None
        self._ghost: QPointF | None = None
        self._ghost_alpha = 0.0
        self._pulse_phase = 0.0
        self._pulse: QVariantAnimation | None = None
        self._glide: QVariantAnimation | None = None
        self._fade: QVariantAnimation | None = None
        self._linger = QTimer(self)
        self._linger.setSingleShot(True)
        self._linger.timeout.connect(self._fade_ghost)
        self._excluded = False
        self.visible_before_hide = False

    @property
    def screen_name(self) -> str:
        return self._screen_name

    @property
    def origin(self) -> QPoint:
        return QPoint(self._origin)

    @property
    def device_pixel_ratio(self) -> float:
        return self._dpr

    @property
    def physical_geometry(self) -> QRect:
        return QRect(self._physical_geometry)

    def to_local(self, x: int, y: int) -> QPoint:
        return QPoint(
            round((int(x) - self._origin.x()) / self._dpr),
            round((int(y) - self._origin.y()) / self._dpr),
        )

    def to_local_rect(self, box: tuple[int, int, int, int]) -> QRect:
        x1, y1, x2, y2 = box
        return QRect(self.to_local(x1, y1), self.to_local(x2, y2)).normalized()

    def contains(self, x: int, y: int) -> bool:
        return self._physical_geometry.contains(x, y)

    # ---------------------------------------------------------------- drawing commands

    def show_point(self, x: int, y: int, label: str = "") -> None:
        self._ring = self.to_local(x, y)
        self._label = label
        self._start_pulse()
        self.show()
        self.update()

    def show_box(self, box: tuple[int, int, int, int], label: str = "") -> None:
        self._box = self.to_local_rect(box)
        if label:
            self._label = label
        self.show()
        self.update()

    def glide_to(self, x: int, y: int, duration_ms: int) -> None:
        """Move the ghost cursor to a point over ``duration_ms``."""
        target = QPointF(self.to_local(x, y))
        start = self._ghost if self._ghost is not None else self._cursor_start()
        self._stop_anim("_glide")
        self._stop_anim("_fade")
        self._ghost_alpha = 1.0
        if duration_ms <= 0 or motion_duration() == 0:
            self._ghost = target
            self.update()
            self._linger_then_fade()
            self.glide_finished.emit()
            return
        self._ghost = start
        anim = QVariantAnimation(self)
        anim.setDuration(duration_ms)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.valueChanged.connect(lambda value: self._on_glide(start, target, float(value)))
        anim.finished.connect(self.glide_finished)
        anim.finished.connect(self._linger_then_fade)
        self._glide = anim
        self.show()
        anim.start()

    def clear(self) -> None:
        self._ring = None
        self._label = ""
        self._box = None
        self._ghost = None
        self._ghost_alpha = 0.0
        for name in ("_glide", "_fade"):
            self._stop_anim(name)
        self._stop_pulse()
        self._linger.stop()
        self.hide()
        self.update()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self.isWindow() and not self._excluded:
            # The native window only exists once shown, so this runs on first show.
            self._excluded = exclude_from_capture(self)

    # ---------------------------------------------------------------- internals

    def _cursor_start(self) -> QPointF:
        local = QPointF(self.mapFromGlobal(QCursor.pos()))
        return QPointF(
            min(max(local.x(), 0.0), float(self.width())),
            min(max(local.y(), 0.0), float(self.height())),
        )

    def _on_glide(self, start: QPointF, target: QPointF, progress: float) -> None:
        self._ghost = start + (target - start) * progress
        self.update()

    def _linger_then_fade(self) -> None:
        self._linger.start(GHOST_LINGER_MS)

    def _fade_ghost(self) -> None:
        self._stop_anim("_fade")
        anim = QVariantAnimation(self)
        anim.setStartValue(1.0)
        anim.setEndValue(0.0)
        anim.setDuration(GHOST_FADE_MS if motion_duration() else 0)
        anim.valueChanged.connect(lambda value: self._set_ghost_alpha(float(value)))
        anim.finished.connect(lambda: self._set_ghost_alpha(0.0))
        self._fade = anim
        anim.start()

    def _set_ghost_alpha(self, alpha: float) -> None:
        self._ghost_alpha = alpha
        self.update()

    def _start_pulse(self) -> None:
        self._stop_pulse()
        if motion_duration() == 0:
            self._pulse_phase = 0.0
            return
        anim = QVariantAnimation(self)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setDuration(theme.PULSE_MS)
        anim.setLoopCount(-1)
        anim.setEasingCurve(QEasingCurve.Type.InOutSine)
        anim.valueChanged.connect(self._on_pulse)
        self._pulse = anim
        anim.start()

    def _stop_pulse(self) -> None:
        if self._pulse is not None:
            self._pulse.stop()
            self._pulse.deleteLater()
            self._pulse = None
        self._pulse_phase = 0.0

    def _on_pulse(self, value: float) -> None:
        self._pulse_phase = float(value)
        self.update()

    def _stop_anim(self, name: str) -> None:
        anim = getattr(self, name)
        if anim is not None:
            anim.stop()
            anim.deleteLater()
            setattr(self, name, None)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        ring_color = self._p.ring
        if self._box is not None and not self._box.isEmpty():
            painter.setBrush(rgba(ring_color, 36))
            painter.setPen(QPen(ring_color, 2.0))
            painter.drawRoundedRect(QRectF(self._box), 8.0, 8.0)
        if self._ring is not None:
            radius = RING_RADIUS + 4.0 * self._pulse_phase
            painter.setBrush(rgba(ring_color, 44))
            painter.setPen(QPen(ring_color, 2.5))
            painter.drawEllipse(QPointF(self._ring), radius, radius)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(rgba(ring_color, int(110 * (1.0 - self._pulse_phase))), 1.0))
            halo = RING_RADIUS + 8.0 + 8.0 * self._pulse_phase
            painter.drawEllipse(QPointF(self._ring), halo, halo)
            if self._label:
                self._draw_callout(painter, self._ring)
        if self._ghost is not None and self._ghost_alpha > 0.0:
            painter.setOpacity(self._ghost_alpha)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QPen(QColor(20, 20, 24), 1.5))
            painter.setBrush(QColor(255, 255, 255))
            painter.drawPolygon(QPolygonF([self._ghost + offset for offset in _GHOST_ARROW]))
            painter.setOpacity(1.0)

    def _draw_callout(self, painter: QPainter, anchor: QPoint) -> None:
        metrics = painter.fontMetrics()
        margin = 8
        available = max(self.width() - 2 * margin, 1)
        label = self._label
        text_rect = metrics.boundingRect(label)
        if text_rect.width() + 20 > available:
            # The label does not fit even with the margins; elide it to the measured space.
            label = metrics.elidedText(label, Qt.TextElideMode.ElideRight, available - 20)
            text_rect = metrics.boundingRect(label)
        width = text_rect.width() + 20
        height = text_rect.height() + 12
        # Right of the anchor first, then left of it, always clamped inside the layer.
        x = anchor.x() + RING_RADIUS + 10
        if x + width > self.width() - margin:
            x = anchor.x() - RING_RADIUS - 10 - width
        if x + width > self.width() - margin:
            x = self.width() - margin - width
        if x < margin:
            x = margin
        y = anchor.y() - height - 8
        if y < 8:
            y = anchor.y() + RING_RADIUS + 8
        box = QRectF(x, y, width, height)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self._p.callout_bg)
        painter.drawRoundedRect(box, LABEL_RADIUS, LABEL_RADIUS)
        painter.setPen(self._p.text)
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, label)


_GHOST_ARROW = [
    QPointF(0, 0),
    QPointF(0, 16),
    QPointF(4.6, 12.6),
    QPointF(7.6, 19),
    QPointF(10.2, 17.8),
    QPointF(7.3, 11.6),
    QPointF(12.4, 11.6),
]


# ---------------------------------------------------------------- capture exclusion


def exclude_from_capture(widget: QWidget) -> bool:
    """Keep a window out of screen captures where the platform supports that.

    Windows: SetWindowDisplayAffinity. macOS: NSWindow sharingType through pyobjc. Linux has
    no such API; the overlay hides for the capture frame instead.
    """
    if sys.platform == "win32":
        return _exclude_windows(widget)
    if sys.platform == "darwin":
        return _exclude_macos(widget)
    return False


def _exclude_windows(widget: QWidget) -> bool:
    try:
        import ctypes

        set_affinity = ctypes.windll.user32.SetWindowDisplayAffinity
        set_affinity.restype = ctypes.c_int
        hwnd = ctypes.c_void_p(int(widget.winId()))
        for flag in (WDA_EXCLUDEFROMCAPTURE, WDA_MONITOR):
            if set_affinity(hwnd, flag):
                return True
    except Exception:
        return False
    return False


def _exclude_macos(widget: QWidget) -> bool:
    try:
        import objc
        from AppKit import NSWindowSharingNone

        view = objc.objc_object(c_void_p=int(widget.winId()))
        view.window().setSharingType_(NSWindowSharingNone)
        return True
    except Exception:
        return False


# ---------------------------------------------------------------- multi-screen routing


def screen_index(geometries: Sequence[QRect], x: int, y: int) -> int | None:
    """Index of the screen whose geometry contains a global point, or None."""
    for index, geometry in enumerate(geometries):
        if geometry.contains(x, y):
            return index
    return None


def glide_duration_ms(distance_px: float, speed_px_per_s: float) -> int:
    """How long a ghost cursor glide takes, clamped so short hops stay visible."""
    if speed_px_per_s <= 0:
        return 0
    return int(min(1500.0, max(80.0, distance_px / speed_px_per_s * 1000.0)))


class PointerOverlay:
    """Routes global points to the layer of the screen they fall on."""

    def __init__(
        self,
        *,
        cursor_speed: float = 1200.0,
        palette: Palette | None = None,
        screens: Sequence[QScreen] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        self.cursor_speed = cursor_speed
        self._palette = palette
        self._parent = parent
        self._layers: list[PointerLayer] = []
        self._hidden = False
        for screen in screens or ():
            self._layers.append(self._make_layer(screen))

    @property
    def layers(self) -> list[PointerLayer]:
        return list(self._layers)

    def sync_screens(self) -> None:
        """Create a layer for every screen that lacks one and drop layers without a screen."""
        wanted = list(QGuiApplication.screens())
        names = {screen.name() for screen in wanted}
        present = {layer.screen_name for layer in self._layers}
        for screen in wanted:
            if screen.name() not in present:
                self._layers.append(self._make_layer(screen))
        keep = []
        for layer in self._layers:
            if layer.screen_name in names:
                keep.append(layer)
            else:
                layer.clear()
                layer.deleteLater()
        self._layers = keep

    def _make_layer(self, screen: QScreen) -> PointerLayer:
        return PointerLayer(screen, self._palette, parent=self._parent)

    def layer_for(self, x: int, y: int) -> PointerLayer | None:
        for layer in self._layers:
            if layer.contains(x, y):
                return layer
        return None

    def show_point(self, x: int, y: int, label: str = "") -> PointerLayer | None:
        layer = self.layer_for(x, y)
        if layer is not None:
            for other in self._layers:
                if other is not layer:
                    other.clear()
            layer.show_point(x, y, label)
        return layer

    def show_box(self, box: tuple[int, int, int, int], label: str = "") -> PointerLayer | None:
        layer = self.layer_for((box[0] + box[2]) // 2, (box[1] + box[3]) // 2)
        if layer is not None:
            layer.show_box(box, label)
        return layer

    def glide_to(self, x: int, y: int) -> PointerLayer | None:
        """Glide the ghost cursor to a point at the configured speed."""
        layer = self.layer_for(x, y)
        if layer is None:
            return None
        start = layer.mapFromGlobal(QCursor.pos())
        distance = (QPointF(start) - QPointF(layer.to_local(x, y))).manhattanLength()
        layer.glide_to(x, y, glide_duration_ms(distance, self.cursor_speed))
        return layer

    def clear(self) -> None:
        for layer in self._layers:
            layer.clear()

    def hide(self) -> None:
        """Hide the pointer and discard its marks."""
        self.clear()

    def hide_for_capture(self, hidden: bool) -> None:
        """Linux fallback: hide the layers while a screenshot is taken, then restore them."""
        if hidden == self._hidden:
            return
        self._hidden = hidden
        for layer in self._layers:
            if hidden:
                layer.visible_before_hide = layer.isVisible()
                layer.hide()
            else:
                layer.setVisible(layer.visible_before_hide)

    @property
    def hidden_for_capture(self) -> bool:
        return self._hidden
