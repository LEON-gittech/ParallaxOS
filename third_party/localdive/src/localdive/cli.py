import importlib.util
import json
import os
import platform
import queue
import shlex
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, TextIO

import typer

from localdive import __version__, api
from localdive.config import (
    available_profiles,
    config_path,
    load_config,
    profile_config,
    save_config,
)
from localdive.interfaces import Point
from localdive.providers.detect import detect_runtimes
from localdive.session.autostart import AutostartManager
from localdive.session.instance import InstanceControl, notify_instance

app = typer.Typer(help="The fully local, free and open source alternative to OpenAI Skydive.", no_args_is_help=False)
models_app = typer.Typer(help="List and install local models.")
config_app = typer.Typer(help="Inspect and edit the configuration.")
autostart_app = typer.Typer(help="Start localdive automatically after login.")
app.add_typer(models_app, name="models")
app.add_typer(config_app, name="config")
app.add_typer(autostart_app, name="autostart")


def _instance_control() -> InstanceControl:
    return InstanceControl()


def _autostart_manager() -> AutostartManager:
    return AutostartManager()


def run_headless(
    session: Any,
    *,
    stream: TextIO | None = None,
    until: Callable[[Any], bool] | None = None,
    stop_requested: threading.Event | None = None,
) -> None:
    """Print the duplex event stream as one JSON object per line."""
    output = stream or sys.stdout
    subscriber = session.bus.subscribe()
    try:
        session.start()
        while stop_requested is None or not stop_requested.is_set():
            try:
                event = subscriber.get(timeout=0.2)
            except queue.Empty:
                continue
            output.write(
                json.dumps(
                    {"type": event.type, "data": event.data, "ts": event.ts},
                    ensure_ascii=False,
                    separators=(",", ":"),
                )
                + "\n"
            )
            output.flush()
            if until is not None and until(event):
                return
    except KeyboardInterrupt:
        return
    finally:
        session.stop()


def up(
    *,
    headless: bool = False,
    listen: str | None = None,
    voice: bool | None = None,
) -> None:
    if listen is not None and listen not in {"always", "push_to_talk", "off"}:
        raise typer.BadParameter(
            "listen mode must be always, push_to_talk, or off",
            param_hint="--listen",
        )
    from localdive.events import bus as application_bus

    stop_requested = threading.Event()
    control = _instance_control()

    def show_existing() -> None:
        application_bus.emit("instance.show")

    def stop_existing() -> None:
        stop_requested.set()
        application_bus.emit("instance.stop")

    try:
        owned = control.start(
            on_show=show_existing,
            on_stop=stop_existing,
        )
    except OSError as error:
        typer.echo(f"Could not start instance control: {error}")
        raise typer.Exit(1) from None
    if not owned:
        typer.echo("localdive is already running; brought its bar forward.")
        return

    try:
        config = load_config()
        if listen is not None:
            config["listen"]["mode"] = listen
        if voice is not None:
            config["reply"]["voice"] = voice
        api.configure(config)

        if headless:
            from localdive.session.duplex import create_local_session

            session = create_local_session(
                config,
                listen_mode=str(config["listen"]["mode"]),
                reply_voice=voice,
            )
            run_headless(session, stop_requested=stop_requested)
            return

        if not _display_available():
            typer.echo(
                "The overlay needs a desktop display. On Linux, use an X11 session or set DISPLAY."
            )
            raise typer.Exit(1)
        try:
            _qt_application()
            from localdive.overlay.app import run_up
        except Exception as error:
            _warn_qt(error)
            raise typer.Exit(1) from None

        try:
            run_up(config)
        except Exception as error:
            _warn_qt(error)
            raise typer.Exit(1) from None
    except typer.Exit:
        raise
    except Exception as error:
        typer.echo(str(error))
        raise typer.Exit(1) from None
    finally:
        control.close()


@app.callback(invoke_without_command=True)
def root(
    ctx: typer.Context,
    show_version: bool = typer.Option(
        False,
        "--version",
        help="Print the localdive version and exit.",
        is_eager=True,
    ),
) -> None:
    if show_version:
        typer.echo(__version__)
        raise typer.Exit
    if ctx.invoked_subcommand is None:
        up()


