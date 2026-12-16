import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from localdive.actions.apps import open_target
from localdive.agent.prompts import system_prompt
from localdive.agent.tools import normalize_mode, tool_names, tool_schemas
from localdive.events import EventBus
from localdive.interfaces import (
    TTS,
    Actuator,
    Brain,
    BrainReply,
    Grounder,
    Overlay,
    Point,
    Screen,
    Shot,
)
from localdive.perception.screen import WindowInfo, active_window, downscale
from localdive.providers.openai_compat import vision_message
from localdive.safety.killswitch import KillSwitch, StoppedError
from localdive.safety.policy import SafetyPolicy


class ActionParseError(ValueError):
    pass


class TargetNotFound(RuntimeError):
    pass


@dataclass(frozen=True)
class ToolCall:
    name: str
    arguments: dict[str, Any]
    call_id: str = ""


@dataclass(frozen=True)
class AgentResult:
    ok: bool
    summary: str
    steps: int
    reason: str = ""


def _json_value(text: str) -> Any:
    starts = [index for index in (text.find("{"), text.find("[")) if index >= 0]
    if not starts:
        raise ActionParseError("No JSON action was found")
    try:
        value, _ = json.JSONDecoder().raw_decode(text[min(starts) :])
    except ValueError as exc:
        raise ActionParseError(f"Malformed JSON action: {exc}") from exc
    return value


def parse_json_calls(text: str) -> list[ToolCall]:
    value = _json_value(text)
    if isinstance(value, dict) and "actions" in value:
        value = value["actions"]
    items = value if isinstance(value, list) else [value]
    calls: list[ToolCall] = []
    for item in items:
        if not isinstance(item, dict):
            raise ActionParseError("Each action must be a JSON object")
        name = item.get("action", item.get("name", item.get("tool")))
        arguments = item.get("arguments", item.get("args"))
        if arguments is None:
            arguments = {
                key: value
                for key, value in item.items()
                if key not in {"action", "name", "tool", "id"}
            }
        if not isinstance(name, str) or not isinstance(arguments, dict):
            raise ActionParseError("An action needs a name and an arguments object")
        calls.append(ToolCall(name, arguments, str(item.get("id", ""))))
    if not calls:
        raise ActionParseError("The action list is empty")
    return calls


def reply_calls(reply: BrainReply) -> list[ToolCall]:
    if reply.tool_calls:
        calls: list[ToolCall] = []
        for raw in reply.tool_calls:
            function = raw.get("function")
            if not isinstance(function, dict):
                raise ActionParseError("Invalid native tool call")
            name = function.get("name")
            arguments = function.get("arguments", {})
            if isinstance(arguments, str):
                try:
                    arguments = json.loads(arguments)
                except ValueError as exc:
                    raise ActionParseError(f"Malformed tool arguments: {exc}") from exc
            if not isinstance(name, str) or not isinstance(arguments, dict):
                raise ActionParseError("Invalid native tool call")
            calls.append(ToolCall(name, arguments, str(raw.get("id", ""))))
        return calls
    if reply.content is None:
        raise ActionParseError("The model returned no action")
    return parse_json_calls(reply.content)


