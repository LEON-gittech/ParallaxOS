#!/usr/bin/env python3
"""Minimal pure-Python RFB 3.8 input client for injecting virtual Seat_A events into wayvnc."""
from __future__ import annotations

import socket
import struct
import time

KEYSYMS: dict[str, int] = {
    "return": 0xFF0D,
    "enter": 0xFF0D,
    "tab": 0xFF09,
    "escape": 0xFF1B,
    "esc": 0xFF1B,
    "backspace": 0xFF08,
    "delete": 0xFFFF,
    "del": 0xFFFF,
    "space": 0x0020,
    "home": 0xFF50,
    "left": 0xFF51,
    "up": 0xFF52,
    "right": 0xFF53,
    "down": 0xFF54,
    "pageup": 0xFF55,
    "page_up": 0xFF55,
    "pagedown": 0xFF56,
    "page_down": 0xFF56,
    "end": 0xFF57,
    "shift": 0xFFE1,
    "shift_l": 0xFFE1,
    "ctrl": 0xFFE3,
    "control": 0xFFE3,
    "ctrl_l": 0xFFE3,
    "alt": 0xFFE9,
    "alt_l": 0xFFE9,
    "super": 0xFFEB,
    "meta": 0xFFEB,
    "cmd": 0xFFE3,  # map cmd -> ctrl on Linux
    "f1": 0xFFBE,
    "f2": 0xFFBF,
    "f3": 0xFFC0,
    "f4": 0xFFC1,
    "f5": 0xFFC2,
    "f6": 0xFFC3,
    "f7": 0xFFC4,
    "f8": 0xFFC5,
    "f9": 0xFFC6,
    "f10": 0xFFC7,
    "f11": 0xFFC8,
    "f12": 0xFFC9,
}


def char_to_keysym(ch: str) -> int:
    code = ord(ch)
    if ch == "\n":
        return 0xFF0D
    if ch == "\t":
        return 0xFF09
    if 0x20 <= code <= 0x7E:
        return code
    return 0x01000000 | code