@app.command("up")
def up_command(
    headless: bool = typer.Option(False, "--headless"),
    listen: str | None = typer.Option(None, "--listen"),
    voice: bool | None = typer.Option(None, "--voice/--no-voice"),
) -> None:
    """Start the overlay, voice input, and hotkeys."""
    up(headless=headless, listen=listen, voice=voice)


@app.command("stop")
def stop_command() -> None:
    """Stop the running localdive instance."""
    if not notify_instance("stop"):
        typer.echo("No running localdive instance was found.")
        raise typer.Exit(1)
    typer.echo("localdive is stopping.")


@autostart_app.command("enable")
def autostart_enable() -> None:
    """Start localdive after the current user logs in."""
    try:
        path = _autostart_manager().enable()
    except (OSError, RuntimeError) as error:
        typer.echo(str(error))
        raise typer.Exit(1) from None
    location = f" at {path}" if path is not None else ""
    typer.echo(f"Autostart enabled{location}.")


@autostart_app.command("disable")
def autostart_disable() -> None:
    """Do not start localdive automatically after login."""
    try:
        _autostart_manager().disable()
    except (OSError, RuntimeError) as error:
        typer.echo(str(error))
        raise typer.Exit(1) from None
    typer.echo("Autostart disabled.")


@autostart_app.command("status")
def autostart_status() -> None:
    """Report whether login startup is enabled."""
    try:
        enabled = _autostart_manager().status()
    except (OSError, RuntimeError) as error:
        typer.echo(str(error))
        raise typer.Exit(1) from None
    typer.echo("enabled" if enabled else "disabled")


def _exit_with_error(result: dict[str, Any]) -> None:
    if result.get("ok"):
        return
    typer.echo(str(result.get("error", "The command failed")))
    raise typer.Exit(1)


TEMPORARY_POINTER_SECONDS = 3.0
HEADLESS_POINTER_HINT = "Run `localdive up` to see the pointer on screen."


def _display_available() -> bool:
    if sys.platform != "linux":
        return True
    return any(os.environ.get(name) for name in ("DISPLAY", "WAYLAND_DISPLAY", "QT_QPA_PLATFORM"))


def _qt_application() -> Any:
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _qt_detail(error: Exception) -> str:
    return " ".join(str(error).split()) or type(error).__name__


def _qt_fix(detail: str) -> str:
    if "No module named" in detail and "PySide6" in detail:
        return 'Install the UI extra with: uv tool install "localdive[ui]".'
    if "libEGL.so" in detail:
        return "Install libegl1 (Debian/Ubuntu: apt install libegl1)."
    return (
        "Install the Qt system libraries for your OS and check the Qt platform plugin "
        "and display settings."
    )


def _warn_qt(error: Exception) -> None:
    detail = _qt_detail(error)
    typer.echo(f"Warning: Qt is unavailable: {detail} Fix: {_qt_fix(detail)}")


class _TemporaryOverlay:
    def __init__(self, application: Any, pointer: Any) -> None:
        self._application = application
        self._pointer = pointer
        self._shown = False
        self.failed = False

    def _fail(self, error: Exception) -> None:
        if not self.failed:
            _warn_qt(error)
        self.failed = True
        try:
            self._pointer.clear()
            self._application.processEvents()
        except Exception:
            pass

    def show_point(self, point: Point, label: str = "") -> None:
        if self.failed:
            return
        try:
            self._pointer.show_point(point.x, point.y, label or point.note)
            if point.box is not None:
                self._pointer.show_box(point.box, label or point.note)
            self._shown = True
            self._application.processEvents()
        except Exception as error:
            self._fail(error)

    def show_box(self, box: tuple[int, int, int, int], label: str = "") -> None:
        if self.failed:
            return
        try:
            self._pointer.show_box(box, label)
            self._shown = True
            self._application.processEvents()
        except Exception as error:
            self._fail(error)

    def clear(self) -> None:
        if self.failed:
            return
        try:
            self._pointer.clear()
            self._application.processEvents()
        except Exception as error:
            self._fail(error)

    def set_status(self, status: str) -> None:
        pass

    def ask_confirm(self, prompt: str) -> bool:
        return typer.confirm(prompt, default=False)

    def close(self, linger: bool = True) -> None:
        if self.failed:
            return
        try:
            if linger and self._shown:
                deadline = time.monotonic() + TEMPORARY_POINTER_SECONDS
                while time.monotonic() < deadline:
                    self._application.processEvents()
                    time.sleep(0.02)
            self._pointer.clear()
            self._application.processEvents()
        except Exception as error:
            self._fail(error)


