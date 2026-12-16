"""Shared normalization, filtering, and traversal limits."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from localdive.a11y.types import Snapshot

ATSPI_ROLES: dict[Any, str] = {
    "button": "button",
    "pushbutton": "button",
    "togglebutton": "switch",
    "switch": "switch",
    "hyperlink": "link",
    "link": "link",
    "menuitem": "menuitem",
    "checkmenuitem": "checkbox",
    "radiomenuitem": "radio",
    "pagetab": "tab",
    "tab": "tab",
    "checkbox": "checkbox",
    "radiobutton": "radio",
    "radio": "radio",
    "entry": "textbox",
    "text": "textbox",
    "passwordtext": "textbox",
    "combobox": "combobox",
    "listitem": "listitem",
    "treeitem": "treeitem",
    "slider": "slider",
    "scrollbar": "slider",
    "spinbutton": "slider",
}

UIA_ROLES: dict[Any, str] = {
    50000: "button",
    50002: "checkbox",
    50003: "combobox",
    50004: "textbox",
    50005: "link",
    50007: "listitem",
    50011: "menuitem",
    50013: "radio",
    50014: "slider",
    50015: "slider",
    50016: "textbox",
    50019: "tab",
    50024: "treeitem",
    "button": "button",
    "controltypebutton": "button",
    "checkbox": "checkbox",
    "controltypecheckbox": "checkbox",
    "combobox": "combobox",
    "controltypecombobox": "combobox",
    "edit": "textbox",
    "controltypeedit": "textbox",
    "hyperlink": "link",
    "controltypehyperlink": "link",
    "listitem": "listitem",
    "controltypelistitem": "listitem",
    "menuitem": "menuitem",
    "controltypemenuitem": "menuitem",
    "radiobutton": "radio",
    "controltyperadiobutton": "radio",
    "scrollbar": "slider",
    "controltypescrollbar": "slider",
    "slider": "slider",
    "controltypeslider": "slider",
    "spinner": "textbox",
    "controltypespinner": "textbox",
    "switch": "switch",
    "controltypeswitch": "switch",
    "tabitem": "tab",
    "controltypetabitem": "tab",
    "treeitem": "treeitem",
    "controltypetreeitem": "treeitem",
}

AX_ROLES: dict[Any, str] = {
    "axbutton": "button",
    "axmenubutton": "button",
    "axlink": "link",
    "axmenuitem": "menuitem",
    "axtab": "tab",
    "axcheckbox": "checkbox",
    "axradiobutton": "radio",
    "axswitch": "switch",
    "axtextfield": "textbox",
    "axsecuretextfield": "textbox",
    "axtextarea": "textbox",
    "axcombobox": "combobox",
    "axpopupbutton": "combobox",
    "axlistitem": "listitem",
    "axrow": "listitem",
    "axoutlinerow": "treeitem",
    "axslider": "slider",
}


def clean_name(value: object) -> str:
    """Return a single-line name capped at the contract's 120 characters."""
    if value is None:
        return ""
    return re.sub(r"\s+", " ", str(value)).strip()[:120]


def normalize_role(role: object, table: dict[Any, str], subrole: object = None) -> str:
    """Map a backend role or subrole to a contract role."""
    for candidate in (subrole, role):
        if candidate is None:
            continue
        try:
            mapped = table.get(candidate)
        except TypeError:
            mapped = None
        if mapped is not None:
            return mapped
        key = re.sub(r"[^a-z0-9]+", "", str(candidate).lower())
        if key in table:
            return table[key]
    return "other"


def map_box(
    box: tuple[float, float, float, float],
    origin: tuple[int, int] = (0, 0),
    scale: float = 1.0,
) -> tuple[int, int, int, int]:
    """Map monitor-local physical pixels to global actuator coordinates."""
    if scale <= 0:
        raise ValueError("scale must be positive")
    x, y, width, height = box
    origin_x, origin_y = origin
    return (
        round((origin_x + x) / scale),
        round((origin_y + y) / scale),
        round(width / scale),
        round(height / scale),
    )


def keep_element(
    role: str,
    box: tuple[int, int, int, int],
    *,
    enabled: bool,
    focused: bool,
    on_screen: bool = True,
    offscreen: bool = False,
    showing: bool = True,
    visible: bool = True,
) -> bool:
    """Apply the shared visibility, state, size, and role filters."""
    return (
        on_screen
        and not offscreen
        and showing
        and visible
        and (enabled or focused)
        and (role != "other" or focused)
        and box[2] > 0
        and box[3] > 0
    )


class TraversalBudget:
    """Bound both visited nodes and wall-clock time for one snapshot."""

    def __init__(
        self,
        max_elements: int,
        timeout_s: float,
        clock: Callable[[], float],
        deadline: float | None = None,
    ) -> None:
        self.max_nodes = max(0, max_elements)
        self.deadline = clock() + timeout_s if deadline is None else deadline
        self._clock = clock
        self.visited = 0
        self.note = ""

    def visit(self) -> bool:
        if self.visited >= self.max_nodes:
            self.note = f"stopped at the {self.max_nodes}-node budget"
            return False
        if self._clock() >= self.deadline:
            self.note = "snapshot timed out"
            return False
        self.visited += 1
        return True


class NullSource:
    """An empty source that explains why accessibility is unavailable."""

    def __init__(self, note: str) -> None:
        self.note = note

    def snapshot(self, max_elements: int = 200, timeout_s: float = 1.5) -> Snapshot:
        return Snapshot(app="", window="", elements=(), source="none", note=self.note)
