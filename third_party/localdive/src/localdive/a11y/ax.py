"""macOS accessibility elements from ApplicationServices."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from localdive.a11y.base import (
    AX_ROLES,
    TraversalBudget,
    clean_name,
    keep_element,
    map_box,
    normalize_role,
)
from localdive.a11y.types import Element, Snapshot

_CHECKED_ROLES = {"checkbox", "radio", "switch"}
_VALUE_ROLES = {"combobox", "slider", "textbox"}
_PERMISSION_NOTE = (
    "Accessibility permission is required. Enable localdive in "
    "System Settings > Privacy & Security > Accessibility."
)


def _load_ax() -> tuple[Any, Any]:
    from AppKit import NSWorkspace
    from ApplicationServices import (  # type: ignore[attr-defined]
        AXIsProcessTrusted,
        AXUIElementCopyAttributeValue,
        AXUIElementCreateApplication,
        AXValueGetValue,
        kAXValueTypeCGPoint,
        kAXValueTypeCGSize,
    )

    services = {
        "AXIsProcessTrusted": AXIsProcessTrusted,
        "AXUIElementCopyAttributeValue": AXUIElementCopyAttributeValue,
        "AXUIElementCreateApplication": AXUIElementCreateApplication,
        "AXValueGetValue": AXValueGetValue,
        "kAXValueTypeCGPoint": kAXValueTypeCGPoint,
        "kAXValueTypeCGSize": kAXValueTypeCGSize,
    }
    return NSWorkspace, services


class AxSource:
    """Read the frontmost application's focused accessibility window."""

    def __init__(
        self,
        workspace: Any | None = None,
        services: Any | None = None,
        *,
        origin: tuple[int, int] = (0, 0),
        scale: float = 1.0,
        clock: Callable[[], float] | None = None,
    ) -> None:
        if workspace is None or services is None:
            workspace, services = _load_ax()
        self._workspace = workspace
        self._services = services
        self._origin = origin
        self._scale = scale
        self._clock = clock or time.monotonic

    def snapshot(self, max_elements: int = 200, timeout_s: float = 1.5) -> Snapshot:
        try:
            if not self._call("AXIsProcessTrusted"):
                return Snapshot(
                    app="", window="", elements=(), source="none", note=_PERMISSION_NOTE
                )
            application = self._workspace.sharedWorkspace().frontmostApplication()
            if application is None:
                return Snapshot(
                    app="", window="", elements=(), source="ax", note="no frontmost application"
                )
            app_name = clean_name(application.localizedName())
            ax_application = self._call(
                "AXUIElementCreateApplication", application.processIdentifier()
            )
            window = self._attribute(ax_application, "AXFocusedWindow")
            if window is None:
                return Snapshot(
                    app=app_name,
                    window="",
                    elements=(),
                    source="ax",
                    note="no focused accessibility window",
                )
            window_name = clean_name(self._attribute(window, "AXTitle"))
            budget = TraversalBudget(max_elements, timeout_s, self._clock)
            elements, note = self._walk(window, budget)
        except Exception as exc:
            return Snapshot(
                app="",
                window="",
                elements=(),
                source="ax",
                note=f"Accessibility snapshot failed: {exc}",
            )
        if not elements and not note:
            note = "no actionable elements"
        return Snapshot(
            app=app_name,
            window=window_name,
            elements=tuple(elements),
            source="ax",
            note=note,
        )

    def _call(self, name: str, *args: Any) -> Any:
        if isinstance(self._services, dict):
            return self._services[name](*args)
        return getattr(self._services, name)(*args)

    def _attribute(self, element: Any, name: str) -> Any:
        error, value = self._call("AXUIElementCopyAttributeValue", element, name, None)
        return value if error == 0 else None

    def _walk(self, window: Any, budget: TraversalBudget) -> tuple[list[Element], str]:
        elements: list[Element] = []
        stack = [window]
        partial = False
        while stack:
            node = stack.pop()
            if not budget.visit():
                break
            children = self._attribute(node, "AXChildren") or []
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
        role = normalize_role(
            self._attribute(node, "AXRole"),
            AX_ROLES,
            self._attribute(node, "AXSubrole"),
        )
        enabled = bool(self._attribute(node, "AXEnabled"))
        focused = bool(self._attribute(node, "AXFocused"))
        position = self._value_ref(self._attribute(node, "AXPosition"), "kAXValueTypeCGPoint")
        size = self._value_ref(self._attribute(node, "AXSize"), "kAXValueTypeCGSize")
        if position is None or size is None:
            return None
        box = map_box((*position, *size), self._origin, self._scale)
        visible = self._attribute(node, "AXVisible")
        if not keep_element(
            role,
            box,
            enabled=enabled,
            focused=focused,
            offscreen=bool(self._attribute(node, "AXHidden")),
            visible=True if visible is None else bool(visible),
        ):
            return None
        name = clean_name(self._attribute(node, "AXTitle"))
        if not name:
            name = clean_name(self._attribute(node, "AXDescription"))
        raw_value = self._attribute(node, "AXValue")
        value = str(raw_value) if role in _VALUE_ROLES and raw_value is not None else None
        checked = self._checked(raw_value) if role in _CHECKED_ROLES else None
        return Element(
            id=element_id,
            role=role,
            name=name,
            value=value,
            box=box,
            enabled=enabled,
            focused=focused,
            checked=checked,
        )

    def _value_ref(self, value: Any, value_type: str) -> tuple[float, float] | None:
        if value is None:
            return None
        if not isinstance(value, tuple | list):
            result = self._call("AXValueGetValue", value, self._constant(value_type), None)
            if not isinstance(result, tuple) or len(result) != 2 or not result[0]:
                return None
            value = result[1]
        first = getattr(value, "x", None)
        if first is not None:
            return float(first), float(value.y)
        first = getattr(value, "width", None)
        if first is not None:
            return float(first), float(value.height)
        return float(value[0]), float(value[1])

    def _constant(self, name: str) -> Any:
        if isinstance(self._services, dict):
            return self._services[name]
        return getattr(self._services, name)

    @staticmethod
    def _checked(value: Any) -> bool | None:
        if value is None or value == 2:
            return None
        if isinstance(value, str):
            normalized = value.strip().lower()
            if normalized in {"0", "false", "off", "no"}:
                return False
            if normalized in {"1", "true", "on", "yes"}:
                return True
            return None
        return bool(value)
