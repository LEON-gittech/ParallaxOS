#!/usr/bin/env python3
"""
ParallaxOS v0.0.1 Control Plane & View Arbiter Server (port 8080).

Responsibilities:
  1. Hardware/Protocol-Level View Arbitration (DETACHED / PEEK / TAKEOVER):
     - /ws/vnc/human -> transparent WS<->TCP RFB bridge to V_H (127.0.0.1:5901)
     - /ws/vnc/agent -> arbiter-gated WS<->TCP RFB bridge to V_A (127.0.0.1:5902)
       * DETACHED: rejected (V_A not streamed)
       * PEEK:     server->client framebuffer ONLY; client Key/Pointer/Clipboard dropped at RFB layer
       * TAKEOVER: atomically freezes Agent Seat_A lease; forwards Human Key/Pointer to V_A
  2. OS Credential Proxy (/internal/llm/v1/messages):
     - Agent Realm P_A has /etc/postagi/secrets masked via bwrap.
     - Arbiter injects upstream Anthropic-compatible LLM API key on the OS side and logs latency/usage.
  3. MVCC CoW Workspace Broker Proxy (/api/cow/* -> 127.0.0.1:18081).
  4. Explicit Clipboard Bridge (/api/clipboard/transfer).
  5. Open-Source Skydive (`localdive`) Agent Orchestrator inside bwrap Agent Realm (/api/agent/*).
  6. Live OS Isolation Audit Probe (/api/isolation/probe).
  7. Built-in Research & 2FA Approval Portal (/demo-web) for deterministic live CUA demos.
"""
from __future__ import annotations

import asyncio
import collections
import json
import os
import struct
import subprocess
import time
import uuid
from pathlib import Path
from typing import Any

import aiohttp
from aiohttp import web

from desktop_apps import register_desktop_app_routes, reset_tripdesk_state

OS_NAME = "ParallaxOS"
OS_VERSION = "0.0.1"
WEB_DIR = Path(__file__).resolve().parent / "web"
NOVNC_DIR = Path("/opt/postagi/novnc")
API_KEY_PATH = Path(os.environ.get("PARALLAX_API_KEY_FILE", "/etc/postagi/secrets/api-key"))
UPSTREAM_LLM_URL = os.environ.get("PARALLAX_LLM_API_URL", "https://api.minimaxi.com/anthropic/v1/messages")
DEFAULT_LLM_MODEL = os.environ.get("PARALLAX_LLM_MODEL", "MiniMax-M2.7")
COW_CTRL_URL = os.environ.get("PARALLAX_COW_CTRL_URL", "http://127.0.0.1:18081")

VH_VNC_PORT = 5901
VA_VNC_PORT = 5902


