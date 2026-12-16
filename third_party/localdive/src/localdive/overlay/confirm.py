"""Inline and standalone confirmation controls for risky actions."""

from __future__ import annotations

import re

from PySide6.QtCore import QEventLoop, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QCursor, QGuiApplication, QPainter
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from localdive.overlay import theme
from localdive.overlay.theme import CARD_RADIUS, FONT_PX, Palette, font

DEFAULT_TIMEOUT = 15.0
TICK_MS = 100
MAX_PROMPT_WIDTH = 430

YES_WORDS = frozenset({"yes", "yeah", "yep", "sure", "allow", "ok", "okay", "y", "go", "ahead"})
NO_WORDS = frozenset({"no", "nope", "deny", "cancel", "n", "stop", "don't", "dont"})


def spoken_answer(text: str) -> bool | None:
    """Classify a short spoken confirmation."""
    for word in re.findall(r"[a-z']+", text.lower()):
        if word in YES_WORDS:
            return True
        if word in NO_WORDS:
            return False
    return None


def _color(color) -> str:
    return f"rgba({color.red()},{color.green()},{color.blue()},{color.alpha()})"


class InlineConfirm(QWidget):
    """A keyboard-accessible confirmation embedded in the reply card."""

    answered = Signal(str, str)

    def __init__(
        self,
        response_id: str,
        prompt: str,
        options: list[str],
        *,
        palette: Palette | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.response_id = response_id
        self.prompt = prompt
        self.options = options or ["Allow", "Deny"]
        self.buttons: list[QPushButton] = []
        self.resolved = False
        self._p = palette or Palette.system()
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("Confirmation request")

        label = QLabel(prompt, self)
        label.setObjectName("confirmPrompt")
        label.setWordWrap(True)
        label.setMaximumWidth(MAX_PROMPT_WIDTH)
        label.setAccessibleName("Confirmation prompt")

        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.setSpacing(8)
        for index, option in enumerate(self.options):
            button = QPushButton(option, self)
            button.setObjectName("confirmPrimary" if index == 0 else "confirmSecondary")
            button.setAccessibleName(option)
            button.clicked.connect(lambda checked=False, value=option: self.choose(value))
            self.buttons.append(button)
            buttons.addWidget(button)
        buttons.addStretch(1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(9)
        layout.addWidget(label)
        layout.addLayout(buttons)
        self._apply_styles()

    def choose(self, choice: str) -> None:
        if self.resolved:
            return
        self.resolved = True
        self.answered.emit(self.response_id, choice)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.choose(self.options[0])
            return
        if event.key() == Qt.Key.Key_Escape:
            self.choose(self.options[-1])
            return
        super().keyPressEvent(event)

    def _apply_styles(self) -> None:
        p = self._p
        self.setStyleSheet(
            f"""
            QLabel#confirmPrompt {{ color: {_color(p.text)}; background: transparent; }}
            QPushButton {{
                border: 1px solid {_color(p.border_strong)};
                border-radius: {theme.CONTROL_RADIUS}px;
                padding: 6px 14px;
                color: {_color(p.text)};
                background: {_color(p.control)};
            }}
            QPushButton:hover {{ background: {_color(p.control_hover)}; }}
            QPushButton:focus {{ border-color: {_color(p.accent)}; }}
            QPushButton#confirmPrimary {{
                color: {_color(p.control_text)};
                background: {_color(p.control_active)};
                border-color: transparent;
                font-weight: 600;
            }}
            """
        )


class ConfirmCard(QWidget):
    """Standalone fallback. Enter allows, Escape denies, and timeout denies."""

    finished = Signal(bool)

    def __init__(
        self,
        prompt: str,
        *,
        timeout: float = DEFAULT_TIMEOUT,
        palette: Palette | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._p = palette or Palette.system()
        self.prompt = prompt
        self.timeout = timeout
        self.result: bool | None = None
        self.resolved = False
        self._remaining = timeout
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow)
        self.setWindowTitle("localdive-confirm")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFont(font(FONT_PX))

        self._inline = InlineConfirm(
            "standalone", prompt, ["Allow", "Deny"], palette=self._p, parent=self
        )
        self._inline.answered.connect(self._answered)
        self._allow, self._deny = self._inline.buttons
        self._label = self._inline.findChild(QLabel, "confirmPrompt")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 24)
        layout.addWidget(self._inline)
        self._timer = QTimer(self)
        self._timer.setInterval(TICK_MS)
        self._timer.timeout.connect(self._tick)
        self.adjustSize()

    @property
    def remaining(self) -> float:
        return self._remaining

    def show_card(self) -> None:
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        self.adjustSize()
        if screen is not None:
            geometry = screen.availableGeometry()
            self.move(
                geometry.x() + (geometry.width() - self.width()) // 2,
                geometry.y() + (geometry.height() - self.height()) // 3,
            )
        self.show()
        self.raise_()
        self.activateWindow()
        self.setFocus()
        if self.timeout > 0:
            self._timer.start()

    def allow(self) -> None:
        self._finish(True)

    def deny(self) -> None:
        self._finish(False)

    def answer(self, text: str) -> bool:
        verdict = spoken_answer(text)
        if verdict is None:
            return False
        self._finish(verdict)
        return True

    def _answered(self, response_id: str, choice: str) -> None:
        self._finish(choice == self._inline.options[0])

    def _finish(self, result: bool) -> None:
        if self.resolved:
            return
        self.resolved = True
        self.result = result
        self._timer.stop()
        self.hide()
        self.finished.emit(result)

    def _tick(self) -> None:
        self._remaining = max(0.0, self._remaining - TICK_MS / 1000.0)
        self.update()
        if self._remaining <= 0:
            self.deny()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.allow()
        elif event.key() == Qt.Key.Key_Escape:
            self.deny()
        elif event.text() and self.answer(event.text()):
            return
        else:
            super().keyPressEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802
        if not self.resolved:
            self.deny()
        super().closeEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        body = QRect(10, 10, self.width() - 20, self.height() - 20)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        theme.draw_shadow(painter, body, CARD_RADIUS, self._p.shadow)
        theme.draw_glass(painter, body, CARD_RADIUS, self._p.panel, self._p.border)
        if self.timeout > 0:
            ratio = max(0.0, min(1.0, self._remaining / self.timeout))
            bar = QRectF(body.left() + 8.0, body.bottom() - 5.0, (body.width() - 16.0) * ratio, 3.0)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(self._p.accent if ratio > 0.25 else self._p.error)
            painter.drawRoundedRect(bar, 1.5, 1.5)


def ask_confirm(
    prompt: str, *, timeout: float = DEFAULT_TIMEOUT, parent: QWidget | None = None
) -> bool:
    """Show a standalone confirmation and block its GUI thread until resolved."""
    card = ConfirmCard(prompt, timeout=timeout, parent=parent)
    outcome: list[bool] = []
    card.finished.connect(outcome.append)
    card.show_card()
    if not card.resolved:
        loop = QEventLoop()
        card.finished.connect(loop.quit)
        loop.exec()
    card.deleteLater()
    return bool(outcome and outcome[0])
