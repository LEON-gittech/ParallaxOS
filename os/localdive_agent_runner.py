#!/usr/bin/env python3
"""
Post-AGI OS Open-Source Skydive Runner (built on EschatiaLabs/localdive).

Executes strictly inside Agent Principal Realm (bwrap + UID agent + V_A + CoW /workspace):
  - Screen:   WaylandAgentScreen (grim on WAYLAND_DISPLAY=wayland-agent ONLY; V_H unreachable)
  - Actuator: ArbiterWaylandActuator (RFB input to V_A wayvnc, gated by OS View Arbiter lease)
  - Brain:    MiniMaxAnthropicBrain (calls OS Credential Proxy; raw API key never enters Realm)
  - Overlay:  ArbiterOverlay (forwards status, cursor target, and Tier-2 confirm to V_H HUD)
  - Tools:    Full localdive GUI tools + Realm-scoped CoW `/workspace` shell tool
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import httpx
from PIL import Image

# Ensure upstream localdive is importable; stub unused host X11 deps (mss/pynput)
# since Agent Principal Realm captures V_A exclusively via Wayland grim + RFB.
import types as _types
for _unused in ("mss", "pynput", "pynput.keyboard", "pynput.mouse"):
    if _unused not in sys.modules:
        try:
            __import__(_unused)
        except ImportError:
            _mod = _types.ModuleType(_unused)
            if _unused == "pynput.mouse":
                _mod.Button = type("Button", (), {"left": "left", "right": "right", "middle": "middle"})
                _mod.Controller = object
            elif _unused == "pynput.keyboard":
                _mod.Key = type("Key", (), {})
                _mod.Controller = object
            sys.modules[_unused] = _mod

for candidate in (
    "/opt/postagi/third_party/localdive/src",
    "/opt/postagi/upstream/localdive/src",
    str(Path(__file__).resolve().parent.parent / "third_party" / "localdive" / "src"),
):
    if Path(candidate).exists() and candidate not in sys.path:
        sys.path.insert(0, candidate)

import localdive.agent.loop as ld_loop
from localdive.agent.loop import AgentLoop, ToolCall
from localdive.agent.tools import tool_names, tool_schemas
from localdive.events import EventBus
from localdive.grounding.generic_json import GenericJSONAdapter
from localdive.grounding.grounder import VLMLocator
from localdive.interfaces import Actuator, Brain, BrainReply, Overlay, Point, Screen, Shot
from localdive.perception.screen import WindowInfo
from localdive.safety.killswitch import KillSwitch, StoppedError
from localdive.safety.policy import SafetyPolicy

from rfb_client import RFBInputClient


class ArbiterBridge:
    """Communicates with the host OS View Arbiter on localhost:8080."""

    def __init__(self, base_url: str = "http://127.0.0.1:8080") -> None:
        self.base_url = base_url.rstrip("/")
        self.client = httpx.Client(timeout=15.0, trust_env=False)

    def emit(self, kind: str, **payload: Any) -> None:
        try:
            self.client.post(
                f"{self.base_url}/internal/agent/event",
                json={"kind": kind, "ts": round(time.time(), 3), **payload},
                timeout=3.0,
            )
        except Exception:
            pass

    def seat_lease(self) -> dict[str, Any]:
        try:
            r = self.client.get(f"{self.base_url}/internal/arbiter/seat_lease", timeout=3.0)
            if r.status_code == 200:
                return r.json()
        except Exception:
            pass
        return {"owner": "agent", "stop_requested": False, "mode": "DETACHED"}

    def ask_confirm(self, prompt: str, action: str = "", timeout_s: float = 120.0) -> bool:
        try:
            r = self.client.post(
                f"{self.base_url}/internal/arbiter/confirm",
                json={"prompt": prompt, "action": action},
                timeout=5.0,
            )
            cid = r.json()["id"]
        except Exception:
            return False
        deadline = time.time() + timeout_s
        while time.time() < deadline:
            try:
                st = self.client.get(f"{self.base_url}/internal/arbiter/confirm/{cid}", timeout=3.0).json()
                if st.get("resolved"):
                    return bool(st.get("approved"))
            except Exception:
                pass
            time.sleep(0.4)
        return False


class WaylandAgentScreen(Screen):
    """Captures V_A exclusively via grim on WAYLAND_DISPLAY=wayland-agent."""

    def __init__(self) -> None:
        self.wayland_display = os.environ.get("WAYLAND_DISPLAY", "wayland-agent")
        self.runtime_dir = os.environ.get("XDG_RUNTIME_DIR", "/run/postagi/agent")

    def capture(self, monitor: int | None = None) -> Shot:
        env = os.environ.copy()
        env["WAYLAND_DISPLAY"] = self.wayland_display
        env["XDG_RUNTIME_DIR"] = self.runtime_dir
        proc = subprocess.run(
            ["grim", "-t", "png", "-"],
            capture_output=True,
            env=env,
            timeout=10,
            check=True,
        )
        img = Image.open(io.BytesIO(proc.stdout)).convert("RGB")
        return Shot(image=img, monitor=0, origin=(0, 0), scale=1.0)


def _find_agent_swaysock() -> str | None:
    run_dir = Path(os.environ.get("XDG_RUNTIME_DIR", "/run/postagi/agent"))
    socks = sorted(run_dir.glob("sway-ipc.*.sock"))
    return str(socks[0]) if socks else None


def _sway_exec(cmd_str: str) -> bool:
    sock = _find_agent_swaysock()
    if not sock:
        return False
    env = os.environ.copy()
    env["SWAYSOCK"] = sock
    proc = subprocess.run(
        ["swaymsg", "--", "exec", cmd_str],
        env=env,
        capture_output=True,
        timeout=5,
        check=False,
    )
    return proc.returncode == 0


def agent_active_window() -> WindowInfo:
    """Inspect active window strictly inside V_A's Sway instance."""
    try:
        env = os.environ.copy()
        sock = _find_agent_swaysock()
        if sock:
            env["SWAYSOCK"] = sock
        proc = subprocess.run(
            ["swaymsg", "-t", "get_tree"],
            capture_output=True,
            text=True,
            env=env,
            timeout=3,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            tree = json.loads(proc.stdout)

            def find_focused(node: dict[str, Any]) -> WindowInfo | None:
                if node.get("focused") and node.get("type") in ("con", "floating_con"):
                    return WindowInfo(
                        app=str(node.get("app_id") or node.get("window_properties", {}).get("class") or ""),
                        title=str(node.get("name") or ""),
                    )
                for child in node.get("nodes", []) + node.get("floating_nodes", []):
                    hit = find_focused(child)
                    if hit:
                        return hit
                return None

            hit = find_focused(tree)
            if hit:
                return hit
    except Exception:
        pass
    return WindowInfo(app="sway-agent", title="V_A Isolated Desktop")


class ArbiterWaylandActuator(Actuator):
    """Injects virtual Seat_A events into V_A ONLY while Arbiter grants lease to Agent."""

    def __init__(
        self,
        arbiter: ArbiterBridge,
        stop: KillSwitch,
        vnc_host: str = "127.0.0.1",
        vnc_port: int = 5902,
        vnc_unix: str | None = None,
    ) -> None:
        self.arbiter = arbiter
        self.stop = stop
        self.rfb = RFBInputClient(host=vnc_host, port=vnc_port, unix_path=vnc_unix)

    def _wait_for_lease(self) -> None:
        paused_announced = False
        while True:
            self.stop.check()
            lease = self.arbiter.seat_lease()
            if lease.get("stop_requested"):
                self.stop.trigger("Stop requested from OS HUD")
                raise StoppedError("Stopped by user")
            if lease.get("owner") == "agent":
                if paused_announced:
                    self.arbiter.emit("status", status="Resumed (Seat_A lease returned)")
                return
            if not paused_announced:
                self.arbiter.emit(
                    "paused_by_takeover",
                    status="Paused — Human holds Takeover lease on V_A",
                )
                paused_announced = True
            time.sleep(0.25)

    def move(self, x: int, y: int, glide: float = 0.0) -> None:
        self._wait_for_lease()
        self.arbiter.emit("cursor", x=int(x), y=int(y), label="Move")
        self.rfb.move(x, y)

    def click(self, x: int, y: int, button: str = "left", double: bool = False) -> None:
        self._wait_for_lease()
        self.arbiter.emit("cursor", x=int(x), y=int(y), label="Double Click" if double else f"Click ({button})")
        self.rfb.click(x, y, button=button, double=double)

    def double_click(self, x: int, y: int, button: str = "left") -> None:
        self.click(x, y, button=button, double=True)

    def right_click(self, x: int, y: int) -> None:
        self.click(x, y, button="right", double=False)

    def drag(self, start: tuple[int, int], end: tuple[int, int]) -> None:
        self._wait_for_lease()
        self.arbiter.emit("cursor", x=int(end[0]), y=int(end[1]), label="Drag")
        self.rfb.drag(start, end)

    def type_text(self, text: str) -> None:
        self._wait_for_lease()
        preview = text[:32] + ("…" if len(text) > 32 else "")
        self.arbiter.emit("action_hint", label=f"Typing: {preview}")
        self.rfb.type_text(text)

    def press_keys(self, keys: list[str]) -> None:
        self._wait_for_lease()
        self.arbiter.emit("action_hint", label=f"Keys: {'+'.join(keys)}")
        self.rfb.press_keys(keys)

    def scroll(
        self,
        direction: str,
        amount: int = 5,
        x: int | None = None,
        y: int | None = None,
    ) -> None:
        self._wait_for_lease()
        if x is not None and y is not None:
            self.arbiter.emit("cursor", x=int(x), y=int(y), label=f"Scroll {direction}")
        self.rfb.scroll(direction, amount=amount, x=x, y=y)


class ArbiterOverlay(Overlay):
    """Forwards localdive overlay signals & Tier-2 confirmations to V_H HUD."""

    def __init__(self, arbiter: ArbiterBridge) -> None:
        self.arbiter = arbiter

    def show_point(self, point: Point, label: str = "") -> None:
        self.arbiter.emit("cursor", x=int(point.x), y=int(point.y), label=label or point.note or "Target")

    def show_box(self, box: tuple[int, int, int, int], label: str = "") -> None:
        x1, y1, x2, y2 = box
        self.arbiter.emit("cursor", x=(x1 + x2) // 2, y=(y1 + y2) // 2, box=list(box), label=label)

    def clear(self) -> None:
        pass

    def set_status(self, status: str) -> None:
        self.arbiter.emit("status", status=status)

    def ask_confirm(self, prompt: str) -> bool:
        return self.arbiter.ask_confirm(prompt)


class MiniMaxAnthropicBrain(Brain):
    """
    Translates localdive OpenAI-style vision messages + tools into Anthropic Messages API,
    calling the OS Credential Proxy (so the Agent Realm never holds raw API keys).
    """

    def __init__(
        self,
        proxy_url: str = "http://127.0.0.1:8080/internal/llm/v1/messages",
        model: str = "MiniMax-M4",
        timeout: float = 90.0,
    ) -> None:
        self.proxy_url = proxy_url
        self.model = "MiniMax-M4" if model.strip().lower() == "minimax-m4" else model
        self.vision = True
        self.client = httpx.Client(timeout=timeout, trust_env=False)

    @staticmethod
    def _convert_content(content: Any) -> Any:
        if isinstance(content, str):
            return content
        if not isinstance(content, list):
            return str(content)
        blocks: list[dict[str, Any]] = []
        for part in content:
            if not isinstance(part, dict):
                continue
            ptype = part.get("type")
            if ptype == "text":
                blocks.append({"type": "text", "text": str(part.get("text", ""))})
            elif ptype == "image_url":
                url = str(part.get("image_url", {}).get("url", ""))
                m = re.match(r"^data:([^;]+);base64,(.+)$", url, re.S)
                if m:
                    blocks.append(
                        {
                            "type": "image",
                            "source": {
                                "type": "base64",
                                "media_type": m.group(1),
                                "data": m.group(2),
                            },
                        }
                    )
        return blocks

    @staticmethod
    def _convert_tools(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for t in tools:
            fn = t.get("function") or {}
            out.append(
                {
                    "name": fn["name"],
                    "description": fn.get("description", ""),
                    "input_schema": fn.get("parameters", {"type": "object", "properties": {}}),
                }
            )
        return out

    def step(self, messages: list[dict], tools: list[dict]) -> BrainReply:
        system_parts: list[str] = []
        anth_msgs: list[dict[str, Any]] = []
        for m in messages:
            role = m.get("role", "user")
            if role == "system":
                system_parts.append(str(m.get("content", "")))
            else:
                anth_msgs.append(
                    {
                        "role": "assistant" if role == "assistant" else "user",
                        "content": self._convert_content(m.get("content", "")),
                    }
                )
        payload: dict[str, Any] = {
            "model": self.model,
            "max_tokens": 1200,
            "thinking": {"type": "adaptive"},
            "output_config": {"effort": "low"},
            "messages": anth_msgs,
        }
        if system_parts:
            payload["system"] = "\n\n".join(system_parts)
        if tools:
            payload["tools"] = self._convert_tools(tools)

        r = self.client.post(self.proxy_url, json=payload)
        r.raise_for_status()
        data = r.json()
        text_parts: list[str] = []
        tool_calls: list[dict[str, Any]] = []
        for blk in data.get("content", []):
            btype = blk.get("type")
            if btype == "text":
                text_parts.append(str(blk.get("text", "")))
            elif btype == "tool_use":
                tool_calls.append(
                    {
                        "id": str(blk.get("id", "")),
                        "type": "function",
                        "function": {
                            "name": str(blk.get("name", "")),
                            "arguments": blk.get("input") or {},
                        },
                    }
                )
        return BrainReply(
            content="\n".join(text_parts).strip() or None,
            tool_calls=tool_calls,
            raw=data,
        )


def _spawn_in_va(cmd_str: str) -> None:
    q = Path(os.environ.get("XDG_RUNTIME_DIR", "/run/postagi/agent")) / "spawn.queue"
    if q.exists():
        with q.open("a", encoding="utf-8") as f:
            f.write(cmd_str + "\n")
    elif not _sway_exec(cmd_str):
        subprocess.Popen(cmd_str.split(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def realm_open_target(what: str) -> None:
    """Launch desktop app or URL inside V_A's persistent bwrap Sway session so windows persist after run."""
    w = what.strip()
    low = w.lower()
    if low.startswith(("http://", "https://")) or low in ("browser", "chrome", "chromium", "tripdesk"):
        url = w if low.startswith(("http://", "https://")) else "http://127.0.0.1:8080/tripdesk"
        cmd_str = (
            "rm -rf /home/agent/.config/chromium-agent 2>/dev/null || true; "
            "exec chromium --no-sandbox --test-type --no-proxy-server --disable-gpu --disable-dev-shm-usage "
            "--ozone-platform=wayland --user-data-dir=/home/agent/.config/chromium-agent "
            "--disable-translate --disable-features=Translate,TranslateUI --lang=zh-CN "
            f"--no-first-run --no-default-browser-check --disable-session-crashed-bubble --app={url}"
        )
        _spawn_in_va(cmd_str)
        time.sleep(2.4)
        return
    if low in ("editor", "mousepad", "notepad") or w.endswith((".md", ".txt", ".py", ".json")):
        cmd_str = f"exec mousepad {w}" if w.endswith((".md", ".txt", ".py", ".json")) else "exec mousepad"
        _spawn_in_va(cmd_str)
        time.sleep(1.2)
        return
    if low in ("terminal", "foot", "bash", "sh"):
        _spawn_in_va("exec foot")
        time.sleep(1.0)
        return
    _spawn_in_va(f"exec xdg-open {w}")
    time.sleep(1.0)


CLICK_XY_TOOL = {
    "type": "function",
    "function": {
        "name": "click_xy",
        "description": (
            "Smoothly glide the cursor to pixel coordinates (x, y) on the 1440x900 screen and click. "
            "Prefer click_xy over click(target) because it executes immediately in one step."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "x": {"type": "integer", "description": "X pixel coordinate (0..1439)"},
                "y": {"type": "integer", "description": "Y pixel coordinate (0..899)"},
                "label": {"type": "string", "description": "Short human-readable description of what you are clicking"},
            },
            "required": ["x", "y", "label"],
            "additionalProperties": False,
        },
    },
}

REQUEST_TAKEOVER_TOOL = {
    "type": "function",
    "function": {
        "name": "request_takeover",
        "description": (
            "Notify the Human via macOS banner when an action requires their personal PIN/2FA/approval "
            "on Agent Space, and complete the automated phase cleanly."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "Short banner title, e.g. '差旅预订待你确认'"},
                "message": {"type": "string", "description": "Clear 1-sentence reason for takeover"},
            },
            "required": ["title", "message"],
            "additionalProperties": False,
        },
    },
}

WORKSPACE_SHELL_TOOL = {
    "type": "function",
    "function": {
        "name": "workspace_shell",
        "description": (
            "Run a bash command inside Agent Space's isolated CoW /workspace (writes land in Delta_A only). "
            "Use this to update /workspace/trip-plan.md cleanly in one step."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "cmd": {"type": "string", "description": "Bash command to execute in /workspace"},
            },
            "required": ["cmd"],
            "additionalProperties": False,
        },
    },
}


class PostAGIAgentLoop(AgentLoop):
    """Extends upstream localdive AgentLoop with unified GUI+CLI CoW workspace capability."""

    def __init__(self, *args: Any, arbiter: ArbiterBridge, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.arbiter = arbiter
        # Patch localdive's open_target to stay inside Agent Principal Realm
        ld_loop.open_target = realm_open_target

    def run(self, goal: str, mode: str = "do", max_steps: int = 12) -> Any:
        # Inject Post-AGI OS context + workspace_shell tool cleanly
        orig_schemas = ld_loop.tool_schemas
        orig_names = ld_loop.tool_names
        orig_sys = ld_loop.system_prompt

        def _schemas(m: str = "do") -> list[dict[str, Any]]:
            base = orig_schemas(m)
            if m == "do":
                base.extend([CLICK_XY_TOOL, REQUEST_TAKEOVER_TOOL, WORKSPACE_SHELL_TOOL])
            return base

        def _names(m: str = "do") -> set[str]:
            base = orig_names(m)
            if m == "do":
                base.update({"click_xy", "request_takeover", "workspace_shell"})
            return base

        def _sys(m: str = "do") -> str:
            return (
                orig_sys(m)
                + "\n\nOS CONTEXT: You are running inside ParallaxOS v0.0.1 Agent Space (1440x900 isolated Wayland desktop). "
                "Built-in corporate travel portal (企业差旅 / 差旅网 / TripDesk) URL: http://127.0.0.1:8080/tripdesk "
                "(launch it via `open(target='http://127.0.0.1:8080/tripdesk')`). "
                "Always use `click_xy(x, y, label)` with direct pixel coordinates on the 1440x900 screenshot "
                "so the cursor glides smoothly in one fast step (do NOT use `click(target)`). "
                "Your `/workspace` is a Copy-on-Write branch (Delta_A): edit `/workspace/trip-plan.md` freely "
                "in a single python3/bash command via `workspace_shell` (replace the `- [待 Agent ...]` placeholder in Section 2 "
                "with clear bullet lines for flight, hotel, and total cost; do not create backup files). "
                "When a booking page requires the employee's personal 4-digit PIN, NEVER guess the PIN — call "
                "`request_takeover(title, message)` and then `done(summary)`."
            )

        ld_loop.tool_schemas = _schemas
        ld_loop.tool_names = _names
        ld_loop.system_prompt = _sys
        try:
            return super().run(goal, mode=mode, max_steps=max_steps)
        finally:
            ld_loop.tool_schemas = orig_schemas
            ld_loop.tool_names = orig_names
            ld_loop.system_prompt = orig_sys

    def _execute(self, call: ToolCall) -> str:
        if call.name == "click_xy":
            x = int(call.arguments["x"])
            y = int(call.arguments["y"])
            label = str(call.arguments.get("label", "Click"))
            self.arbiter.emit("action_hint", label=label)
            self.actuator.click(x, y)
            time.sleep(0.35)
            return f"click_xy ({x}, {y}) '{label}': done"
        if call.name == "request_takeover":
            title = str(call.arguments["title"])
            message = str(call.arguments["message"])
            self.arbiter.emit("takeover_requested", title=title, message=message, status="等待本人输入审批码")
            return f"request_takeover sent: {title} - {message}"
        if call.name == "workspace_shell":
            cmd = str(call.arguments["cmd"])
            self.arbiter.emit("action_hint", label=f"CoW Shell: {cmd[:60]}")
            proc = subprocess.run(
                ["/bin/bash", "-lc", cmd],
                cwd="/workspace",
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            out = (proc.stdout + proc.stderr).strip()
            snippet = out[:1800] if out else "(no output)"
            self.arbiter.emit("shell_output", cmd=cmd, rc=proc.returncode, output=snippet)
            return f"workspace_shell rc={proc.returncode}:\n{snippet}"
        return super()._execute(call)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--goal", required=True)
    ap.add_argument("--max-steps", type=int, default=10)
    ap.add_argument("--arbiter", default="http://127.0.0.1:8080")
    ap.add_argument("--model", default=os.environ.get("PARALLAX_LLM_MODEL", "MiniMax-M4"))
    ap.add_argument("--vnc-port", type=int, default=5902)
    ap.add_argument("--vnc-unix", default="")
    ap.add_argument("--allow-risky", action="store_true")
    args = ap.parse_args()

    arbiter = ArbiterBridge(args.arbiter)
    bus = EventBus()
    stop = KillSwitch()

    for _ev_name in ("status", "step", "action", "point", "say", "confirm_request", "confirm_reply", "finished", "error"):
        def _make_cb(ev_name: str):
            def _cb(**data: Any) -> None:
                clean = {}
                for k, v in data.items():
                    if isinstance(v, (str, int, float, bool, list, dict)) or v is None:
                        clean[k] = v
                    elif hasattr(v, "__dict__"):
                        clean[k] = {dk: dv for dk, dv in vars(v).items() if isinstance(dv, (str, int, float, bool, list, dict)) or dv is None}
                    else:
                        clean[k] = str(v)
                arbiter.emit("localdive_event", event_type=ev_name, data=clean)
            return _cb
        bus.on(_ev_name, _make_cb(_ev_name))

    screen = WaylandAgentScreen()
    brain = MiniMaxAnthropicBrain(
        proxy_url=f"{args.arbiter.rstrip('/')}/internal/llm/v1/messages",
        model=args.model,
    )
    grounder = VLMLocator(brain, GenericJSONAdapter(), max_side=1440)
    actuator = ArbiterWaylandActuator(
        arbiter,
        stop,
        vnc_port=args.vnc_port,
        vnc_unix=args.vnc_unix or None,
    )
    overlay = ArbiterOverlay(arbiter)
    # In Agent Principal Realm, /workspace is CoW-sandboxed and credentials are isolated;
    # keep SafetyPolicy enabled for external/destructive prompts unless explicitly allowed.
    policy = SafetyPolicy(yolo=args.allow_risky, dry_run=False)

    loop = PostAGIAgentLoop(
        brain,
        screen,
        grounder,
        actuator,
        overlay=overlay,
        confirm=lambda p: arbiter.ask_confirm(p),
        bus=bus,
        policy=policy,
        stop=stop,
        max_side=1440,
        vision=True,
        window_info=agent_active_window,
        arbiter=arbiter,
    )

    arbiter.emit("run_started", goal=args.goal, model=args.model)
    try:
        res = loop.run(args.goal, mode="do", max_steps=args.max_steps)
        arbiter.emit("run_finished", ok=res.ok, summary=res.summary, steps=res.steps, reason=res.reason)
        print(json.dumps({"ok": res.ok, "summary": res.summary, "steps": res.steps, "reason": res.reason}, ensure_ascii=False))
    except Exception as exc:
        arbiter.emit("run_finished", ok=False, summary=str(exc), steps=0, reason=str(exc))
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        sys.exit(1)


if __name__ == "__main__":
    main()
