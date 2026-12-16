"""Types shared by the accessibility sources and the agent loop."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

ROLES = (
    "button",
    "link",
    "menuitem",
    "tab",
    "checkbox",
    "radio",
    "switch",
    "textbox",
    "combobox",
    "listitem",
    "treeitem",
    "slider",
    "other",
)


@dataclass(frozen=True)
class Element:
    id: int
    role: str
    name: str
    value: str | None
    box: tuple[int, int, int, int]
    enabled: bool = True
    focused: bool = False
    checked: bool | None = None

    @property
    def center(self) -> tuple[int, int]:
        x, y, w, h = self.box
        return x + w // 2, y + h // 2


@dataclass(frozen=True)
class Snapshot:
    app: str
    window: str
    elements: tuple[Element, ...]
    source: str
    note: str = ""


class ElementSource(Protocol):
    def snapshot(self, max_elements: int = 200, timeout_s: float = 1.5) -> Snapshot: ...
