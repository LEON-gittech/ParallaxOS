from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Any

import numpy as np
from platformdirs import user_data_dir

from localdive import __version__
from localdive.a11y.types import ElementSource
from localdive.agent.decision import DecisionLoop
from localdive.agent.loop import AgentLoop
from localdive.config import load_config, resolve_decider
from localdive.decide.types import Decider
from localdive.events import EventBus
from localdive.grounding.grounder import VLMLocator, adapter_for
from localdive.interfaces import STT, TTS, Actuator, Brain, Grounder, Overlay, Point, Screen, Shot
from localdive.perception.screen import (
    MSSScreen,
    active_window,
    downscale,
    png_base64,
)
from localdive.providers.openai_compat import OpenAICompatBrain
from localdive.safety.killswitch import KillSwitch
from localdive.safety.policy import SafetyPolicy

_RUNTIME_URLS = {
    "ollama": "http://127.0.0.1:11434/v1",
    "lmstudio": "http://127.0.0.1:1234/v1",
    "llama.cpp": "http://127.0.0.1:8080/v1",
    "mlx-vlm": "http://127.0.0.1:8080/v1",
    "vllm": "http://127.0.0.1:8000/v1",
}


class _UnavailableGrounder:
    def locate(self, shot: Shot, target: str) -> Point:
        return Point(0, 0, found=False, note="No vision model is configured")


class Runtime:
    def __init__(
        self,
        config: dict[str, Any],
        *,
        screen: Screen | None = None,
        actuator: Actuator | None = None,
        brain: Brain | None = None,
        grounder: Grounder | None = None,
        overlay: Overlay | None = None,
        tts: TTS | None = None,
        stt: STT | None = None,
        listener: Callable[[float], tuple[np.ndarray, int]] | None = None,
        bus: EventBus | None = None,
        stop: KillSwitch | None = None,
        decider: Decider | None = None,
        elements: ElementSource | None = None,
    ) -> None:
        self.config = config
        self.bus = bus or EventBus()
        self.stop = stop or KillSwitch()
        self.screen = screen or MSSScreen()
        self.overlay = overlay
        self.tts = tts
        self.stt = stt
        self.listener = listener
        self._actuator = actuator
        self._brain = brain
        self._grounder = grounder
        self._decider = decider
        self._elements = elements

    def get_actuator(self) -> Actuator:
        if self._actuator is None:
            from localdive.actions.input import PynputActuator

            self._actuator = PynputActuator(stop=self.stop)
        return self._actuator

    def get_brain(self) -> Brain:
        if self._brain is None:
            self._brain = self._make_brain(self.config.get("brain", {}))
        return self._brain

    def get_optional_brain(self) -> Brain | None:
        if self._brain is None and not self.config.get("brain", {}).get("model"):
            return None
        return self.get_brain()

    def get_grounder(self) -> Grounder:
        if self._grounder is None:
            eyes = self.config.get("eyes", {})
            if eyes:
                brain = self._make_brain(eyes)
                adapter = adapter_for(str(eyes.get("adapter", "generic-json")))
            else:
                optional_brain = self.get_optional_brain()
                if optional_brain is None:
                    self._grounder = _UnavailableGrounder()
                    return self._grounder
                brain = optional_brain
                adapter = adapter_for("generic-json")
            self._grounder = VLMLocator(brain, adapter, int(self.config.get("max_side", 1280)))
        return self._grounder

    def get_decider(self) -> Decider:
        if self._decider is None:
            from localdive.decide import make_decider

            self._decider = make_decider(resolve_decider(self.config))
        return self._decider

    def get_elements(self) -> ElementSource:
        if self._elements is None:
            from localdive.a11y import make_source

            self._elements = make_source()
        return self._elements

    @staticmethod
    def _make_brain(settings: dict[str, Any]) -> Brain:
        model = settings.get("model")
        if not model:
            raise RuntimeError("No local model is configured. Run 'localdive setup' first.")
        runtime = str(settings.get("runtime", "ollama"))
        base_url = str(settings.get("base_url") or _RUNTIME_URLS.get(runtime, ""))
        if not base_url:
            raise RuntimeError(f"No endpoint is configured for runtime {runtime}")
        return OpenAICompatBrain(
            base_url,
            str(model),
            vision=bool(settings.get("vision", True)),
            timeout=float(settings.get("timeout", 60.0)),
        )


_runtime: Runtime | None = None
_config: dict[str, Any] | None = None
_risk_allowed: ContextVar[bool] = ContextVar("risk_allowed", default=False)
_task_confirmer: ContextVar[Callable[[str], bool] | None] = ContextVar(
    "task_confirmer",
    default=None,
)


def configure(config: dict[str, Any]) -> None:
    global _config, _runtime
    _config = config
    _runtime = None


def use_runtime(runtime: Runtime) -> None:
    global _runtime
    _runtime = runtime


def attach_overlay(overlay: Overlay) -> None:
    _get_runtime().overlay = overlay


