from __future__ import annotations

import json
import os
import secrets
import socket
import threading
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path

from platformdirs import user_state_path

_COMMANDS = frozenset({"show", "stop"})
_MAX_MESSAGE_BYTES = 4096


def instance_directory() -> Path:
    """Return the private per-user directory used for instance coordination."""
    return user_state_path("localdive", "Eschatia Labs") / "run"


@dataclass(frozen=True, slots=True)
class _InstanceState:
    pid: int
    port: int
    token: str

    @classmethod
    def read(cls, path: Path) -> _InstanceState | None:
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            state = cls(pid=int(raw["pid"]), port=int(raw["port"]), token=str(raw["token"]))
        except (FileNotFoundError, KeyError, TypeError, ValueError, json.JSONDecodeError):
            return None
        if state.pid <= 0 or not 1 <= state.port <= 65535 or not state.token:
            return None
        return state


class InstanceControl:
    """Own or notify the one localdive process allowed for the current user."""

    def __init__(self, directory: Path | None = None) -> None:
        self.directory = directory or instance_directory()
        self.path = self.directory / "instance.lock"
        self._server: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._token: str | None = None
        self._on_show: Callable[[], None] = lambda: None
        self._on_stop: Callable[[], None] = lambda: None

    def start(self, *, on_show: Callable[[], None], on_stop: Callable[[], None]) -> bool:
        """Become the primary instance, or ask the existing primary to show itself."""
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        with suppress(OSError):
            self.directory.chmod(0o700)

        for _ in range(2):
            if self.path.exists():
                if notify_instance("show", directory=self.directory):
                    return False
                state = _InstanceState.read(self.path)
                if state is not None and _pid_is_alive(state.pid):
                    return False
                with suppress(OSError):
                    self.path.unlink()

            server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            server.bind(("127.0.0.1", 0))
            server.listen(4)
            server.settimeout(0.2)
            token = secrets.token_urlsafe(32)
            state = _InstanceState(os.getpid(), int(server.getsockname()[1]), token)
            try:
                _write_state_exclusive(self.path, state)
            except FileExistsError:
                server.close()
                continue

            self._server = server
            self._token = token
            self._on_show = on_show
            self._on_stop = on_stop
            self._stop.clear()
            self._thread = threading.Thread(
                target=self._serve,
                name="localdive-instance-control",
                daemon=True,
            )
            self._thread.start()
            return True
        return False

    def close(self) -> None:
        self._stop.set()
        server, self._server = self._server, None
        if server is not None:
            with suppress(OSError):
                server.close()
        thread, self._thread = self._thread, None
        if thread is not None and thread is not threading.current_thread():
            thread.join(1.0)
        state = _InstanceState.read(self.path)
        if state is not None and self._token is not None and state.token == self._token:
            with suppress(OSError):
                self.path.unlink()
        self._token = None

    def _serve(self) -> None:
        while not self._stop.is_set():
            server = self._server
            if server is None:
                return
            try:
                connection, _ = server.accept()
            except TimeoutError:
                continue
            except OSError:
                return
            with connection:
                connection.settimeout(0.5)
                try:
                    payload = _receive_message(connection)
                except OSError:
                    continue
                reply = self._handle(payload)
                with suppress(OSError):
                    connection.sendall(json.dumps(reply).encode("utf-8") + b"\n")

    def _handle(self, payload: dict[str, object] | None) -> dict[str, object]:
        if payload is None or self._token is None:
            return {"ok": False}
        token = str(payload.get("token", ""))
        command = str(payload.get("command", ""))
        if not secrets.compare_digest(token, self._token) or command not in _COMMANDS:
            return {"ok": False}
        callback = self._on_show if command == "show" else self._on_stop
        try:
            callback()
        except Exception:
            return {"ok": False}
        return {"ok": True}


def notify_instance(command: str, *, directory: Path | None = None) -> bool:
    """Send a supported command to the current user's primary instance."""
    if command not in _COMMANDS:
        return False
    path = (directory or instance_directory()) / "instance.lock"
    state = _InstanceState.read(path)
    if state is None:
        return False
    payload = json.dumps({"command": command, "token": state.token}).encode("utf-8") + b"\n"
    try:
        with socket.create_connection(("127.0.0.1", state.port), timeout=0.5) as connection:
            connection.settimeout(0.5)
            connection.sendall(payload)
            reply = _receive_message(connection)
    except OSError:
        return False
    return reply is not None and reply.get("ok") is True


def _write_state_exclusive(path: Path, state: _InstanceState) -> None:
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    descriptor = os.open(path, flags, 0o600)
    payload = json.dumps(
        {"pid": state.pid, "port": state.port, "token": state.token},
        separators=(",", ":"),
    ).encode("utf-8")
    with os.fdopen(descriptor, "wb") as handle:
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())
    with suppress(OSError):
        path.chmod(0o600)


def _receive_message(connection: socket.socket) -> dict[str, object] | None:
    chunks = bytearray()
    while len(chunks) <= _MAX_MESSAGE_BYTES:
        block = connection.recv(min(1024, _MAX_MESSAGE_BYTES + 1 - len(chunks)))
        if not block:
            break
        chunks.extend(block)
        if b"\n" in block:
            break
    if len(chunks) > _MAX_MESSAGE_BYTES:
        return None
    line = bytes(chunks).partition(b"\n")[0]
    try:
        payload = json.loads(line)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def _pid_is_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True