def _attach_temporary_overlay(runtime: api.Runtime) -> _TemporaryOverlay | None:
    if runtime.overlay is not None or not _display_available():
        return None
    try:
        application = _qt_application()
        from localdive.overlay.pointer import PointerOverlay

        pointer = PointerOverlay()
        pointer.sync_screens()
    except Exception as error:
        _warn_qt(error)
        return None
    overlay = _TemporaryOverlay(application, pointer)
    runtime.overlay = overlay
    return overlay


def _detach_temporary_overlay(
    runtime: api.Runtime,
    overlay: _TemporaryOverlay,
    *,
    linger: bool,
) -> None:
    if runtime.overlay is overlay:
        runtime.overlay = None
    overlay.close(linger=linger)


def _echo_target_box(box: Any) -> None:
    if box is not None:
        typer.echo(f"Target box: {tuple(box)}")


def _attach_live_log(runtime: api.Runtime) -> None:
    def step(**data: Any) -> None:
        typer.echo(f"Step {data['step']}/{data['max_steps']}")

    def action(**data: Any) -> None:
        if data["status"] in {"planned", "done", "denied", "error", "failed"}:
            typer.echo(f"{data['action']}: {data['status']}")

    def point(**data: Any) -> None:
        located = data["point"]
        if located.found:
            typer.echo(f"Grounded {data['target']} at {located.x},{located.y}")
            _echo_target_box(located.box)

    runtime.bus.on("step", step)
    runtime.bus.on("action", action)
    runtime.bus.on("point", point)


def _terminal_confirm(prompt: str) -> bool:
    runtime = api._get_runtime()
    if runtime.overlay is not None:
        return runtime.overlay.ask_confirm(prompt)
    return typer.confirm(prompt, default=False)


@app.command()
def do(
    task: str,
    show: bool = typer.Option(False, "--show"),
    dry_run: bool = typer.Option(False, "--dry-run"),
    yolo: bool = typer.Option(False, "--yolo"),
    profile: str | None = typer.Option(None, "--profile"),
    planner: str | None = typer.Option(None, "--planner", help="Planner: decision or llm."),
    decider: str | None = typer.Option(None, "--decider", help="Catalog name or raw Ollama tag."),
) -> None:
    """Carry out a task or guide you with live step logs."""
    config = profile_config(profile) if profile else load_config()
    if planner is not None:
        if planner not in {"decision", "llm"}:
            raise typer.BadParameter("planner must be decision or llm")
        config["planner"] = planner
    if decider is not None:
        if not decider.strip():
            raise typer.BadParameter("decider cannot be empty")
        config["decider"] = decider.strip()
    config["dry_run"] = dry_run
    config["yolo"] = yolo
    api.configure(config)
    runtime = api._get_runtime()
    _attach_live_log(runtime)
    had_overlay = runtime.overlay is not None
    temporary = _attach_temporary_overlay(runtime) if not had_overlay else None
    try:
        with api._with_task_confirmer(_terminal_confirm):
            result = api.run_task(
                task,
                mode="show" if show else "do",
                max_steps=int(config.get("max_steps", 25)),
            )
        _exit_with_error(result)
        typer.echo(str(result.get("summary", "Done")))
        if show and not had_overlay and (temporary is None or temporary.failed):
            typer.echo(HEADLESS_POINTER_HINT)
    finally:
        if temporary is not None:
            _detach_temporary_overlay(runtime, temporary, linger=show)


@app.command()
def run(
    request: str,
    dry_run: bool = typer.Option(False, "--dry-run"),
    yolo: bool = typer.Option(False, "--yolo"),
    profile: str | None = typer.Option(None, "--profile"),
    decider: str | None = typer.Option(None, "--decider", help="Catalog name or raw Ollama tag."),
) -> None:
    """Route a request to act, show, answer, or ask."""
    config = profile_config(profile) if profile else load_config()
    if decider is not None:
        if not decider.strip():
            raise typer.BadParameter("decider cannot be empty")
        config["decider"] = decider.strip()
    config["dry_run"] = dry_run
    config["yolo"] = yolo
    api.configure(config)
    runtime = api._get_runtime()
    _attach_live_log(runtime)
    temporary = _attach_temporary_overlay(runtime)
    try:
        with api._with_task_confirmer(_terminal_confirm):
            result = api.run_task(
                request,
                mode="auto",
                max_steps=int(config.get("max_steps", 25)),
            )
        _exit_with_error(result)
        typer.echo(str(result.get("summary", "Done")))
    finally:
        if temporary is not None:
            _detach_temporary_overlay(runtime, temporary, linger=True)


