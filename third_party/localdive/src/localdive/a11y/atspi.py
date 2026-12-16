"""Linux accessibility elements from AT-SPI."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from localdive.a11y.base import (
    ATSPI_ROLES,
    TraversalBudget,
    clean_name,
    keep_element,
    map_box,
    normalize_role,
)
from localdive.a11y.types import Element, Snapshot

_CHECKED_ROLES = {"checkbox", "radio", "switch"}
_VALUE_ROLES = {"combobox", "slider", "textbox"}


def _load_atspi() -> Any:
    import gi

    gi.require_version("Atspi", "2.0")
    from gi.repository import Atspi

    return Atspi


class AtspiSource:
    """Read the active window's AT-SPI tree with PyGObject."""

    def __init__(
        self,
        atspi: Any | None = None,
        desktop: Any | None = None,
        *,
        origin: tuple[int, int] = (0, 0),
        scale: float = 1.0,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self._atspi = _load_atspi() if atspi is None else atspi
        self._desktop = desktop
        self._origin = origin
        self._scale = scale
        self._clock = clock or time.monotonic

    def snapshot(self, max_elements: int = 200, timeout_s: float = 1.5) -> Snapshot:
        budget = TraversalBudget(max_elements, timeout_s, self._clock)
        try:
            desktop = self._desktop
            if desktop is None:
                desktop = self._atspi.get_desktop(0)
            active = self._active_window(desktop, budget)
            if active is None:
                return Snapshot(
                    app="",
                    window="",
                    elements=(),
                    source="atspi",
                    note=budget.note or "no active accessible window",
                )
            app, window = active
            app_name = clean_name(app.get_name())
            window_name = clean_name(window.get_name())
            elements, note = self._walk(window, budget)
        except Exception as exc:
            return Snapshot(
                app="",
                window="",
                elements=(),
                source="atspi",
                note=f"AT-SPI snapshot failed: {exc}",
            )
        if not elements and not note:
            note = "no actionable elements"
        return Snapshot(
            app=app_name,
            window=window_name,
            elements=tuple(elements),
            source="atspi",
            note=note,
        )

    def _active_window(self, desktop: Any, budget: TraversalBudget) -> tuple[Any, Any] | None:
        active_state = self._atspi.StateType.ACTIVE
        for app_index in range(desktop.get_child_count()):
            if self._clock() >= budget.deadline:
                budget.note = "snapshot timed out"
                return None
            app = desktop.get_child_at_index(app_index)
            for window_index in range(app.get_child_count()):
                window = app.get_child_at_index(window_index)
                if window.get_state_set().contains(active_state):
                    return app, window
        return None

    def _walk(self, window: Any, budget: TraversalBudget) -> tuple[list[Element], str]:
        elements: list[Element] = []
        stack = [window]
        partial = False
        while stack:
            node = stack.pop()
            if not budget.visit():
                break
            try:
                children = [
                    node.get_child_at_index(index) for index in range(node.get_child_count())
                ]
            except Exception:
                children = []
                partial = True
            stack.extend(reversed(children))
            try:
                element = self._element(node, len(elements))
            except Exception:
                partial = True
                continue
            if element is not None:
                elements.append(element)
        note = budget.note or ("some accessibility nodes could not be read" if partial else "")
        return elements, note

    def _element(self, node: Any, element_id: int) -> Element | None:
        role = normalize_role(node.get_role_name(), ATSPI_ROLES)
        states = node.get_state_set()
        enabled = self._has_state(states, "ENABLED")
        focused = self._has_state(states, "FOCUSED")
        extents = node.get_extents(self._atspi.CoordType.SCREEN)
        box = map_box(
            (extents.x, extents.y, extents.width, extents.height),
            self._origin,
            self._scale,
        )
        if not keep_element(
            role,
            box,
            enabled=enabled,
            focused=focused,
            showing=self._has_state(states, "SHOWING"),
            visible=self._has_state(states, "VISIBLE"),
        ):
            return None
        checked = self._has_state(states, "CHECKED") if role in _CHECKED_ROLES else None
        return Element(
            id=element_id,
            role=role,
            name=clean_name(node.get_name()),
            value=self._value(node, role),
            box=box,
            enabled=enabled,
            focused=focused,
            checked=checked,
        )

    def _has_state(self, states: Any, name: str) -> bool:
        state = getattr(self._atspi.StateType, name)
        return bool(states.contains(state))

    @staticmethod
    def _value(node: Any, role: str) -> str | None:
        if role not in _VALUE_ROLES:
            return None
        if role in {"combobox", "textbox"}:
            try:
                text = node.get_text_iface()
                if text is not None:
                    return str(text.get_text(0, text.get_character_count()))
            except Exception:
                pass
        try:
            value = node.get_value_iface()
            if value is not None:
                return str(value.get_current_value())
        except Exception:
            pass
        return None