def attach_voice(
    *,
    tts: TTS | None = None,
    stt: STT | None = None,
    listener: Callable[[float], tuple[np.ndarray, int]] | None = None,
) -> None:
    runtime = _get_runtime()
    runtime.tts = tts
    runtime.stt = stt
    runtime.listener = listener


def _get_runtime() -> Runtime:
    global _runtime
    if _runtime is None:
        _runtime = Runtime(_config if _config is not None else load_config())
    return _runtime


def _policy(runtime: Runtime) -> SafetyPolicy:
    return SafetyPolicy(
        yolo=bool(
            runtime.config.get("allow_risky") or runtime.config.get("yolo") or _risk_allowed.get()
        ),
        dry_run=bool(runtime.config.get("dry_run")),
    )


def _authorize(action: str, arguments: dict[str, Any]) -> str | None:
    runtime = _get_runtime()
    policy = _policy(runtime)
    if policy.dry_run:
        return None
    decision = policy.evaluate(action, arguments, active_window().title)
    if not decision.confirmation_required:
        return None
    prompt = f"Allow {action}? {decision.reason}"
    runtime.bus.emit("confirm_request", prompt=prompt, action=action, arguments=arguments)
    confirmer = _task_confirmer.get()
    approved = (
        confirmer(prompt)
        if confirmer is not None
        else runtime.overlay.ask_confirm(prompt)
        if runtime.overlay is not None
        else False
    )
    runtime.bus.emit("confirm_reply", approved=approved, action=action)
    if approved:
        return None
    return (
        "Risky action refused. Confirm it through the overlay or MCP client, "
        "or allow risky actions explicitly."
    )


@contextmanager
def _approved_risk() -> Iterator[None]:
    token = _risk_allowed.set(True)
    try:
        yield
    finally:
        _risk_allowed.reset(token)


@contextmanager
def _with_task_confirmer(confirmer: Callable[[str], bool]) -> Iterator[None]:
    token = _task_confirmer.set(confirmer)
    try:
        yield
    finally:
        _task_confirmer.reset(token)


def _resolve(
    target: str | None,
    x: int | None = None,
    y: int | None = None,
) -> Point:
    runtime = _get_runtime()
    if target:
        point = runtime.get_grounder().locate(runtime.screen.capture(), target)
        runtime.bus.emit("point", point=point, target=target, note=point.note)
        if not point.found:
            raise RuntimeError(f"Cannot find {target}")
        return point
    if x is None or y is None:
        raise ValueError("Provide a target or both x and y coordinates")
    return Point(x, y)


def _show_point(point: Point, label: str) -> None:
    runtime = _get_runtime()
    if runtime.overlay is not None:
        runtime.overlay.show_point(point, label)


