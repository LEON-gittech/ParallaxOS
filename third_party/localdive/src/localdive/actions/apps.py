import os
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlparse


def _launch(command: list[str]) -> None:
    subprocess.Popen(
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def open_target(
    what: str,
    *,
    platform: str | None = None,
    launcher: Callable[[list[str]], None] = _launch,
) -> None:
    if not what.strip():
        raise ValueError("An app, URL or path is required")
    platform = platform or sys.platform
    parsed = urlparse(what)
    is_url = parsed.scheme.lower() in {"http", "https", "mailto"} and bool(
        parsed.netloc or parsed.path
    )
    path = Path(what).expanduser()
    is_path = path.exists()

    if platform == "win32":
        os.startfile(what)
        return
    if platform == "darwin":
        if is_url or is_path:
            launcher(["open", str(path) if is_path else what])
        else:
            launcher(["open", "-a", what])
        return
    if is_url or is_path:
        launcher(["xdg-open", str(path) if is_path else what])
        return
    executable = shutil.which(what)
    if executable is None:
        raise FileNotFoundError(f"Cannot find an app, URL or path named {what}")
    launcher([executable])
