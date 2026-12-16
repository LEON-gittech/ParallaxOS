"""Global hotkeys through pynput: push-to-talk, text box and double-Escape stop.

pynput needs a display on Linux and Accessibility access on macOS, and importing it fails on
a machine that has neither. The matching logic below needs none of that, so pynput is imported
only when a listener is started.
"""

from __future__ import annotations

import contextlib
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

MODIFIERS = frozenset({"ctrl", "alt", "shift", "cmd"})

_ALIASES = {
    "control": "ctrl",
    "ctrl_l": "ctrl",
    "ctrl_r": "ctrl",
    "option": "alt",
    "opt": "alt",
    "alt_l": "alt",
    "alt_r": "alt",
    "alt_gr": "alt",
    "shift_l": "shift",
    "shift_r": "shift",
    "command": "cmd",
    "super": "cmd",
    "win": "cmd",
    "windows": "cmd",
    "meta": "cmd",
    "cmd_l": "cmd",
    "cmd_r": "cmd",
    "escape": "esc",
    "return": "enter",
}

DOUBLE_TAP_SECONDS = 0.6
START_TIMEOUT = 2.0
STOP_TIMEOUT = 2.0
_POLL = 0.02

Callback = Callable[[], None]


class HotkeyError(RuntimeError):
    """A hotkey could not be parsed or the global listener could not start."""


@dataclass(frozen=True)
class Hotkey:
    main: str
    modifiers: frozenset[str]

    @property
    def keys(self) -> frozenset[str]:
        return self.modifiers | {self.main}


def normalize(name: str) -> str:
    """Canonical key name: lower case, platform aliases folded in ("option" becomes "alt")."""
    key = name.strip().lower()
    if not key:
        raise HotkeyError("empty key name in hotkey")
    return _ALIASES.get(key, key)


def parse_hotkey(spec: str) -> Hotkey:
    """Parse "ctrl+alt+space" or "escape". Modifiers come first, the main key last."""
    parts = [normalize(part) for part in spec.split("+") if part.strip()]
    if not parts:
        raise HotkeyError(f"cannot parse hotkey {spec!r}")
    main = parts[-1]
    modifiers = frozenset(parts[:-1])
    if main in MODIFIERS:
        raise HotkeyError(f"{spec!r}: the last key cannot be a modifier")
    unknown = modifiers - MODIFIERS
    if unknown:
        raise HotkeyError(f"{spec!r}: {sorted(unknown)[0]!r} is not a modifier")
    return Hotkey(main=main, modifiers=modifiers)


def key_name(key: object) -> str:
    """Canonical name of a pynput key (Key enum member or KeyCode). Empty when unknown.

    Never raises: this runs inside the listener thread, where an exception would stop it.
    """
    name = getattr(key, "name", None)
    if isinstance(name, str):
        return _ALIASES.get(name, name)
    char = getattr(key, "char", None)
    if not char:
        return ""
    if char == " ":
        return "space"
    char = char.strip().lower()
    return _ALIASES.get(char, char)


@dataclass
class _Binding:
    hotkey: Hotkey
    on_press: Callback
    on_release: Callback | None
    active: bool = False


@dataclass
class _DoubleTap:
    hotkey: Hotkey
    within: float
    on_fire: Callback
    last: float | None = None


class HotkeyMatcher:
    """Turns a stream of key names into hotkey presses and releases. No pynput involved.

    A hotkey fires when its main key goes down while all its modifiers are held. It releases
    when the main key or any modifier of the chord goes up, so a hold never gets stuck.
    Every method returns the callbacks to run, in order, and never calls them itself.
    """

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._pressed: set[str] = set()
        self._bindings: list[_Binding] = []
        self._taps: list[_DoubleTap] = []

    def add(self, hotkey: Hotkey, on_press: Callback, on_release: Callback | None = None) -> None:
        self._bindings.append(_Binding(hotkey, on_press, on_release))

    def add_double_tap(self, hotkey: Hotkey, within: float, on_fire: Callback) -> None:
        self._taps.append(_DoubleTap(hotkey, within, on_fire))

    @property
    def pressed(self) -> frozenset[str]:
        return frozenset(self._pressed)

    def press(self, name: str) -> list[Callback]:
        """A key went down."""
        if name in MODIFIERS:
            self._pressed.add(name)
            return []
        fired: list[Callback] = []
        for binding in self._bindings:
            if (
                not binding.active
                and binding.hotkey.main == name
                and self._chord_held(binding.hotkey)
            ):
                binding.active = True
                fired.append(binding.on_press)
        now = self._clock()
        for tap in self._taps:
            if tap.hotkey.main == name and self._chord_held(tap.hotkey):
                if tap.last is not None and now - tap.last <= tap.within:
                    tap.last = None
                    fired.append(tap.on_fire)
                else:
                    tap.last = now
        return fired

    def release(self, name: str) -> list[Callback]:
        """A key went up."""
        fired: list[Callback] = []
        for binding in self._bindings:
            if binding.active and name in binding.hotkey.keys:
                binding.active = False
                if binding.on_release is not None:
                    fired.append(binding.on_release)
        self._pressed.discard(name)
        return fired

    def reset(self) -> list[Callback]:
        """Forget every held key. Hotkeys that are active release."""
        fired: list[Callback] = []
        for binding in self._bindings:
            if binding.active:
                binding.active = False
                if binding.on_release is not None:
                    fired.append(binding.on_release)
        self._pressed.clear()
        for tap in self._taps:
            tap.last = None
        return fired

    def _chord_held(self, hotkey: Hotkey) -> bool:
        return hotkey.modifiers <= self._pressed


