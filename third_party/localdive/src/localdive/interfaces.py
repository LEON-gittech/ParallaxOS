from dataclasses import dataclass, field
from typing import Any, Protocol

import numpy as np
from PIL import Image


@dataclass
class Shot:
    image: Image.Image
    monitor: int
    origin: tuple[int, int]
    scale: float


@dataclass
class Point:
    x: int
    y: int
    found: bool = True
    box: tuple[int, int, int, int] | None = None
    note: str = ""


@dataclass
class BrainReply:
    content: str | None = None
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict)


class Screen(Protocol):
    def capture(self, monitor: int | None = None) -> Shot: ...


class Grounder(Protocol):
    def locate(self, shot: Shot, target: str) -> Point: ...


class Brain(Protocol):
    def step(self, messages: list[dict], tools: list[dict]) -> BrainReply: ...


class Actuator(Protocol):
    def move(self, x: int, y: int, glide: float = 0.0) -> None: ...

    def click(self, x: int, y: int, button: str = "left", double: bool = False) -> None: ...

    def double_click(self, x: int, y: int, button: str = "left") -> None: ...

    def right_click(self, x: int, y: int) -> None: ...

    def drag(self, start: tuple[int, int], end: tuple[int, int]) -> None: ...

    def type_text(self, text: str) -> None: ...

    def press_keys(self, keys: list[str]) -> None: ...

    def scroll(
        self,
        direction: str,
        amount: int = 5,
        x: int | None = None,
        y: int | None = None,
    ) -> None: ...


class STT(Protocol):
    def transcribe(self, audio: np.ndarray, sample_rate: int) -> str: ...


class TTS(Protocol):
    def speak(self, text: str) -> None: ...

    def stop(self) -> None: ...


class Overlay(Protocol):
    def show_point(self, point: Point, label: str = "") -> None: ...

    def show_box(self, box: tuple[int, int, int, int], label: str = "") -> None: ...

    def clear(self) -> None: ...

    def set_status(self, status: str) -> None: ...

    def ask_confirm(self, prompt: str) -> bool: ...
