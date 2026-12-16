#!/usr/bin/env python3
"""
ParallaxOS v0.0.1 Everyday Workflow Demo Recorder (1440x900 30fps + Seamless Full-Length BGM).

Usage:
    PARALLAX_BGM_PATH=./bgm.m4a python3 scripts/record_demo.py http://127.0.0.1:8080 ./assets/demo
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any

from playwright.sync_api import Page, sync_playwright

OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def api(base: str, method: str, path: str, body: dict[str, Any] | None = None, timeout: float = 40.0) -> dict[str, Any]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    hdrs = {"Content-Type": "application/json"} if data is not None else {}
    req = urllib.request.Request(base.rstrip("/") + path, data=data, headers=hdrs, method=method)
    with OPENER.open(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


CURSOR_VIS_JS = """
(() => {
  if (document.getElementById('human-cursor-ring')) return;
  const cur = document.createElement('div');
  cur.id = 'human-cursor-ring';
  cur.style.cssText = [
    'position:fixed', 'left:-40px', 'top:-40px', 'width:20px', 'height:20px',
    'border-radius:50%', 'border:2.5px solid #0284c7', 'background:rgba(2,132,199,0.18)',
    'box-shadow:0 2px 10px rgba(2,132,199,0.45)', 'transform:translate(-50%,-50%)',
    'pointer-events:none', 'z-index:99999', 'transition:transform 0.08s ease'
  ].join(';');
  document.body.appendChild(cur);

  const sub = document.createElement('div');
  sub.id = 'story-subtitle';
  sub.style.cssText = [
    'position:fixed', 'bottom:84px', 'left:24px', 'z-index:85',
    'background:rgba(15,23,42,0.86)', 'backdrop-filter:blur(16px)',
    'color:#f8fafc', 'padding:8px 16px', 'border-radius:11px',
    'font:500 13.5px/1.4 -apple-system,BlinkMacSystemFont,"Noto Sans CJK SC",sans-serif',
    'box-shadow:0 12px 30px rgba(15,23,42,0.32)', 'pointer-events:none',
    'max-width:560px', 'transition:opacity 0.2s ease'
  ].join(';');
  document.body.appendChild(sub);

  window.addEventListener('mousemove', (e) => {
    cur.style.left = e.clientX + 'px';
    cur.style.top = e.clientY + 'px';
  }, true);
  window.addEventListener('mousedown', () => { cur.style.transform = 'translate(-50%,-50%) scale(0.76)'; }, true);
  window.addEventListener('mouseup', () => { cur.style.transform = 'translate(-50%,-50%) scale(1)'; }, true);
})();
"""


def set_subtitle(page: Page, text: str) -> None:
    page.evaluate(
        "(t) => { const el = document.getElementById('story-subtitle'); if (el) el.textContent = t; }",
        text,
    )


def move_and_click(page: Page, selector: str, pause_after: float = 0.6) -> None:
    box = page.locator(selector).first.bounding_box()
    assert box is not None, f"Selector not visible: {selector}"
    tx = box["x"] + box["width"] / 2
    ty = box["y"] + box["height"] / 2
    page.mouse.move(tx, ty, steps=24)
    page.wait_for_timeout(140)
    page.mouse.click(tx, ty)
    page.wait_for_timeout(int(pause_after * 1000))


def move_and_click_xy(page: Page, tx: float, ty: float, pause_after: float = 0.5) -> None:
    page.mouse.move(tx, ty, steps=24)
    page.wait_for_timeout(120)
    page.mouse.click(tx, ty)
    page.wait_for_timeout(int(pause_after * 1000))


def simulate_human_chinese_typing_bg(base: str) -> threading.Thread:
    def _worker() -> None:
        init = api(base, "GET", "/apps/notes/api/file?name=trip-plan.md").get("content", "")
        target_placeholder = "- [待补充具体演示重点]"
        addition = (
            "- 10:30 现场演示新一代智能工单工作流，核对私有化部署架构清单\n"
            "- 14:00 与客户技术负责人确认下周灰度上线时间表与验收标准"
        )
        pos = 0
        while pos < len(addition):
            pos = min(len(addition), pos + 3)
            cur_text = init.replace(target_placeholder, addition[:pos] + ("▏" if pos < len(addition) else ""))
            api(base, "POST", "/apps/notes/api/file", {"name": "trip-plan.md", "content": cur_text})
            time.sleep(0.11)

    t = threading.Thread(target=_worker, daemon=True)
    t.start()
    return t


def main() -> None:
    base = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("PARALLAX_URL", "http://127.0.0.1:8080")
    out_dir = Path(sys.argv[2] if len(sys.argv) > 2 else "./assets/demo")
    out_dir.mkdir(parents=True, exist_ok=True)
    raw_dir = out_dir / "raw_video"
    raw_dir.mkdir(parents=True, exist_ok=True)
    for f in raw_dir.glob("*"):
        f.unlink()

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            viewport={"width": 1440, "height": 900},
            record_video_dir=str(raw_dir),
            record_video_size={"width": 1440, "height": 900},
        )
        page = context.new_page()
        page.goto(base, wait_until="networkidle", timeout=30000)
        page.wait_for_timeout(3200)
        page.evaluate(CURSOR_VIS_JS)

        set_subtitle(page, "1. 日常办公：正在备忘录写《周五深圳客户拜访计划》，呼出助手把查机酒和填第二部分交办给 Agent")
        page.wait_for_timeout(1200)
        page.screenshot(path=str(out_dir / "01_my_space.png"))

        move_and_click(page, "#dock .dock-item:nth-of-type(2)", pause_after=0.7)
        move_and_click(page, ".suggestion-link", pause_after=1.1)
        page.screenshot(path=str(out_dir / "02_spotlight_delegate.png"))
        move_and_click(page, ".spotlight-input-row .primary-btn", pause_after=0.6)

        set_subtitle(page, "2. 真正并行：我继续在备忘录流畅撰写拜访议程；右下角画中画实时可见 Agent 在独立桌面点选航班与酒店")
        page.mouse.move(480, 315, steps=22)
        typing_thread = simulate_human_chinese_typing_bg(base)

        captured_mid_pip = False
        for i in range(45):
            st = api(base, "GET", "/api/health")["state"]
            td = api(base, "GET", "/api/tripdesk/state")
            if td.get("flight") and not captured_mid_pip:
                page.screenshot(path=str(out_dir / "03_parallel_write_and_pip.png"))
                captured_mid_pip = True
            if st.get("takeover_banner") or (not st.get("agent_running") and i > 4):
                break
            page.wait_for_timeout(1000)
        typing_thread.join(timeout=5.0)
        page.wait_for_timeout(1200)
        page.screenshot(path=str(out_dir / "04_takeover_notification.png"))

        set_subtitle(page, "3. 无缝接管：点击右上角通知横幅，丝滑横滑至全屏 Agent 桌面，输入本人审批码 8826 完成锁单")
        if page.locator("#macos-notif").is_visible():
            move_and_click(page, "#macos-notif .notif-cta", pause_after=1.1)
        else:
            move_and_click(page, "#seg-agent", pause_after=0.8)
            move_and_click(page, "#btn-take-control", pause_after=0.6)

        move_and_click_xy(page, 1098, 757, pause_after=0.35)
        page.keyboard.type("8826", delay=110)
        page.wait_for_timeout(450)
        move_and_click_xy(page, 1260, 757, pause_after=1.3)
        td_locked = api(base, "GET", "/api/tripdesk/state")
        if not td_locked.get("locked"):
            page.keyboard.press("Enter")
            page.wait_for_timeout(900)
            td_locked = api(base, "GET", "/api/tripdesk/state")
        print(f"[Stage 3] PIN 8826 -> locked={td_locked.get('locked')}, order={td_locked.get('order_id')}", flush=True)
        page.screenshot(path=str(out_dir / "05_agent_space_takeover_locked.png"))

        move_and_click(page, ".agent-hud .hud-ghost", pause_after=1.1)

        set_subtitle(page, "4. 并行写一键合入：双方同时修改的《周五深圳拜访计划》自动三方合并，备忘录实时浮现完整机酒方案")
        move_and_click(page, "#sync-capsule", pause_after=1.8)
        page.screenshot(path=str(out_dir / "06_mvcc_three_way_diff.png"))

        move_and_click(page, "#btn-merge-all", pause_after=2.2)
        page.screenshot(path=str(out_dir / "07_live_merged_notes.png"))

        set_subtitle(page, "5. 隐私与防误删兜底：私人密钥、机密文档与我的桌面画面在内核层对 Agent 彻底隔离")
        move_and_click(page, "#dock .dock-item:nth-of-type(5)", pause_after=2.4)
        page.screenshot(path=str(out_dir / "08_kernel_isolation_audit.png"))

        move_and_click(page, ".sheet-close", pause_after=1.4)
        set_subtitle(page, "ParallaxOS v0.0.1 · 像使用 macOS 多桌面一样自然的人机并行操作系统")
        page.wait_for_timeout(1800)

        webm_path = page.video.path()
        context.close()
        browser.close()

    mp4_silent = out_dir / "parallaxos_silent.mp4"
    mp4_path = out_dir / "parallaxos_v0.0.1_demo.mp4"
    bgm_env = os.environ.get("PARALLAX_BGM_PATH", "")
    bgm_path = Path(bgm_env) if bgm_env else Path("./assets/bgm.m4a")

    subprocess.run(
        [
            "ffmpeg", "-y", "-i", str(webm_path),
            "-c:v", "libx264", "-preset", "medium", "-crf", "19",
            "-pix_fmt", "yuv420p", "-r", "30",
            str(mp4_silent),
        ],
        check=True,
    )
    dur = float(
        subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(mp4_silent)],
            text=True,
        ).strip()
    )

    if bgm_path.is_file():
        fade_out_start = max(1.0, dur - 2.6)
        afilter = (
            "[1:a]asplit=4[s0][s1][s2][s3];"
            "[s0]atrim=0:30,asetpts=PTS-STARTPTS[a0];"
            "[s1]atrim=0:30,asetpts=PTS-STARTPTS[a1];"
            "[s2]atrim=0:30,asetpts=PTS-STARTPTS[a2];"
            "[s3]atrim=0:30,asetpts=PTS-STARTPTS[a3];"
            "[a0][a1]acrossfade=d=2.2:c1=qsin:c2=qsin[ab0];"
            "[ab0][a2]acrossfade=d=2.2:c1=qsin:c2=qsin[ab1];"
            "[ab1][a3]acrossfade=d=2.2:c1=qsin:c2=qsin,"
            f"atrim=0:{dur:.3f},asetpts=PTS-STARTPTS,"
            f"volume=0.75,afade=t=in:st=0:d=1.2,afade=t=out:st={fade_out_start:.3f}:d=2.5[aout]"
        )
        subprocess.run(
            [
                "ffmpeg", "-y", "-i", str(mp4_silent), "-i", str(bgm_path),
                "-filter_complex", afilter,
                "-map", "0:v:0", "-map", "[aout]",
                "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                "-movflags", "+faststart",
                str(mp4_path),
            ],
            check=True,
        )
        mp4_silent.unlink(missing_ok=True)
    else:
        mp4_silent.rename(mp4_path)
    shutil.rmtree(raw_dir, ignore_errors=True)
    print(f"=== PARALLAXOS v0.0.1 DEMO RECORDED: {mp4_path} ({round(mp4_path.stat().st_size/1024/1024, 2)} MB, {round(dur, 2)}s) ===", flush=True)


if __name__ == "__main__":
    main()