class RFBInputClient:
    """Connects to a local wayvnc RFB server (SecurityType None) and sends pointer/key events."""

    def __init__(self, host: str = "127.0.0.1", port: int = 5902, unix_path: str | None = None) -> None:
        self.host = host
        self.port = port
        self.unix_path = unix_path
        self.sock: socket.socket | None = None
        self.width = 1440
        self.height = 900
        self.cur_x = 720
        self.cur_y = 450

    def _recv_exact(self, n: int) -> bytes:
        assert self.sock is not None
        buf = bytearray()
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise ConnectionError("RFB connection closed")
            buf.extend(chunk)
        return bytes(buf)

    def connect(self) -> None:
        if self.sock is not None:
            return
        if self.unix_path:
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            s.settimeout(5.0)
            s.connect(self.unix_path)
        else:
            s = socket.create_connection((self.host, self.port), timeout=5.0)
        self.sock = s
        ver = self._recv_exact(12)
        if not ver.startswith(b"RFB "):
            raise RuntimeError(f"Unexpected RFB greeting: {ver!r}")
        s.sendall(b"RFB 003.008\n")
        n_sec = self._recv_exact(1)[0]
        if n_sec == 0:
            err_len = struct.unpack(">I", self._recv_exact(4))[0]
            raise RuntimeError(f"RFB refused: {self._recv_exact(err_len).decode(errors='replace')}")
        sec_types = self._recv_exact(n_sec)
        if 1 not in sec_types:
            raise RuntimeError(f"RFB SecurityType None (1) not offered: {list(sec_types)}")
        s.sendall(b"\x01")
        sec_res = struct.unpack(">I", self._recv_exact(4))[0]
        if sec_res != 0:
            raise RuntimeError(f"RFB security handshake failed: {sec_res}")
        # ClientInit (shared=1)
        s.sendall(b"\x01")
        # ServerInit: 2B w, 2B h, 16B pixel_format, 4B name_len, name
        init = self._recv_exact(24)
        self.width, self.height = struct.unpack(">HH", init[:4])
        name_len = struct.unpack(">I", init[20:24])[0]
        if name_len:
            self._recv_exact(name_len)
        s.settimeout(2.0)

    def close(self) -> None:
        if self.sock is not None:
            try:
                self.sock.close()
            except Exception:
                pass
            self.sock = None

    def _send(self, payload: bytes) -> None:
        for attempt in range(2):
            try:
                self.connect()
                assert self.sock is not None
                self.sock.sendall(payload)
                return
            except Exception:
                self.close()
                if attempt == 1:
                    raise

    def pointer(self, x: int, y: int, mask: int = 0) -> None:
        cx = max(0, min(self.width - 1, int(x)))
        cy = max(0, min(self.height - 1, int(y)))
        self._send(struct.pack(">BBHH", 5, mask & 0xFF, cx, cy))

    def key(self, keysym: int, down: bool) -> None:
        self._send(struct.pack(">BBHI", 4, 1 if down else 0, 0, keysym & 0xFFFFFFFF))

    def glide_to(self, x: int, y: int, steps: int = 16, duration: float = 0.24) -> None:
        sx, sy = self.cur_x, self.cur_y
        tx = max(0, min(self.width - 1, int(x)))
        ty = max(0, min(self.height - 1, int(y)))
        dt = max(0.008, duration / max(1, steps))
        for i in range(1, steps + 1):
            t = i / steps
            # Smooth ease-out cubic
            e = 1.0 - (1.0 - t) ** 3
            nx = int(sx + (tx - sx) * e)
            ny = int(sy + (ty - sy) * e)
            self.pointer(nx, ny, 0)
            time.sleep(dt)
        self.cur_x, self.cur_y = tx, ty

    def move(self, x: int, y: int) -> None:
        self.glide_to(x, y)

    def click(self, x: int, y: int, button: str = "left", double: bool = False) -> None:
        mask = {"left": 1, "middle": 2, "right": 4}.get(button, 1)
        self.glide_to(x, y)
        time.sleep(0.04)
        for i in range(2 if double else 1):
            self.pointer(x, y, mask)
            time.sleep(0.05)
            self.pointer(x, y, 0)
            if double and i == 0:
                time.sleep(0.08)

    def drag(self, start: tuple[int, int], end: tuple[int, int], steps: int = 10) -> None:
        sx, sy = start
        ex, ey = end
        self.pointer(sx, sy, 0)
        time.sleep(0.03)
        self.pointer(sx, sy, 1)
        for i in range(1, steps + 1):
            t = i / steps
            self.pointer(int(sx + (ex - sx) * t), int(sy + (ey - sy) * t), 1)
            time.sleep(0.02)
        self.pointer(ex, ey, 0)

    def scroll(self, direction: str, amount: int = 5, x: int | None = None, y: int | None = None) -> None:
        px = self.width // 2 if x is None else x
        py = self.height // 2 if y is None else y
        mask = {"up": 8, "down": 16, "left": 32, "right": 64}.get(direction, 16)
        self.pointer(px, py, 0)
        for _ in range(max(1, amount)):
            self.pointer(px, py, mask)
            time.sleep(0.02)
            self.pointer(px, py, 0)
            time.sleep(0.02)

    def press_keys(self, keys: list[str]) -> None:
        syms: list[int] = []
        for k in keys:
            low = k.strip().lower()
            if low in KEYSYMS:
                syms.append(KEYSYMS[low])
            elif len(k) == 1:
                syms.append(char_to_keysym(k))
            else:
                syms.append(char_to_keysym(low[0]))
        for sym in syms:
            self.key(sym, True)
            time.sleep(0.02)
        for sym in reversed(syms):
            self.key(sym, False)
            time.sleep(0.02)

    def type_text(self, text: str) -> None:
        for ch in text:
            sym = char_to_keysym(ch)
            needs_shift = ch.isupper() or ch in '~!@#$%^&*()_+{}|:"<>?'
            if needs_shift:
                self.key(KEYSYMS["shift"], True)
            self.key(sym, True)
            self.key(sym, False)
            if needs_shift:
                self.key(KEYSYMS["shift"], False)
            time.sleep(0.012)
