import sys
import time
from collections.abc import Callable
from typing import Any, Protocol

from localdive.perception.screen import enable_dpi_awareness
from localdive.safety.killswitch import KillSwitch


class InputBackend(Protocol):
    def position(self) -> tuple[int, int]: ...

    def move_to(self, x: int, y: int) -> None: ...

    def mouse_down(self, button: str) -> None: ...

    def mouse_up(self, button: str) -> None: ...

    def scroll_by(self, dx: int, dy: int) -> None: ...

    def key_down(self, key: str) -> None: ...

    def key_up(self, key: str) -> None: ...

    def type_character(self, character: str) -> None: ...


class PynputBackend:
    def __init__(self) -> None:
        from pynput import keyboard, mouse

        self._keyboard = keyboard.Controller()
        self._mouse = mouse.Controller()
        self._key_enum = keyboard.Key
        self._key_code = keyboard.KeyCode
        self._button_enum = mouse.Button

    def position(self) -> tuple[int, int]:
        x, y = self._mouse.position
        return round(x), round(y)

    def move_to(self, x: int, y: int) -> None:
        self._mouse.position = (x, y)

    def mouse_down(self, button: str) -> None:
        self._mouse.press(self._button_enum[button])

    def mouse_up(self, button: str) -> None:
        self._mouse.release(self._button_enum[button])

    def scroll_by(self, dx: int, dy: int) -> None:
        self._mouse.scroll(dx, dy)

    def _key(self, key: str) -> Any:
        if len(key) == 1:
            return self._key_code.from_char(key)
        try:
            return self._key_enum[key]
        except KeyError as exc:
            raise ValueError(f"Unknown key: {key}") from exc

    def key_down(self, key: str) -> None:
        self._keyboard.press(self._key(key))

    def key_up(self, key: str) -> None:
        self._keyboard.release(self._key(key))

    def type_character(self, character: str) -> None:
        self._keyboard.type(character)


class PynputActuator:
    def __init__(
        self,
        backend: InputBackend | None = None,
        *,
        stop: KillSwitch | None = None,
        platform: str | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        enable_dpi_awareness()
        self.backend = backend or PynputBackend()
        self.stop = stop or KillSwitch()
        self.platform = platform or sys.platform
        self._sleep = sleep

    def _check(self) -> None:
        self.stop.check()

    def _normalize_key(self, key: str) -> str:
        normalized = key.strip().lower()
        aliases = {
            "control": "ctrl",
            "command": "cmd",
            "option": "alt",
            "escape": "esc",
            "return": "enter",
            "arrowup": "up",
            "arrowdown": "down",
            "arrowleft": "left",
            "arrowright": "right",
            "pgup": "page_up",
            "pgdn": "page_down",
        }
        normalized = aliases.get(normalized, normalized)
        if normalized == "mod":
            return "cmd" if self.platform == "darwin" else "ctrl"
        if normalized in {"cmd", "win", "super"} and self.platform != "darwin":
            return "ctrl"
        return normalized

    @staticmethod
    def _button(button: str) -> str:
        normalized = button.lower()
        if normalized not in {"left", "right", "middle"}:
            raise ValueError(f"Unknown mouse button: {button}")
        return normalized

    def move(self, x: int, y: int, glide: float = 0.0) -> None:
        if glide <= 0:
            self._check()
            self.backend.move_to(x, y)
            return
        start_x, start_y = self.backend.position()
        steps = max(1, round(glide * 60))
        for step in range(1, steps + 1):
            self._check()
            self.backend.move_to(
                round(start_x + (x - start_x) * step / steps),
                round(start_y + (y - start_y) * step / steps),
            )
            self._sleep(glide / steps)

    def _click_once(self, button: str) -> None:
        self._check()
        self.backend.mouse_down(button)
        try:
            self._check()
        finally:
            self.backend.mouse_up(button)

    def click(self, x: int, y: int, button: str = "left", double: bool = False) -> None:
        selected = self._button(button)
        self.move(x, y)
        self._click_once(selected)
        if double:
            self._click_once(selected)

    def double_click(self, x: int, y: int, button: str = "left") -> None:
        self.click(x, y, button=button, double=True)

    def right_click(self, x: int, y: int) -> None:
        self.click(x, y, button="right")

    def drag(self, start: tuple[int, int], end: tuple[int, int]) -> None:
        self.move(*start)
        self._check()
        self.backend.mouse_down("left")
        try:
            self.move(*end, glide=0.2)
            self._check()
        finally:
            self.backend.mouse_up("left")

    def type_text(self, text: str) -> None:
        for character in text:
            self._check()
            self.backend.type_character(character)

    def press_keys(self, keys: list[str]) -> None:
        normalized = [self._normalize_key(key) for key in keys]
        pressed: list[str] = []
        try:
            for key in normalized:
                self._check()
                self.backend.key_down(key)
                pressed.append(key)
            for key in reversed(normalized):
                self._check()
                self.backend.key_up(key)
                pressed.remove(key)
        finally:
            for key in reversed(pressed):
                self.backend.key_up(key)

    def scroll(
        self,
        direction: str,
        amount: int = 5,
        x: int | None = None,
        y: int | None = None,
    ) -> None:
        if x is not None and y is not None:
            self.move(x, y)
        deltas = {
            "up": (0, amount),
            "down": (0, -amount),
            "left": (-amount, 0),
            "right": (amount, 0),
        }
        try:
            dx, dy = deltas[direction.lower()]
        except KeyError as exc:
            raise ValueError(f"Unknown scroll direction: {direction}") from exc
        self._check()
        self.backend.scroll_by(dx, dy)


enable_dpi_awareness()