class AgentLoop:
    def __init__(
        self,
        brain: Brain,
        screen: Screen,
        grounder: Grounder,
        actuator: Actuator,
        *,
        overlay: Overlay | None = None,
        confirm: Callable[[str], bool] | None = None,
        tts: TTS | None = None,
        bus: EventBus | None = None,
        policy: SafetyPolicy | None = None,
        stop: KillSwitch | None = None,
        max_side: int = 1280,
        vision: bool | None = None,
        sleep: Callable[[float], None] = time.sleep,
        window_info: Callable[[], WindowInfo] = active_window,
        log_path: Path | None = None,
    ) -> None:
        self.brain = brain
        self.screen = screen
        self.grounder = grounder
        self.actuator = actuator
        self.overlay = overlay
        self.confirm = confirm
        self.tts = tts
        self.bus = bus or EventBus()
        self.policy = policy or SafetyPolicy()
        self.stop = stop or KillSwitch()
        self.stop.bind(self.bus)
        self.max_side = max_side
        self.vision = vision
        self._sleep = sleep
        self._window_info = window_info
        self._log_path = log_path
        self._history: list[str] = []
        self._grounding_notes: list[str] = []
        self._shot: Shot | None = None

    def run(self, goal: str, mode: str = "do", max_steps: int = 25) -> AgentResult:
        normalized = normalize_mode(mode)
        if not goal.strip():
            raise ValueError("A goal is required")
        if max_steps < 1:
            raise ValueError("max_steps must be positive")
        self.stop.reset()
        self._history = []
        self._grounding_notes = []
        failures = 0
        schemas = tool_schemas(normalized)
        allowed = tool_names(normalized)

        for step in range(1, max_steps + 1):
            try:
                self.stop.check()
                self.bus.emit("status", status="Thinking")
                self.bus.emit("step", step=step, max_steps=max_steps)
                if self.overlay is not None:
                    self.overlay.clear()
                shot = self.screen.capture()
                self._shot = shot
                model_image, _ = downscale(shot.image, self.max_side)
                window = self._window_info()
                active = " ".join(part for part in (window.app, window.title) if part)
                recent = "\n".join(self._history[-6:]) or "No actions yet."
                grounding = "\n".join(self._grounding_notes[-6:]) or "No grounding yet."
                prompt = (
                    f"Goal: {goal}\nActive window: {active or 'Unavailable'}\n"
                    f"Recent actions:\n{recent}\nGrounder notes:\n{grounding}"
                )
                use_vision = (
                    getattr(self.brain, "vision", True) if self.vision is None else self.vision
                )
                message = vision_message(prompt, model_image) if use_vision else {
                    "role": "user",
                    "content": prompt,
                }
                reply = self.brain.step(
                    [{"role": "system", "content": system_prompt(normalized)}, message],
                    schemas,
                )
                calls = reply_calls(reply)
            except StoppedError:
                return self._finish(False, "Task stopped", step - 1)
            except Exception as exc:
                failures += 1
                self._record_failure(f"Could not get a valid action: {exc}", step)
                if failures >= 3:
                    return self._finish(False, "Stopped after three failures", step, str(exc))
                continue

            for call in calls:
                try:
                    self.stop.check()
                    self._validate_call(call, normalized, allowed)
                    if call.name == "done":
                        summary = str(call.arguments["summary"])
                        self._emit_action("done", call.name, call.arguments, step)
                        return self._finish(True, summary, step)
                    if call.name == "fail":
                        reason = str(call.arguments["reason"])
                        self._emit_action("failed", call.name, call.arguments, step)
                        return self._finish(False, reason, step, reason)

                    decision = self.policy.evaluate(
                        call.name,
                        call.arguments,
                        active,
                    )
                    if decision.confirmation_required and not self.policy.dry_run:
                        prompt = f"Allow {call.name}? {decision.reason}"
                        self.bus.emit(
                            "confirm_request",
                            prompt=prompt,
                            action=call.name,
                            arguments=call.arguments,
                        )
                        approved = self._confirm(prompt)
                        self.bus.emit("confirm_reply", approved=approved, action=call.name)
                        if not approved:
                            self._emit_action("denied", call.name, call.arguments, step)
                            self._history.append(f"{call.name}: denied by user")
                            continue

                    self._emit_action("planned", call.name, call.arguments, step)
                    summary = self._execute(call)
                    self._emit_action("done", call.name, call.arguments, step)
                    self._history.append(summary)
                    failures = 0
                except StoppedError:
                    return self._finish(False, "Task stopped", step)
                except Exception as exc:
                    failures += 1
                    self._emit_action("error", call.name, call.arguments, step, str(exc))
                    self._record_failure(f"{call.name} failed: {exc}", step)
                    if failures >= 3:
                        return self._finish(False, "Stopped after three failures", step, str(exc))

        return self._finish(False, f"Reached the {max_steps}-step limit", max_steps)

    def _validate_call(self, call: ToolCall, mode: str, allowed: set[str]) -> None:
        if call.name not in allowed:
            raise ActionParseError(f"Tool {call.name} is unavailable in {mode} mode")
        schema = next(
            tool["function"]["parameters"]
            for tool in tool_schemas(mode)
            if tool["function"]["name"] == call.name
        )
        missing = [name for name in schema["required"] if name not in call.arguments]
        unknown = set(call.arguments) - set(schema["properties"])
        if missing or unknown:
            detail = f"missing={missing}, unknown={unknown}"
            raise ActionParseError(f"Invalid arguments for {call.name}: {detail}")

    def _confirm(self, prompt: str) -> bool:
        if self.confirm is not None:
            return self.confirm(prompt)
        if self.overlay is None:
            return False
        return self.overlay.ask_confirm(prompt)

    def _locate(self, target: str) -> Point:
        if self._shot is None:
            raise RuntimeError("No screenshot is available")
        point = self.grounder.locate(self._shot, target)
        self.bus.emit("point", point=point, target=target, note=point.note)
        note = point.note or ("Located" if point.found else "Target not found")
        location = f" at ({point.x}, {point.y})" if point.found else ""
        self._grounding_notes.append(f"{target}: {note}{location}")
        if not point.found:
            raise TargetNotFound(f"Cannot find {target}")
        return point

    def _show(self, point: Point, label: str) -> None:
        if self.overlay is not None:
            self.overlay.show_point(point, label)

    def _execute(self, call: ToolCall) -> str:
        name = call.name
        args = call.arguments
        dry_run = self.policy.dry_run

        if name == "click":
            point = self._locate(str(args["target"]))
            self._show(point, "Would click" if dry_run else "Click")
            if not dry_run:
                self.actuator.click(
                    point.x,
                    point.y,
                    button=str(args.get("button", "left")),
                    double=bool(args.get("double", False)),
                )
            return f"click {args['target']}: {'previewed' if dry_run else 'done'}"

        if name == "type_text":
            if args.get("target"):
                point = self._locate(str(args["target"]))
                self._show(point, "Would type here" if dry_run else "Type here")
                if not dry_run:
                    self.actuator.click(point.x, point.y)
            if not dry_run:
                self.actuator.type_text(str(args["text"]))
                if args.get("enter"):
                    self.actuator.press_keys(["enter"])
            return f"type_text: {'previewed' if dry_run else 'done'}"

        if name == "press_keys":
            if not dry_run:
                self.actuator.press_keys([str(key) for key in args["keys"]])
            return f"press_keys {args['keys']}: {'previewed' if dry_run else 'done'}"

        if name == "scroll":
            point = self._locate(str(args["target"])) if args.get("target") else None
            if point is not None:
                self._show(point, "Would scroll" if dry_run else "Scroll")
            if not dry_run:
                self.actuator.scroll(
                    str(args["direction"]),
                    int(args.get("amount", 5)),
                    point.x if point else None,
                    point.y if point else None,
                )
            return f"scroll {args['direction']}: {'previewed' if dry_run else 'done'}"

        if name == "drag":
            start = self._locate(str(args["from_target"]))
            end = self._locate(str(args["to_target"]))
            self._show(end, "Would drag here" if dry_run else "Drag here")
            if not dry_run:
                self.actuator.drag((start.x, start.y), (end.x, end.y))
            return f"drag: {'previewed' if dry_run else 'done'}"

        if name == "open":
            if not dry_run:
                open_target(str(args["what"]))
            return f"open {args['what']}: {'previewed' if dry_run else 'done'}"

        if name == "point":
            point = self._locate(str(args["target"]))
            self._show(point, str(args.get("note", "")))
            return f"point {args['target']}: done"

        if name == "wait":
            if not dry_run:
                remaining = float(args["seconds"])
                while remaining > 0:
                    self.stop.check()
                    delay = min(0.1, remaining)
                    self._sleep(delay)
                    remaining -= delay
            return f"wait {args['seconds']}: done"

        if name == "say":
            if not dry_run:
                self.bus.emit("say", text=str(args["text"]))
                if self.tts is not None:
                    self.tts.speak(str(args["text"]))
            return f"say: {args['text']}"

        if name == "ask_user":
            question = str(args["question"])
            self.bus.emit("confirm_request", prompt=question, action=name, arguments=args)
            answer = self._confirm(question)
            self.bus.emit("confirm_reply", approved=answer, action=name)
            return f"ask_user: {'yes' if answer else 'no'}"

        raise ActionParseError(f"Unknown tool: {name}")

    def _record_failure(self, message: str, step: int) -> None:
        self._history.append(message)
        self.bus.emit("error", error=message, step=step)

    def _emit_action(
        self,
        status: str,
        action: str,
        arguments: dict[str, Any],
        step: int,
        error: str = "",
    ) -> None:
        self.bus.emit(
            "action",
            status=status,
            action=action,
            arguments=arguments,
            step=step,
            error=error,
        )
        if self._log_path is None:
            return
        logged = dict(arguments)
        if "text" in logged:
            logged["text"] = "[text omitted]"
        record = {
            "time": datetime.now(timezone.utc).isoformat(),
            "status": status,
            "action": action,
            "arguments": logged,
            "step": step,
            "error": error,
        }
        self._log_path.parent.mkdir(parents=True, exist_ok=True)
        with self._log_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")

    def _finish(self, ok: bool, summary: str, steps: int, reason: str = "") -> AgentResult:
        self.bus.emit("status", status="Done" if ok else "Stopped")
        self.bus.emit("done", ok=ok, summary=summary, steps=steps, reason=reason)
        return AgentResult(ok=ok, summary=summary, steps=steps, reason=reason)