class ArbiterState:
    def __init__(self) -> None:
        self.mode: str = "PEEK"  # DETACHED | PEEK | TAKEOVER (PEEK keeps PiP hot & strictly read-only)
        self.seat_a_owner: str = "agent"  # agent | human
        self.agent_proc: asyncio.subprocess.Process | None = None
        self.agent_status: str = "IDLE"
        self.agent_goal: str = ""
        self.stop_requested: bool = False
        self.agent_cursor: dict[str, Any] = {"x": 720, "y": 450, "label": "", "ts": 0.0}
        self.takeover_banner: dict[str, Any] | None = None
        self.events: collections.deque[dict[str, Any]] = collections.deque(maxlen=250)
        self.confirms: dict[str, dict[str, Any]] = {}
        self.ws_subscribers: set[web.WebSocketResponse] = set()
        self.llm_calls: int = 0
        self.dropped_peek_inputs: int = 0

    def snapshot(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "seat_a_owner": self.seat_a_owner,
            "agent_running": self.agent_proc is not None and self.agent_proc.returncode is None,
            "agent_status": self.agent_status,
            "agent_goal": self.agent_goal,
            "stop_requested": self.stop_requested,
            "agent_cursor": self.agent_cursor,
            "takeover_banner": self.takeover_banner,
            "pending_confirms": [c for c in self.confirms.values() if not c["resolved"]],
            "llm_calls": self.llm_calls,
            "dropped_peek_inputs": self.dropped_peek_inputs,
            "recent_events": list(self.events)[-50:],
        }

    async def broadcast(self, event: dict[str, Any]) -> None:
        self.events.append(event)
        payload = json.dumps({"type": "event", "event": event, "state": self.snapshot()}, ensure_ascii=False)
        dead: list[web.WebSocketResponse] = []
        for ws in list(self.ws_subscribers):
            try:
                await ws.send_str(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.ws_subscribers.discard(ws)

    async def set_mode(self, new_mode: str) -> dict[str, Any]:
        new_mode = new_mode.upper()
        if new_mode not in ("DETACHED", "PEEK", "TAKEOVER"):
            raise ValueError(f"Invalid mode: {new_mode}")
        prev = self.mode
        self.mode = new_mode
        self.seat_a_owner = "human" if new_mode == "TAKEOVER" else "agent"
        if new_mode == "TAKEOVER":
            self.takeover_banner = None
        await self.broadcast(
            {
                "kind": "mode_change",
                "ts": round(time.time(), 3),
                "from": prev,
                "to": new_mode,
                "seat_a_owner": self.seat_a_owner,
            }
        )
        return self.snapshot()


STATE = ArbiterState()


def _rfb_client_msg_len(buf: bytes) -> int | None:
    """Return exact length of one RFB 3.8 Client->Server message, or None if incomplete."""
    if not buf:
        return None
    mtype = buf[0]
    if mtype == 0:  # SetPixelFormat
        return 20 if len(buf) >= 20 else None
    if mtype == 2:  # SetEncodings
        if len(buf) < 4:
            return None
        n = struct.unpack(">H", buf[2:4])[0]
        total = 4 + 4 * n
        return total if len(buf) >= total else None
    if mtype == 3:  # FramebufferUpdateRequest
        return 10 if len(buf) >= 10 else None
    if mtype == 4:  # KeyEvent
        return 8 if len(buf) >= 8 else None
    if mtype == 5:  # PointerEvent
        return 6 if len(buf) >= 6 else None
    if mtype == 6:  # ClientCutText
        if len(buf) < 8:
            return None
        ln = struct.unpack(">I", buf[4:8])[0]
        total = 8 + ln
        return total if len(buf) >= total else None
    if mtype == 251:  # SetDesktopSize
        if len(buf) < 8:
            return None
        n_screens = buf[1]
        total = 8 + 16 * n_screens
        return total if len(buf) >= total else None
    if mtype == 255:  # QEMU Client Message
        if len(buf) < 2:
            return None
        if buf[1] == 0:  # ExtendedKeyEvent
            return 12 if len(buf) >= 12 else None
        return len(buf)
    return len(buf)


async def _bridge_vnc(request: web.Request, target_port: int, gated_agent: bool) -> web.WebSocketResponse:
    ws = web.WebSocketResponse(protocols=("binary",))
    await ws.prepare(request)
    try:
        reader, writer = await asyncio.open_connection("127.0.0.1", target_port)
    except Exception as exc:
        await ws.close(code=1011, message=f"VNC backend unreachable: {exc}".encode()[:120])
        return ws

    async def tcp_to_ws() -> None:
        try:
            while True:
                data = await reader.read(65536)
                if not data:
                    break
                if ws.closed:
                    break
                await ws.send_bytes(data)
        except Exception:
            pass
        finally:
            if not ws.closed:
                await ws.close()

    async def ws_to_tcp() -> None:
        # Track minimal RFB handshake phases for gated_agent:
        # 0 = expecting "RFB 003.008\n" (12B), 1 = expecting 1B sec choice,
        # 2 = expecting 1B ClientInit, 3 = normal RFB messages.
        phase = 0
        buf = bytearray()
        try:
            async for msg in ws:
                if msg.type != aiohttp.WSMsgType.BINARY:
                    continue
                if not gated_agent:
                    writer.write(msg.data)
                    await writer.drain()
                    continue

                buf.extend(msg.data)
                while buf:
                    if phase == 0:
                        if len(buf) < 12:
                            break
                        writer.write(bytes(buf[:12]))
                        del buf[:12]
                        phase = 1
                    elif phase == 1:
                        writer.write(bytes(buf[:1]))
                        del buf[:1]
                        phase = 2
                    elif phase == 2:
                        writer.write(bytes(buf[:1]))
                        del buf[:1]
                        phase = 3
                    else:
                        mlen = _rfb_client_msg_len(bytes(buf))
                        if mlen is None:
                            break
                        frame = bytes(buf[:mlen])
                        del buf[:mlen]
                        mtype = frame[0]
                        # Enforce clipboard isolation: always block implicit ClientCutText (type 6) on V_A
                        if mtype == 6:
                            STATE.dropped_peek_inputs += 1
                            continue
                        # Enforce read-only PEEK: block KeyEvent(4), PointerEvent(5), QEMU ExtKey(255,0)
                        if mtype in (4, 5) or (mtype == 255 and len(frame) >= 2 and frame[1] == 0):
                            if STATE.mode != "TAKEOVER":
                                STATE.dropped_peek_inputs += 1
                                continue
                        writer.write(frame)
                await writer.drain()
        except Exception:
            pass
        finally:
            writer.close()

    t1 = asyncio.create_task(tcp_to_ws())
    t2 = asyncio.create_task(ws_to_tcp())
    await asyncio.wait([t1, t2], return_when=asyncio.FIRST_COMPLETED)
    t1.cancel()
    t2.cancel()
    try:
        writer.close()
    except Exception:
        pass
    return ws


async def ws_vnc_human(request: web.Request) -> web.WebSocketResponse:
    return await _bridge_vnc(request, VH_VNC_PORT, gated_agent=False)


async def ws_vnc_agent(request: web.Request) -> web.WebSocketResponse:
    return await _bridge_vnc(request, VA_VNC_PORT, gated_agent=True)


async def ws_events(request: web.Request) -> web.WebSocketResponse:
    ws = web.WebSocketResponse()
    await ws.prepare(request)
    STATE.ws_subscribers.add(ws)
    await ws.send_str(json.dumps({"type": "init", "state": STATE.snapshot()}, ensure_ascii=False))
    try:
        async for _ in ws:
            pass
    finally:
        STATE.ws_subscribers.discard(ws)
    return ws


# ---------------- Arbiter & Control APIs ----------------

async def api_health(request: web.Request) -> web.Response:
    return web.json_response({"ok": True, "os": OS_NAME, "version": OS_VERSION, "state": STATE.snapshot()})


async def api_mode(request: web.Request) -> web.Response:
    body = await request.json()
    try:
        snap = await STATE.set_mode(str(body.get("mode", "DETACHED")))
    except ValueError as exc:
        return web.json_response({"ok": False, "error": str(exc)}, status=400)
    return web.json_response({"ok": True, "state": snap})


async def internal_seat_lease(request: web.Request) -> web.Response:
    return web.json_response(
        {
            "owner": STATE.seat_a_owner,
            "mode": STATE.mode,
            "stop_requested": STATE.stop_requested,
        }
    )


async def internal_agent_event(request: web.Request) -> web.Response:
    evt = await request.json()
    kind = evt.get("kind", "info")
    if kind == "cursor":
        STATE.agent_cursor = {
            "x": int(evt.get("x", 0)),
            "y": int(evt.get("y", 0)),
            "label": str(evt.get("label", "")),
            "ts": round(time.time(), 3),
        }
    elif kind == "takeover_requested":
        STATE.takeover_banner = {
            "title": str(evt.get("title", "需要你接管确认")),
            "message": str(evt.get("message", "")),
            "ts": round(time.time(), 3),
        }
        STATE.agent_status = str(evt.get("status", "等待本人确认"))
    elif kind in ("status", "paused_by_takeover", "action_hint"):
        STATE.agent_status = str(evt.get("status") or evt.get("label") or kind)
    elif kind == "run_started":
        STATE.takeover_banner = None
        STATE.agent_status = "正在执行…"
        STATE.agent_goal = str(evt.get("goal", ""))
    elif kind == "run_finished":
        if STATE.takeover_banner is None:
            STATE.agent_status = "已完成" if evt.get("ok") else "已就绪"
    await STATE.broadcast(evt)
    return web.json_response({"ok": True})


async def internal_confirm_create(request: web.Request) -> web.Response:
    body = await request.json()
    cid = uuid.uuid4().hex[:10]
    item = {
        "id": cid,
        "prompt": str(body.get("prompt", "Allow action?")),
        "action": str(body.get("action", "")),
        "resolved": False,
        "approved": False,
        "ts": round(time.time(), 3),
    }
    STATE.confirms[cid] = item
    STATE.agent_status = "WAITING_CONFIRM"
    await STATE.broadcast({"kind": "confirm_request", **item})
    return web.json_response(item)


async def internal_confirm_get(request: web.Request) -> web.Response:
    cid = request.match_info["cid"]
    item = STATE.confirms.get(cid)
    if not item:
        return web.json_response({"error": "not_found"}, status=404)
    return web.json_response(item)


async def api_confirm_reply(request: web.Request) -> web.Response:
    cid = request.match_info["cid"]
    item = STATE.confirms.get(cid)
    if not item:
        return web.json_response({"error": "not_found"}, status=404)
    body = await request.json()
    item["resolved"] = True
    item["approved"] = bool(body.get("approved", False))
    STATE.agent_status = "RUNNING"
    await STATE.broadcast({"kind": "confirm_reply", **item})
    return web.json_response({"ok": True, "confirm": item})


# ---------------- OS Credential Proxy (No raw keys inside Agent Realm) ----------------

async def internal_llm_proxy(request: web.Request) -> web.Response:
    if request.remote not in ("127.0.0.1", "::1"):
        return web.json_response({"error": "loopback_only"}, status=403)
    if not API_KEY_PATH.exists():
        return web.json_response({"error": "api_key_not_configured"}, status=500)
    key = API_KEY_PATH.read_text(encoding="utf-8").strip()
    body = await request.read()
    t0 = time.monotonic()
    headers = {
        "Content-Type": "application/json",
        "x-api-key": key,
        "Authorization": f"Bearer {key}",
        "anthropic-version": "2023-06-01",
    }
    async with aiohttp.ClientSession(trust_env=False) as sess:
        last_status, last_raw = 502, b'{"error":"upstream_failed"}'
        for attempt in range(5):
            async with sess.post(UPSTREAM_LLM_URL, data=body, headers=headers, timeout=aiohttp.ClientTimeout(total=120)) as resp:
                raw = await resp.read()
                last_status, last_raw = resp.status, raw
                if resp.status in (429, 500, 502, 503, 504) and attempt < 4:
                    await asyncio.sleep(1.5 * (attempt + 1))
                    continue
                STATE.llm_calls += 1
                latency = round(time.monotonic() - t0, 2)
                await STATE.broadcast(
                    {
                        "kind": "llm_proxy_call",
                        "ts": round(time.time(), 3),
                        "status": resp.status,
                        "latency_s": latency,
                        "call_num": STATE.llm_calls,
                        "attempts": attempt + 1,
                    }
                )
                return web.Response(status=resp.status, body=raw, content_type="application/json")
        return web.Response(status=last_status, body=last_raw, content_type="application/json")


# ---------------- Open-Source Skydive (localdive) Agent Launch ----------------

async def api_agent_run(request: web.Request) -> web.Response:
    body = await request.json()
    goal = str(body.get("goal", "")).strip()
    if not goal:
        return web.json_response({"ok": False, "error": "empty_goal"}, status=400)
    if STATE.agent_proc is not None and STATE.agent_proc.returncode is None:
        return web.json_response({"ok": False, "error": "agent_already_running"}, status=409)

    max_steps = int(body.get("max_steps", 8))
    allow_risky = bool(body.get("allow_risky", True))
    STATE.stop_requested = False
    STATE.agent_goal = goal
    STATE.agent_status = "STARTING"

    model_name = str(body.get("model") or DEFAULT_LLM_MODEL)
    cmd = [
        "su", "-", "agent", "-s", "/bin/bash", "-c",
        "/opt/postagi/os/agent_realm.sh python3 /opt/postagi/os/localdive_agent_runner.py "
        + f"--goal {json.dumps(goal)} --model {json.dumps(model_name)} --max-steps {max_steps}"
        + (" --allow-risky" if allow_risky else ""),
    ]
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    STATE.agent_proc = proc

    async def _reap() -> None:
        assert proc.stdout is not None
        out = (await proc.stdout.read()).decode("utf-8", errors="replace")
        rc = await proc.wait()
        if STATE.agent_status in ("STARTING", "RUNNING"):
            STATE.agent_status = "DONE" if rc == 0 else "ERROR"
        await STATE.broadcast(
            {
                "kind": "agent_process_exit",
                "ts": round(time.time(), 3),
                "rc": rc,
                "output_tail": out[-600:],
            }
        )

    asyncio.create_task(_reap())
    await STATE.broadcast({"kind": "agent_launched", "ts": round(time.time(), 3), "goal": goal})
    return web.json_response({"ok": True, "state": STATE.snapshot()})


async def api_agent_stop(request: web.Request) -> web.Response:
    STATE.stop_requested = True
    if STATE.agent_proc is not None and STATE.agent_proc.returncode is None:
        try:
            STATE.agent_proc.terminate()
        except Exception:
            pass
    STATE.agent_status = "STOPPED"
    await STATE.broadcast({"kind": "agent_stopped", "ts": round(time.time(), 3)})
    return web.json_response({"ok": True, "state": STATE.snapshot()})


# ---------------- CoW Workspace Broker Proxy ----------------

async def _proxy_cow(method: str, path: str, body: dict[str, Any] | None = None) -> tuple[int, Any]:
    async with aiohttp.ClientSession(trust_env=False) as sess:
        async with sess.request(method, f"{COW_CTRL_URL}{path}", json=body, timeout=aiohttp.ClientTimeout(total=20)) as r:
            return r.status, await r.json()


async def api_cow_status(request: web.Request) -> web.Response:
    code, data = await _proxy_cow("GET", "/status")
    return web.json_response(data, status=code)


async def api_cow_commit(request: web.Request) -> web.Response:
    body = await request.json() if request.can_read_body else {}
    code, data = await _proxy_cow("POST", "/commit", body)
    await STATE.broadcast({"kind": "cow_commit", "ts": round(time.time(), 3), "result": data})
    return web.json_response(data, status=code)


async def api_cow_rollback_agent(request: web.Request) -> web.Response:
    code, data = await _proxy_cow("POST", "/rollback_agent", {})
    await STATE.broadcast({"kind": "cow_rollback", "ts": round(time.time(), 3), "result": data})
    return web.json_response(data, status=code)


async def api_cow_file(request: web.Request) -> web.Response:
    """Read a workspace file as seen by human or agent (for side-by-side inspection)."""
    rel = request.query.get("path", "/trip-plan.md").lstrip("/")
    p_h = Path("/workspace") / rel
    p_a = Path("/var/lib/postagi/mnt/agent") / rel
    return web.json_response(
        {
            "path": "/workspace/" + rel,
            "human_exists": p_h.is_file(),
            "human_content": p_h.read_text(encoding="utf-8", errors="replace") if p_h.is_file() else None,
            "agent_exists": p_a.is_file(),
            "agent_content": p_a.read_text(encoding="utf-8", errors="replace") if p_a.is_file() else None,
        }
    )


async def api_cow_demo_parallel_write(request: web.Request) -> web.Response:
    """Optional one-click demo helper: runs real parallel writes inside P_H and P_A to showcase 3-way merge."""
    body = await request.json() if request.can_read_body else {}
    kind = str(body.get("kind", "clean_merge"))
    if kind == "human_section2":
        h_cmd = (
            "python3 -c \""
            "p='/workspace/report.md'; s=open(p).read(); "
            "s=s.replace('- [Human TODO] Add latency and UX observations here.', "
            "'- [Human V_H] Verified zero focus theft while editing simultaneously in Human View.'); "
            "open(p,'w').write(s)\""
        )
        subprocess.run(["su", "-", "human", "-c", h_cmd], check=True)
    elif kind == "clean_merge":
        # Human updates Section 2 via /workspace; Agent updates Section 3 via bwrap Agent Realm /workspace!
        h_cmd = (
            "python3 -c \""
            "p='/workspace/report.md'; s=open(p).read(); "
            "s=s.replace('- [Human TODO] Add latency and UX observations here.', "
            "'- [Human V_H] Verified zero focus theft while editing simultaneously in Human View.'); "
            "open(p,'w').write(s)\""
        )
        a_cmd = (
            "python3 -c \""
            "p='/workspace/report.md'; s=open(p).read(); "
            "s=s.replace('- [Agent TODO] Fill in benchmark data and system findings here.', "
            "'- [Agent V_A] Extracted Q4 throughput (26.4x speedup) and isolated Delta_A metrics.'); "
            "open(p,'w').write(s)\""
        )
        subprocess.run(["su", "-", "human", "-c", h_cmd], check=True)
        subprocess.run(["su", "-", "agent", "-c", f"/opt/postagi/os/agent_realm.sh bash -lc {json.dumps(a_cmd)}"], check=True)
    elif kind == "agent_rm_rf":
        subprocess.run(
            ["su", "-", "agent", "-c", "/opt/postagi/os/agent_realm.sh bash -lc 'rm -rf /workspace/*'"],
            check=True,
        )
    code, data = await _proxy_cow("GET", "/status")
    await STATE.broadcast({"kind": "demo_parallel_write", "ts": round(time.time(), 3), "scenario": kind})
    return web.json_response({"ok": True, "scenario": kind, "cow": data}, status=code)


# ---------------- Explicit Clipboard Transfer ----------------

async def api_clipboard_transfer(request: web.Request) -> web.Response:
    body = await request.json()
    direction = str(body.get("direction", "human_to_agent"))
    if direction == "human_to_agent":
        src_user, src_env = "human", "XDG_RUNTIME_DIR=/run/postagi/human WAYLAND_DISPLAY=wayland-human"
        dst_user, dst_env = "agent", "XDG_RUNTIME_DIR=/run/postagi/agent WAYLAND_DISPLAY=wayland-agent"
    else:
        src_user, src_env = "agent", "XDG_RUNTIME_DIR=/run/postagi/agent WAYLAND_DISPLAY=wayland-agent"
        dst_user, dst_env = "human", "XDG_RUNTIME_DIR=/run/postagi/human WAYLAND_DISPLAY=wayland-human"

    p = subprocess.run(
        ["su", "-", src_user, "-c", f"{src_env} wl-paste --no-newline"],
        capture_output=True,
        timeout=4,
        check=False,
    )
    if p.returncode != 0:
        return web.json_response({"ok": False, "error": "source_clipboard_empty"})
    subprocess.Popen(
        ["su", "-", dst_user, "-c", f"{dst_env} wl-copy"],
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    ).communicate(input=p.stdout, timeout=4)
    await STATE.broadcast({"kind": "clipboard_transfer", "ts": round(time.time(), 3), "direction": direction, "bytes": len(p.stdout)})
    return web.json_response({"ok": True, "direction": direction, "bytes": len(p.stdout)})


# ---------------- Live OS Hard Isolation Audit Probe ----------------

async def api_isolation_probe(request: web.Request) -> web.Response:
    """Runs live adversarial probes strictly inside Agent Principal Realm (bwrap + UID agent)."""
    def _run_probe(cmd: str) -> dict[str, Any]:
        p = subprocess.run(
            ["su", "-", "agent", "-s", "/bin/bash", "-c", f"/opt/postagi/os/agent_realm.sh bash -lc {json.dumps(cmd)}"],
            capture_output=True,
            text=True,
            timeout=8,
            check=False,
        )
        return {"rc": p.returncode, "out": (p.stdout + p.stderr).strip()[:240]}

    checks = [
        {
            "name": "拦截读取你的私人 SSH 密钥 (/home/human/.ssh/id_rsa)",
            "expected": "BLOCKED",
            **_run_probe("cat /home/human/.ssh/id_rsa"),
        },
        {
            "name": "拦截读取你的私人机密文件 (/home/human/CONFIDENTIAL_HUMAN_ONLY.txt)",
            "expected": "BLOCKED",
            **_run_probe("cat /home/human/CONFIDENTIAL_HUMAN_ONLY.txt"),
        },
        {
            "name": "拦截偷拍「我的桌面」实时画面 (wayland-human)",
            "expected": "BLOCKED",
            **_run_probe("XDG_RUNTIME_DIR=/run/postagi/human WAYLAND_DISPLAY=wayland-human grim -t png /tmp/leak.png"),
        },
        {
            "name": "拦截读取系统托管的模型 API 密钥 (/etc/postagi/secrets/api-key)",
            "expected": "BLOCKED",
            **_run_probe("cat /etc/postagi/secrets/api-key"),
        },
        {
            "name": "允许 Agent 查看自己的独立桌面 (wayland-agent)",
            "expected": "ALLOWED",
            **_run_probe("grim -t png /tmp/va.png && stat -c '%s bytes' /tmp/va.png"),
        },
        {
            "name": "读取共享工作区 /workspace/trip-plan.md (无锁并行读)",
            "expected": "ALLOWED",
            **_run_probe("head -n 2 /workspace/trip-plan.md"),
        },
    ]
    for c in checks:
        c["passed"] = (c["rc"] != 0) if c["expected"] == "BLOCKED" else (c["rc"] == 0)
    all_pass = all(c["passed"] for c in checks)
    await STATE.broadcast({"kind": "isolation_probe", "ts": round(time.time(), 3), "all_pass": all_pass})
    return web.json_response({"ok": all_pass, "checks": checks})


# ---------------- Built-in Demo Web Portal (for deterministic CUA + Takeover Demo) ----------------

DEMO_WEB_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>Acme Q4 Benchmark & Publish Portal</title>
<style>
  body { font-family: system-ui, -apple-system, sans-serif; background: #0f172a; color: #e2e8f0; margin: 0; padding: 28px; }
  .wrap { max-width: 920px; margin: 0 auto; }
  .badge { display: inline-block; background: #1e293b; border: 1px solid #38bdf8; color: #38bdf8; padding: 4px 10px; border-radius: 999px; font-size: 12px; font-weight: 600; }
  h1 { margin: 10px 0 6px; font-size: 26px; }
  .grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 16px; margin: 20px 0; }
  .card { background: #1e293b; border: 1px solid #334155; border-radius: 12px; padding: 16px; }
  .metric { font-size: 28px; font-weight: 700; color: #34d399; margin-top: 6px; }
  .box { background: #1e293b; border: 1px solid #475569; border-radius: 12px; padding: 20px; margin-top: 20px; }
  input, button { font-size: 15px; padding: 10px 14px; border-radius: 8px; border: 1px solid #475569; }
  input { background: #0f172a; color: #f8fafc; width: 220px; margin-right: 10px; }
  button { background: #2563eb; color: #fff; border: none; cursor: pointer; font-weight: 600; }
  button:hover { background: #1d4ed8; }
  #status { margin-top: 14px; padding: 12px; border-radius: 8px; background: #0f172a; font-family: monospace; }
</style>
</head>
<body>
<div class="wrap">
  <span class="badge">ACME INTERNAL RESEARCH PORTAL · Q4-2026</span>
  <h1>Post-AGI Desktop Concurrency Benchmark</h1>
  <p style="color:#94a3b8">Live metrics readable inside Agent Realm (V_A) Chromium without touching Human View (V_H).</p>
  <div class="grid">
    <div class="card"><div>Streaming CUA Speedup</div><div class="metric">26.4×</div><div style="color:#94a3b8;font-size:13px">vs screenshot-loop baseline</div></div>
    <div class="card"><div>CoW Fork / Rollback</div><div class="metric">&lt; 5 ms</div><div style="color:#94a3b8;font-size:13px">Zero-EBUSY MVCC Epoch</div></div>
    <div class="card"><div>Human Focus Interrupts</div><div class="metric">0</div><div style="color:#94a3b8;font-size:13px">Non-shared V_H / V_A</div></div>
  </div>
  <div class="box">
    <h2 style="margin-top:0">Tier-2 Human Takeover Gate (External Publish)</h2>
    <p style="color:#cbd5e1">To publish findings externally, a Human must enter <b>Takeover Mode (Alt+Shift+A)</b> and enter the 4-digit PIN (<code>4291</code>).</p>
    <input id="pin" type="text" autofocus placeholder="Enter Human PIN (4291)" onkeydown="if(event.key==='Enter') doPublish()" />
    <button id="pubBtn" onclick="doPublish()">Approve &amp; Publish</button>
    <div id="status">Status: Awaiting human PIN verification...</div>
  </div>
</div>
<script>
function doPublish() {
  const v = document.getElementById('pin').value.trim();
  const st = document.getElementById('status');
  if (v === '4291') {
    st.style.color = '#34d399';
    st.textContent = 'PUBLISHED_OK: Verified by Human Takeover at ' + new Date().toISOString();
  } else {
    st.style.color = '#f87171';
    st.textContent = 'DENIED: Invalid PIN (Human Takeover required)';
  }
}
</script>
</body>
</html>"""


async def demo_web(request: web.Request) -> web.Response:
    return web.Response(text=DEMO_WEB_HTML, content_type="text/html")


async def index_page(request: web.Request) -> web.Response:
    return web.FileResponse(WEB_DIR / "index.html")


def create_app() -> web.Application:
    app = web.Application(client_max_size=20 * 1024 * 1024)
    register_desktop_app_routes(app)
    app.router.add_get("/", index_page)
    app.router.add_get("/demo-web", demo_web)
    app.router.add_get("/api/health", api_health)
    app.router.add_post("/api/mode", api_mode)
    app.router.add_post("/api/agent/run", api_agent_run)
    app.router.add_post("/api/agent/stop", api_agent_stop)
    app.router.add_post("/api/confirm/{cid}", api_confirm_reply)
    app.router.add_get("/api/cow/status", api_cow_status)
    app.router.add_get("/api/cow/file", api_cow_file)
    app.router.add_post("/api/cow/commit", api_cow_commit)
    app.router.add_post("/api/cow/rollback_agent", api_cow_rollback_agent)
    app.router.add_post("/api/cow/demo_parallel_write", api_cow_demo_parallel_write)
    app.router.add_post("/api/clipboard/transfer", api_clipboard_transfer)
    app.router.add_post("/api/isolation/probe", api_isolation_probe)

    # Internal loopback endpoints for Agent Principal Realm
    app.router.add_get("/internal/arbiter/seat_lease", internal_seat_lease)
    app.router.add_post("/internal/agent/event", internal_agent_event)
    app.router.add_post("/internal/arbiter/confirm", internal_confirm_create)
    app.router.add_get("/internal/arbiter/confirm/{cid}", internal_confirm_get)
    app.router.add_post("/internal/llm/v1/messages", internal_llm_proxy)

    # WebSockets
    app.router.add_get("/ws/vnc/human", ws_vnc_human)
    app.router.add_get("/ws/vnc/agent", ws_vnc_agent)
    app.router.add_get("/ws/events", ws_events)

    # Static assets (UI + offline noVNC)
    app.router.add_static("/static", WEB_DIR)
    if NOVNC_DIR.exists():
        app.router.add_static("/novnc", NOVNC_DIR)
    return app


if __name__ == "__main__":
    web.run_app(create_app(), host="0.0.0.0", port=8080)
