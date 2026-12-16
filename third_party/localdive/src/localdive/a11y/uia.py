"""Windows accessibility elements from UI Automation."""

from __future__ import annotations

import ctypes
import time
from collections.abc import Callable
from pathlib import PureWindowsPath
from typing import Any

from localdive.a11y.base import (
    UIA_ROLES,
    TraversalBudget,
    clean_name,
    keep_element,
    map_box,
    normalize_role,
)
from localdive.a11y.types import Element, Snapshot

_CHECKED_ROLES = {"checkbox", "radio", "switch"}
_VALUE_ROLES = {"combobox", "slider", "textbox"}
_CACHE_PROPERTIES = (
    "UIA_NamePropertyId",
    "UIA_ControlTypePropertyId",
    "UIA_LocalizedControlTypePropertyId",
    "UIA_BoundingRectanglePropertyId",
    "UIA_IsEnabledPropertyId",
    "UIA_HasKeyboardFocusPropertyId",
    "UIA_IsOffscreenPropertyId",
)
_CACHE_PATTERNS = (
    "UIA_ValuePatternId",
    "UIA_TogglePatternId",
    "UIA_SelectionItemPatternId",
)


def _load_uia() -> tuple[Any, Any]:
    from comtypes import client

    definitions = client.GetModule("UIAutomationCore.dll")
    automation = client.CreateObject("CUIAutomation", interface=definitions.IUIAutomation)
    return automation, definitions


def _load_user32() -> Any:
    user32 = ctypes.windll.user32
    user32.GetForegroundWindow.restype = ctypes.c_void_p
    return user32


class UiaSource:
    """Read the foreground window's cached UI Automation control view."""

    def __init__(
        self,
        automation: Any | None = None,
        definitions: Any | None = None,
        user32: Any | None = None,
        *,
        origin: tuple[int, int] = (0, 0),
        scale: float = 1.0,
        clock: Callable[[], float] | None = None,
    ) -> None:
        if automation is None or definitions is None:
            automation, definitions = _load_uia()
        self._automation = automation
        self._definitions = definitions
        self._user32 = _load_user32() if user32 is None else user32
        self._origin = origin
        self._scale = scale
        self._clock = clock or time.monotonic

    def snapshot(self, max_elements: int = 200, timeout_s: float = 1.5) -> Snapshot:
        try:
            hwnd = self._user32.GetForegroundWindow()
            if not hwnd:
                return Snapshot(
                    app="", window="", elements=(), source="uia", note="no foreground window"
                )
            cache = self._cache_request()
            root = self._automation.ElementFromHandleBuildCache(hwnd, cache)
            window_name = clean_name(root.CachedName)
            app_name = self._app_name(hwnd)
            budget = TraversalBudget(max_elements, timeout_s, self._clock)
            elements, note = self._walk(root, cache, budget)
        except Exception as exc:
            return Snapshot(
                app="",
                window="",
                elements=(),
                source="uia",
                note=f"UI Automation snapshot failed: {exc}",
            )
        if not elements and not note:
            note = "no actionable elements"
        return Snapshot(
            app=app_name,
            window=window_name,
            elements=tuple(elements),
            source="uia",
            note=note,
        )

    def _cache_request(self) -> Any:
        cache = self._automation.CreateCacheRequest()
        for name in _CACHE_PROPERTIES:
            cache.AddProperty(getattr(self._definitions, name))
        for name in _CACHE_PATTERNS:
            cache.AddPattern(getattr(self._definitions, name))
        return cache

    def _walk(self, root: Any, cache: Any, budget: TraversalBudget) -> tuple[list[Element], str]:
        elements: list[Element] = []
        stack = [root]
        partial = False
        while stack:
            node = stack.pop()
            if not budget.visit():
                break
            try:
                children = self._children(node, cache)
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

    def _children(self, node: Any, cache: Any) -> list[Any]:
        result = node.FindAllBuildCache(
            self._definitions.TreeScope_Children,
            self._automation.ControlViewCondition,
            cache,
        )
        return [result.GetElement(index) for index in range(result.Length)]

    def _element(self, node: Any, element_id: int) -> Element | None:
        role = normalize_role(
            node.CachedControlType,
            UIA_ROLES,
            getattr(node, "CachedLocalizedControlType", None),
        )
        enabled = bool(node.CachedIsEnabled)
        focused = bool(node.CachedHasKeyboardFocus)
        rectangle = node.CachedBoundingRectangle
        box = map_box(
            (
                rectangle.left,
                rectangle.top,
                rectangle.right - rectangle.left,
                rectangle.bottom - rectangle.top,
            ),
            self._origin,
            self._scale,
        )
        if not keep_element(
            role,
            box,
            enabled=enabled,
            focused=focused,
            offscreen=bool(node.CachedIsOffscreen),
        ):
            return None
        return Element(
            id=element_id,
            role=role,
            name=clean_name(node.CachedName),
            value=self._value(node, role),
            box=box,
            enabled=enabled,
            focused=focused,
            checked=self._checked(node, role),
        )

    def _pattern(self, node: Any, name: str) -> Any | None:
        try:
            return node.GetCachedPattern(getattr(self._definitions, name))
        except Exception:
            return None

    def _value(self, node: Any, role: str) -> str | None:
        if role not in _VALUE_ROLES:
            return None
        pattern = self._pattern(node, "UIA_ValuePatternId")
        if pattern is None:
            return None
        value = getattr(pattern, "CachedValue", None)
        return None if value is None else str(value)

    def _checked(self, node: Any, role: str) -> bool | None:
        if role not in _CHECKED_ROLES:
            return None
        toggle = self._pattern(node, "UIA_TogglePatternId")
        if toggle is not None:
            state = getattr(toggle, "CachedToggleState", None)
            if state in {0, 1}:
                return bool(state)
        selection = self._pattern(node, "UIA_SelectionItemPatternId")
        if selection is not None:
            selected = getattr(selection, "CachedIsSelected", None)
            if selected is not None:
                return bool(selected)
        return None

    def _app_name(self, hwnd: int) -> str:
        try:
            buffer = ctypes.create_unicode_buffer(1024)
            length = self._user32.GetWindowModuleFileNameW(hwnd, buffer, len(buffer))
        except Exception:
            return ""
        return PureWindowsPath(buffer.value).stem if length else ""