@app.command()
def point(
    what: str,
    dry_run: bool = typer.Option(False, "--dry-run"),
    yolo: bool = typer.Option(False, "--yolo"),
    profile: str | None = typer.Option(None, "--profile"),
) -> None:
    """Point at a screen element without clicking it."""
    config = profile_config(profile) if profile else load_config()
    config["dry_run"] = dry_run
    config["yolo"] = yolo
    api.configure(config)
    runtime = api._get_runtime()
    _attach_live_log(runtime)
    had_overlay = runtime.overlay is not None
    temporary = _attach_temporary_overlay(runtime) if not had_overlay else None
    try:
        typer.echo(f"Locating {what}")
        result = api.locate(what)
        _exit_with_error(result)
        box = result.get("box")
        located = Point(
            int(result["x"]),
            int(result["y"]),
            box=tuple(box) if box is not None else None,
            note=str(result.get("note") or ""),
        )
        if runtime.overlay is not None:
            runtime.overlay.show_point(located, located.note)
        typer.echo(f"Pointed at {located.x},{located.y}")
        _echo_target_box(located.box)
        if not had_overlay and (temporary is None or temporary.failed):
            typer.echo(HEADLESS_POINTER_HINT)
    finally:
        if temporary is not None:
            _detach_temporary_overlay(runtime, temporary, linger=True)


@app.command()
def mcp(
    http: str | None = typer.Option(None, "--http"),
    allow_risky: bool = typer.Option(False, "--allow-risky"),
) -> None:
    """Run the MCP server on stdio or loopback HTTP."""
    from localdive.mcp_server import main

    main(http, allow_risky)


def system_ram_gb() -> float:
    if sys.platform == "win32":
        import ctypes

        class MemoryStatus(ctypes.Structure):
            _fields_ = [
                ("length", ctypes.c_ulong),
                ("memory_load", ctypes.c_ulong),
                ("total_physical", ctypes.c_ulonglong),
                ("available_physical", ctypes.c_ulonglong),
                ("total_page_file", ctypes.c_ulonglong),
                ("available_page_file", ctypes.c_ulonglong),
                ("total_virtual", ctypes.c_ulonglong),
                ("available_virtual", ctypes.c_ulonglong),
                ("available_extended_virtual", ctypes.c_ulonglong),
            ]

        status = MemoryStatus()
        status.length = ctypes.sizeof(MemoryStatus)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return status.total_physical / 1024**3
        return 0.0
    try:
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1024**3
    except (AttributeError, OSError, ValueError):
        return 0.0