class GlobalHotkeys:
    """The three localdive hotkeys on one pynput listener.

    Callbacks run on the listener thread. ``start`` and ``stop`` are idempotent and safe to
    call from any thread. ``stop`` releases a push-to-talk key that is still held.
    """

    def __init__(
        self,
        *,
        ptt: str = "ctrl+alt+space",
        textbox: str = "ctrl+alt+l",
        stop: str = "escape",
        double_tap: float = DOUBLE_TAP_SECONDS,
        on_ptt_press: Callback | None = None,
        on_ptt_release: Callback | None = None,
        on_textbox: Callback | None = None,
        on_stop: Callback | None = None,
    ) -> None:
        self.ptt_hotkey = parse_hotkey(ptt)
        self.textbox_hotkey = parse_hotkey(textbox)
        self.stop_hotkey = parse_hotkey(stop)
        self.double_tap = double_tap
        self._matcher = HotkeyMatcher()
        self._matcher.add(self.ptt_hotkey, on_ptt_press or (lambda: None), on_ptt_release)
        self._matcher.add(self.textbox_hotkey, on_textbox or (lambda: None))
        self._matcher.add_double_tap(self.stop_hotkey, double_tap, on_stop or (lambda: None))
        self._listener: Any | None = None
        self._lock = threading.Lock()

    @staticmethod
    def defaults() -> dict[str, str]:
        """The shipped hotkeys for this platform (macOS names the Alt key Option)."""
        ptt = "ctrl+option+space" if sys.platform == "darwin" else "ctrl+alt+space"
        return {"ptt": ptt, "textbox": "ctrl+alt+l", "stop": "escape"}

    @property
    def running(self) -> bool:
        return self._listener is not None

    def start(self) -> None:
        """Start the global listener. Raises HotkeyError when the platform refuses."""
        with self._lock:
            if self._listener is not None:
                return
            try:
                from pynput.keyboard import Listener
            except Exception as exc:
                raise HotkeyError(f"global hotkeys are unavailable: {exc}") from exc
            listener = Listener(on_press=self._on_press, on_release=self._on_release)
            self._listener = listener
        try:
            listener.start()
            self._await_ready(listener)
        except Exception as exc:
            with self._lock:
                self._listener = None
            raise HotkeyError(f"global hotkeys could not start: {exc}") from exc

    def stop(self) -> None:
        """Stop the listener. A push-to-talk key that is held is released first."""
        with self._lock:
            listener, self._listener = self._listener, None
        if listener is None:
            return
        for callback in self._matcher.reset():
            callback()
        listener.stop()
        # A backend error while shutting down has nowhere useful to go.
        with contextlib.suppress(Exception):
            listener.join(STOP_TIMEOUT)

    @staticmethod
    def _await_ready(listener: Any) -> None:
        deadline = time.monotonic() + START_TIMEOUT
        while time.monotonic() < deadline:
            if not listener.is_alive():
                # join() re-raises the backend error that killed the thread.
                listener.join(0)
                raise HotkeyError("global hotkeys stopped right after starting")
            if getattr(listener, "_ready", True):
                return
            time.sleep(_POLL)

    def _on_press(self, key: object) -> None:
        for callback in self._matcher.press(self._canonical(key)):
            callback()

    def _on_release(self, key: object) -> None:
        for callback in self._matcher.release(self._canonical(key)):
            callback()

    def _canonical(self, key: object) -> str:
        canonical = getattr(self._listener, "canonical", None)
        if canonical is not None:
            key = canonical(key)
        return key_name(key)
