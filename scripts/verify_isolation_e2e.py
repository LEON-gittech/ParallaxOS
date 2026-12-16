#!/usr/bin/env python3
"""
ParallaxOS v0.0.1 — Automated Kernel Isolation & MVCC CoW Workspace E2E Verification Suite.

Usage:
    python3 scripts/verify_isolation_e2e.py [http://127.0.0.1:8080]
"""
from __future__ import annotations

import json
import os
import sys
import urllib.request
from typing import Any

OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def api(base: str, method: str, path: str, body: dict[str, Any] | None = None, timeout: float = 30.0) -> dict[str, Any]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    hdrs = {"Content-Type": "application/json"} if data is not None else {}
    req = urllib.request.Request(base.rstrip("/") + path, data=data, headers=hdrs, method=method)
    with OPENER.open(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def main() -> None:
    base = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("PARALLAX_URL", "http://127.0.0.1:8080")

    # 1. OS Health & Version Gate
    h = api(base, "GET", "/api/health")
    assert h.get("ok"), f"Health check failed: {h}"
    print(f"[1/4] Health PASS: os={h.get('os')} version={h.get('version')}")

    # 2. 6-Point Adversarial Kernel Isolation Probe inside bwrap Agent Realm
    iso = api(base, "POST", "/api/isolation/probe", {})
    assert iso.get("ok"), f"Kernel isolation probe failed: {json.dumps(iso, ensure_ascii=False, indent=2)}"
    print(f"[2/4] Kernel Isolation PASS: {len(iso['checks'])}/{len(iso['checks'])} boundary checks enforced")

    # 3. View Arbiter State Machine (PEEK -> TAKEOVER -> PEEK)
    st_to = api(base, "POST", "/api/mode", {"mode": "TAKEOVER"})["state"]
    assert st_to["mode"] == "TAKEOVER" and st_to["seat_a_owner"] == "human"
    st_pk = api(base, "POST", "/api/mode", {"mode": "PEEK"})["state"]
    assert st_pk["mode"] == "PEEK" and st_pk["seat_a_owner"] == "agent"
    print("[3/4] View Arbiter Lease Transition PASS (PEEK <-> TAKEOVER)")

    # 4. MVCC CoW Parallel Write, Destructive `rm -rf /workspace/*` Containment & Millisecond Rollback
    api(base, "POST", "/api/cow/demo_parallel_write", {"kind": "agent_rm_rf"})
    f_rm = api(base, "GET", "/api/cow/file?path=/trip-plan.md")
    assert f_rm["human_exists"] is True and f_rm["agent_exists"] is False, f"CoW rm -rf containment failed: {f_rm}"
    rb = api(base, "POST", "/api/cow/rollback_agent", {})
    assert rb.get("ok"), f"Rollback failed: {rb}"
    f_ok = api(base, "GET", "/api/cow/file?path=/trip-plan.md")
    assert f_ok["human_exists"] is True and f_ok["agent_exists"] is True
    print(f"[4/4] MVCC CoW Destructive Containment & Rollback PASS ({rb.get('rollback_ms')} ms)")

    print("\n=== ALL PARALLAXOS v0.0.1 VERIFICATION GATES PASSED ===")


if __name__ == "__main__":
    main()