def gpu_memory_gb() -> float:
    executable = shutil.which("nvidia-smi")
    if executable is None:
        return 0.0
    try:
        result = subprocess.run(
            [executable, "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
        values = [float(line.strip()) for line in result.stdout.splitlines() if line.strip()]
        return max(values, default=0.0) / 1024
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return 0.0


def recommend_profile(ram_gb: float, gpu_gb: float = 0.0, apple_silicon: bool = False) -> str:
    if gpu_gb >= 24 or (apple_silicon and ram_gb >= 32):
        return "max"
    if ram_gb < 16:
        return "tiny"
    return "balanced"


def _profile_models(profile: str) -> list[str]:
    config = profile_config(profile)
    return list(dict.fromkeys([config["brain"]["model"], config["eyes"]["model"]]))


def _pull_models(profile: str) -> None:
    executable = shutil.which("ollama")
    if executable is None:
        typer.echo("Ollama is missing. Install it, then run this command again.")
        raise typer.Exit(1)
    for model in _profile_models(profile):
        typer.echo(f"Running ollama pull {model}")
        result = subprocess.run([executable, "pull", model], check=False)
        if result.returncode:
            raise typer.Exit(result.returncode)


@app.command()
def setup(yes: bool = typer.Option(False, "--yes")) -> None:
    """Recommend a profile and install its models with --yes."""
    runtimes = detect_runtimes()
    if runtimes:
        for runtime in runtimes:
            count = len(runtime.models)
            typer.echo(f"Runtime {runtime.runtime}: {count} models at {runtime.base_url}")
    else:
        typer.echo("No local runtime detected. Start Ollama or another compatible server.")
    ram = system_ram_gb()
    gpu = gpu_memory_gb()
    apple = sys.platform == "darwin" and platform.machine() == "arm64"
    profile = recommend_profile(ram, gpu, apple)
    commands = [f"ollama pull {model}" for model in _profile_models(profile)]
    typer.echo(f"Recommended profile: {profile} ({ram:.1f} GB RAM, {gpu:.1f} GB GPU)")
    for command in commands:
        typer.echo(f"Command: {command}")
    if not yes:
        typer.echo("Review the commands, then run 'localdive setup --yes' to run them.")
        return
    _pull_models(profile)
    path = save_config(profile_config(profile))
    typer.echo(f"Saved {path}")


@dataclass(frozen=True)
class Check:
    name: str
    ok: bool
    detail: str
    fix: str = ""


def _overlay_check() -> Check:
    try:
        if importlib.util.find_spec("PySide6") is None:
            return Check(
                "Overlay",
                True,
                "Optional extra ui is not installed",
                'Install "localdive[ui]".',
            )
        if not _display_available():
            return Check(
                "Overlay",
                True,
                "PySide6 is installed; Qt startup was not checked without a display",
            )
        _qt_application()
    except Exception as error:
        detail = _qt_detail(error)
        return Check("Overlay", False, f"Qt could not start: {detail}", _qt_fix(detail))
    return Check("Overlay", True, "PySide6 and Qt startup are available")


def _permission_checks() -> list[Check]:
    if sys.platform == "win32":
        import ctypes

        elevated = bool(ctypes.windll.shell32.IsUserAnAdmin())
        return [
            Check(
                "Windows input",
                True,
                "Running elevated" if elevated else "Standard process permissions",
                "" if elevated else "Run localdive elevated only when the target app is elevated.",
            )
        ]
    if sys.platform == "darwin":
        try:
            from ApplicationServices import AXIsProcessTrusted
            from Quartz import CGPreflightScreenCaptureAccess

            screen = bool(CGPreflightScreenCaptureAccess())
            accessibility = bool(AXIsProcessTrusted())
            return [
                Check(
                    "Screen Recording",
                    screen,
                    "Granted" if screen else "Missing",
                    "Enable Screen Recording for the host app in System Settings > "
                    "Privacy & Security.",
                ),
                Check(
                    "Accessibility",
                    accessibility,
                    "Granted" if accessibility else "Missing",
                    "Enable Accessibility for the host app in System Settings > "
                    "Privacy & Security.",
                ),
            ]
        except ImportError:
            return [
                Check(
                    "macOS permissions",
                    False,
                    "pyobjc is missing",
                    'Install "localdive[macos]".',
                )
            ]
    return []


def _voice_checks() -> list[Check]:
    if (
        importlib.util.find_spec("sounddevice") is None
        or importlib.util.find_spec("sherpa_onnx") is None
    ):
        return [Check("Voice", False, "Voice extras are missing", 'Install "localdive[voice]".')]
    from localdive.voice import audio

    checks: list[Check] = []
    try:
        devices = audio.list_devices()
        inputs = [device for device in devices if device.inputs > 0]
        checks.append(
            Check(
                "Microphone",
                bool(inputs),
                f"{len(inputs)} input devices: {', '.join(device.name for device in inputs)}",
                "Connect a microphone and grant microphone permission to the host app.",
            )
        )
        if inputs:
            latency = audio.measure_latency(device=inputs[0].index)
            checks.append(Check("Audio latency", True, f"{latency:.1f} ms round trip"))
    except audio.AudioError as exc:
        checks.append(
            Check(
                "Audio devices",
                False,
                str(exc),
                "Start the audio service (PulseAudio or PipeWire on Linux, WASAPI on Windows), "
                "then check microphone permissions and drivers.",
            )
        )
    return checks


def doctor_checks(voice: bool = False) -> list[Check]:
    checks = [
        Check(
            "Python",
            sys.version_info >= (3, 11),
            platform.python_version(),
            "Install Python 3.11 or newer.",
        ),
        Check("Operating system", sys.platform in {"win32", "darwin", "linux"}, sys.platform),
    ]
    if sys.platform == "linux":
        wayland = bool(os.environ.get("WAYLAND_DISPLAY"))
        x11 = bool(os.environ.get("DISPLAY"))
        if wayland:
            display = "Wayland with X11 input limits"
        else:
            display = "X11" if x11 else "No display detected"
        checks.append(
            Check(
                "Display",
                x11 or wayland,
                display,
                "Use an X11 session or XWayland, and set DISPLAY.",
            )
        )
    checks.extend(_permission_checks())
    runtimes = detect_runtimes()
    if runtimes:
        for runtime in runtimes:
            models = ", ".join(runtime.models) or "No models"
            checks.append(Check(f"Runtime {runtime.runtime}", True, models))
    else:
        checks.append(
            Check(
                "Local runtime",
                False,
                "No server detected",
                "Start Ollama or an OpenAI-compatible local server.",
            )
        )

    try:
        config = load_config()
        ollama = next((item for item in runtimes if item.runtime == "ollama"), None)
        for role in ("brain", "eyes"):
            model = config[role]["model"]
            present = ollama is not None and model in ollama.models
            checks.append(
                Check(
                    f"Model {role}",
                    present,
                    model if present else f"{model} is not installed",
                    f"Run 'localdive models pull {config['profile']}'.",
                )
            )
    except (OSError, ValueError, KeyError) as exc:
        checks.append(Check("Configuration", False, str(exc), "Run 'localdive setup'."))

    for name, module, extra in (
        ("MCP", "mcp", ""),
        ("Overlay", "PySide6", "ui"),
        ("Voice runtime", "sherpa_onnx", "voice"),
    ):
        if name == "Overlay":
            checks.append(_overlay_check())
            continue
        installed = importlib.util.find_spec(module) is not None
        optional = bool(extra)
        checks.append(
            Check(
                name,
                installed or optional,
                "Installed" if installed else f"Optional extra {extra} is not installed",
                f'Install "localdive[{extra}]".' if extra else "Reinstall localdive.",
            )
        )
    if voice:
        checks.extend(_voice_checks())
    return checks


@app.command()
def doctor(voice: bool = typer.Option(False, "--voice")) -> None:
    """Check local runtimes, models, permissions, and optional voice devices."""
    for check in doctor_checks(voice):
        line = f"{'OK' if check.ok else 'FIX'} {check.name}: {check.detail}"
        show_fix = (
            not check.ok or check.detail.startswith("Optional") or check.name == "Windows input"
        )
        if check.fix and show_fix:
            line += f" Fix: {check.fix}"
        typer.echo(line)


@models_app.command("list")
def models_list() -> None:
    """List available profiles and models installed in local runtimes."""
    for name, profile in available_profiles().items():
        verified = all(
            profile[section].get("verified", False) for section in ("brain", "eyes", "stt", "tts")
        )
        typer.echo(
            f"{name}: brain={profile['brain']['model']} eyes={profile['eyes']['model']} "
            f"verified={str(verified).lower()}"
        )
    for runtime in detect_runtimes():
        typer.echo(f"Installed at {runtime.runtime}: {', '.join(runtime.models) or 'no models'}")


@models_app.command("pull")
def models_pull(profile: str) -> None:
    """Install and select every model in a profile."""
    _pull_models(profile)
    save_config(profile_config(profile))
    typer.echo(f"Installed and selected {profile}")


@config_app.command("path")
def config_path_command() -> None:
    """Print the configuration file path."""
    typer.echo(str(config_path()))


@config_app.command("show")
def config_show() -> None:
    """Print the effective configuration."""
    import tomli_w

    typer.echo(tomli_w.dumps(load_config()), nl=False)


@config_app.command("edit")
def config_edit() -> None:
    """Open the configuration file in your editor."""
    path = config_path()
    if not path.exists():
        save_config(load_config(), path)
    editor = shlex.split(os.environ.get("EDITOR", "vi"))
    result = subprocess.run([*editor, str(path)], check=False)
    if result.returncode:
        raise typer.Exit(result.returncode)


@app.command()
def version() -> None:
    """Print the localdive version."""
    typer.echo(__version__)


def main() -> None:
    app(prog_name="localdive")