def screenshot(monitor: int | None = None, max_side: int = 1280) -> dict[str, Any]:
    try:
        shot = _get_runtime().screen.capture(monitor)
        image, _ = downscale(shot.image, max_side)
        return {
            "ok": True,
            "png_base64": png_base64(image),
            "width": image.width,
            "height": image.height,
            "monitor": shot.monitor,
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def locate(target: str) -> dict[str, Any]:
    try:
        point = _resolve(target)
        return {
            "ok": True,
            "x": point.x,
            "y": point.y,
            "found": point.found,
            "box": point.box,
            "note": point.note,
        }
    except Exception as exc:
        return {"ok": False, "found": False, "error": str(exc)}


def click(
    target: str | None = None,
    x: int | None = None,
    y: int | None = None,
    button: str = "left",
    double: bool = False,
) -> dict[str, Any]:
    arguments = {"target": target, "x": x, "y": y, "button": button, "double": double}
    try:
        refusal = _authorize("click", arguments)
        if refusal:
            return {"ok": False, "error": refusal}
        point = _resolve(target, x, y)
        _show_point(point, "Would click" if _policy(_get_runtime()).dry_run else "Click")
        if not _policy(_get_runtime()).dry_run:
            _get_runtime().get_actuator().click(point.x, point.y, button, double)
        _get_runtime().bus.emit("action", action="click", arguments=arguments, status="done")
        return {"ok": True, "x": point.x, "y": point.y, "button": button, "double": double}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def type_text(text: str, target: str | None = None, enter: bool = False) -> dict[str, Any]:
    arguments = {"text": text, "target": target, "enter": enter}
    try:
        refusal = _authorize("type_text", arguments)
        if refusal:
            return {"ok": False, "error": refusal}
        runtime = _get_runtime()
        if target:
            point = _resolve(target)
            _show_point(point, "Would type here" if _policy(runtime).dry_run else "Type here")
            if not _policy(runtime).dry_run:
                runtime.get_actuator().click(point.x, point.y)
        if not _policy(runtime).dry_run:
            runtime.get_actuator().type_text(text)
            if enter:
                runtime.get_actuator().press_keys(["enter"])
        runtime.bus.emit("action", action="type_text", arguments=arguments, status="done")
        return {"ok": True, "characters": len(text), "enter": enter}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def press_keys(keys: list[str]) -> dict[str, Any]:
    arguments = {"keys": keys}
    try:
        refusal = _authorize("press_keys", arguments)
        if refusal:
            return {"ok": False, "error": refusal}
        if not _policy(_get_runtime()).dry_run:
            _get_runtime().get_actuator().press_keys(keys)
        _get_runtime().bus.emit("action", action="press_keys", arguments=arguments, status="done")
        return {"ok": True, "keys": keys}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def scroll(direction: str, amount: int = 5, target: str | None = None) -> dict[str, Any]:
    arguments = {"direction": direction, "amount": amount, "target": target}
    try:
        refusal = _authorize("scroll", arguments)
        if refusal:
            return {"ok": False, "error": refusal}
        point = _resolve(target) if target else None
        if point:
            _show_point(point, "Scroll")
        if not _policy(_get_runtime()).dry_run:
            _get_runtime().get_actuator().scroll(
                direction,
                amount,
                point.x if point else None,
                point.y if point else None,
            )
        _get_runtime().bus.emit("action", action="scroll", arguments=arguments, status="done")
        return {"ok": True, "direction": direction, "amount": amount}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def open(what: str) -> dict[str, Any]:
    arguments = {"what": what}
    try:
        refusal = _authorize("open", arguments)
        if refusal:
            return {"ok": False, "error": refusal}
        if not _policy(_get_runtime()).dry_run:
            from localdive.actions.apps import open_target

            open_target(what)
        _get_runtime().bus.emit("action", action="open", arguments=arguments, status="done")
        return {"ok": True, "what": what}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def point(target: str, note: str = "") -> dict[str, Any]:
    try:
        runtime = _get_runtime()
        found = _resolve(target)
        if runtime.overlay is None:
            return {"ok": False, "error": "The overlay is not running"}
        runtime.overlay.show_point(found, note)
        return {"ok": True, "x": found.x, "y": found.y, "note": note}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def say(text: str) -> dict[str, Any]:
    try:
        runtime = _get_runtime()
        if runtime.tts is None and runtime.overlay is None:
            return {"ok": False, "error": 'Voice support is missing. Install "localdive[voice]".'}
        runtime.bus.emit("say", text=text)
        if runtime.tts is not None:
            runtime.tts.speak(text)
        return {"ok": True, "text": text}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def listen(seconds: float = 8.0) -> dict[str, Any]:
    try:
        runtime = _get_runtime()
        if runtime.stt is None or runtime.listener is None:
            return {"ok": False, "error": 'Voice support is missing. Install "localdive[voice]".'}
        audio, sample_rate = runtime.listener(seconds)
        transcript = runtime.stt.transcribe(audio, sample_rate)
        runtime.bus.emit("transcript", text=transcript)
        return {"ok": True, "text": transcript, "seconds": seconds}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def run_task(goal: str, mode: str = "do", max_steps: int = 25) -> dict[str, Any]:
    try:
        runtime = _get_runtime()
        default_log = Path(user_data_dir("localdive")) / "actions.jsonl"
        log_path = Path(str(runtime.config.get("action_log") or default_log))
        planner = str(runtime.config.get("planner", "decision"))
        if planner not in {"decision", "llm"}:
            raise ValueError("planner must be 'decision' or 'llm'")
        if planner == "llm" and mode != "auto":
            loop: AgentLoop | DecisionLoop = AgentLoop(
                runtime.get_brain(),
                runtime.screen,
                runtime.get_grounder(),
                runtime.get_actuator(),
                overlay=runtime.overlay,
                confirm=_task_confirmer.get(),
                tts=runtime.tts,
                bus=runtime.bus,
                policy=_policy(runtime),
                stop=runtime.stop,
                max_side=int(runtime.config.get("max_side", 1280)),
                log_path=log_path,
            )
        else:
            loop = DecisionLoop(
                runtime.get_decider(),
                runtime.get_elements(),
                runtime.screen,
                runtime.get_grounder(),
                runtime.get_actuator(),
                brain=runtime.get_optional_brain(),
                overlay=runtime.overlay,
                confirm=_task_confirmer.get(),
                tts=runtime.tts,
                bus=runtime.bus,
                policy=_policy(runtime),
                stop=runtime.stop,
                act_min_confidence=float(runtime.config.get("act_min_confidence", 0.6)),
                max_side=int(runtime.config.get("max_side", 1280)),
                log_path=log_path,
            )
        result = loop.run(goal, mode, max_steps)
        response: dict[str, Any] = {
            "ok": result.ok,
            "summary": result.summary,
            "steps": result.steps,
            "reason": result.reason,
        }
        if not result.ok:
            response["error"] = result.summary
        return response
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def status() -> dict[str, Any]:
    try:
        runtime = _get_runtime()
        return {
            "ok": True,
            "version": __version__,
            "profile": runtime.config.get("profile"),
            "stopped": runtime.stop.stopped,
            "overlay": runtime.overlay is not None,
            "voice": runtime.tts is not None,
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
