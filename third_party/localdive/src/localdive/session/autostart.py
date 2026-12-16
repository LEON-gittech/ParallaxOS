from __future__ import annotations

import plistlib
import shutil
import subprocess
import sys
from pathlib import Path
from types import ModuleType

_APP_ID = "com.eschatialabs.localdive"
_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
_DESKTOP_RESERVED = frozenset(" \t\n\"'\\><~|&;$*?#()`")


class AutostartManager:
    """Manage login startup for the current user without elevated privileges."""

    def __init__(
        self,
        *,
        platform: str | None = None,
        home: Path | None = None,
        command: list[str] | None = None,
        registry: ModuleType | object | None = None,
    ) -> None:
        self.platform = platform or sys.platform
        self.home = home or Path.home()
        self.command = command or _default_command()
        self._registry_override = registry

    def enable(self) -> Path | None:
        if self.platform == "darwin":
            path = self._macos_path()
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            payload = {
                "Label": _APP_ID,
                "ProgramArguments": self.command,
                "RunAtLoad": True,
                "KeepAlive": False,
            }
            with path.open("wb") as handle:
                plistlib.dump(payload, handle)
            path.chmod(0o600)
            return path
        if self.platform == "win32":
            registry = self._registry()
            with registry.CreateKeyEx(
                registry.HKEY_CURRENT_USER,
                _RUN_KEY,
                0,
                registry.KEY_SET_VALUE,
            ) as key:
                registry.SetValueEx(
                    key,
                    "localdive",
                    0,
                    registry.REG_SZ,
                    subprocess.list2cmdline(self.command),
                )
            return None
        if self.platform.startswith("linux"):
            path = self._linux_path()
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            path.write_text(
                "\n".join(
                    (
                        "[Desktop Entry]",
                        "Type=Application",
                        "Name=localdive",
                        f"Exec={' '.join(_desktop_argument(value) for value in self.command)}",
                        "Terminal=false",
                        "X-GNOME-Autostart-enabled=true",
                        "",
                    )
                ),
                encoding="utf-8",
            )
            path.chmod(0o600)
            return path
        raise RuntimeError(f"unsupported platform: {self.platform}")

    def disable(self) -> None:
        if self.platform == "darwin":
            self._macos_path().unlink(missing_ok=True)
            return
        if self.platform == "win32":
            registry = self._registry()
            try:
                with registry.OpenKey(
                    registry.HKEY_CURRENT_USER,
                    _RUN_KEY,
                    0,
                    registry.KEY_SET_VALUE,
                ) as key:
                    registry.DeleteValue(key, "localdive")
            except FileNotFoundError:
                pass
            return
        if self.platform.startswith("linux"):
            self._linux_path().unlink(missing_ok=True)
            return
        raise RuntimeError(f"unsupported platform: {self.platform}")

    def status(self) -> bool:
        if self.platform == "darwin":
            return self._macos_path().is_file()
        if self.platform == "win32":
            registry = self._registry()
            try:
                with registry.OpenKey(
                    registry.HKEY_CURRENT_USER,
                    _RUN_KEY,
                    0,
                    registry.KEY_READ,
                ) as key:
                    value, _ = registry.QueryValueEx(key, "localdive")
            except FileNotFoundError:
                return False
            return bool(value)
        if self.platform.startswith("linux"):
            return self._linux_path().is_file()
        raise RuntimeError(f"unsupported platform: {self.platform}")

    def _macos_path(self) -> Path:
        return self.home / "Library" / "LaunchAgents" / f"{_APP_ID}.plist"

    def _linux_path(self) -> Path:
        return self.home / ".config" / "autostart" / "localdive.desktop"

    def _registry(self) -> object:
        if self._registry_override is not None:
            return self._registry_override
        import winreg

        return winreg


def _default_command() -> list[str]:
    executable = shutil.which("localdive")
    if executable is not None:
        return [str(Path(executable).resolve()), "up"]
    return [sys.executable, "-m", "localdive", "up"]


def _desktop_argument(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace("`", "\\`").replace("$", "\\$")
    escaped = escaped.replace('"', '\\"').replace("%", "%%")
    if any(character in _DESKTOP_RESERVED for character in value):
        return f'"{escaped}"'
    return escaped
