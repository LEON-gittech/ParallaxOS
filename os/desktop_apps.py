#!/usr/bin/env python3
"""
Everyday Desktop Web Apps rendered natively inside V_H (My Space) and V_A (Agent Space):
  1. /apps/notes : Apple Notes / Craft-style document workspace bound directly to Human FUSE /workspace (Δ_H).
  2. /tripdesk   : Corporate Travel Booking Portal (flights + hotels + 4-digit PIN lock-order gate) for V_A.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any
from aiohttp import web

HUMAN_WS = Path("/workspace")
AGENT_WS = Path("/var/lib/postagi/mnt/agent")

TRIPDESK_STATE: dict[str, Any] = {
    "flight": None,
    "hotel": None,
    "total": 0,
    "locked": False,
    "order_id": "",
}


def reset_tripdesk_state() -> None:
    TRIPDESK_STATE.update({"flight": None, "hotel": None, "total": 0, "locked": False, "order_id": ""})


NOTES_HTML = """<!doctype html>
<html lang="zh-CN" translate="no" class="notranslate">
<head>
<meta charset="utf-8" />
<meta name="google" content="notranslate" />
<title>备忘录</title>
<style>
  * { box-sizing: border-box; }
  html, body {
    margin: 0; padding: 0; height: 100%; overflow: hidden;
    font-family: -apple-system, BlinkMacSystemFont, "Noto Sans CJK SC", "PingFang SC", system-ui, sans-serif;
    background: #fbfbfd; color: #1d1d1f;
  }
  .window {
    display: flex; flex-direction: column; height: 100vh;
    background: #ffffff;
  }
  .titlebar {
    height: 44px; padding: 0 18px;
    background: #f5f5f7; border-bottom: 1px solid #e5e5ea;
    display: flex; align-items: center; justify-content: space-between;
    user-select: none;
  }
  .traffic { display: flex; gap: 8px; align-items: center; }
  .dot { width: 12px; height: 12px; border-radius: 50%; }
  .dot.r { background: #ff5f57; border: 1px solid #e0443e; }
  .dot.y { background: #febc2e; border: 1px solid #d89e24; }
  .dot.g { background: #28c840; border: 1px solid #1aab29; }
  .win-title { font-size: 13px; font-weight: 600; color: #3a3a3c; margin-left: 14px; }
  .save-state { font-size: 13px; color: #6e6e73; font-weight: 500; transition: color 0.2s ease; }
  .save-state.merged { color: #059669; font-weight: 600; }

  .main { flex: 1; display: grid; grid-template-columns: 230px 1fr; min-height: 0; }
  .sidebar {
    background: #f5f5f7; border-right: 1px solid #e5e5ea;
    padding: 14px 10px; display: flex; flex-direction: column; gap: 4px;
  }
  .side-section { font-size: 13px; font-weight: 600; color: #86868b; padding: 4px 10px 8px; }
  .note-item {
    padding: 10px 12px; border-radius: 10px; cursor: pointer;
    transition: background-color 0.16s ease;
  }
  .note-item:hover { background: rgba(0,0,0,0.04); }
  .note-item.active { background: #ffe082; color: #1d1d1f; }
  .note-name { font-size: 14px; font-weight: 600; margin-bottom: 3px; }
  .note-sub { font-size: 13px; color: #6e6e73; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .note-item.active .note-sub { color: #4a4a4c; }

  .editor-wrap {
    display: flex; flex-direction: column; padding: 28px 44px; overflow-y: auto; background: #ffffff;
  }
  .doc-meta { font-size: 13px; color: #86868b; margin-bottom: 12px; }
  #editor {
    flex: 1; width: 100%; border: none; outline: none; resize: none;
    font-family: inherit; font-size: 16px; line-height: 1.75; color: #1d1d1f;
    background: transparent;
  }
  .merge-banner {
    display: none; margin-bottom: 14px; padding: 10px 14px; border-radius: 10px;
    background: #ecfdf5; border: 1px solid #a7f3d0; color: #065f46; font-size: 14px; font-weight: 500;
  }
  .merge-banner.show { display: block; }
</style>
</head>
<body>
<div class="window">
  <div class="titlebar">
    <div style="display:flex;align-items:center">
      <div class="traffic"><span class="dot r"></span><span class="dot y"></span><span class="dot g"></span></div>
      <span class="win-title">备忘录 — 我的工作区 (/workspace)</span>
    </div>
    <span id="saveState" class="save-state">已同步至我的桌面</span>
  </div>
  <div class="main">
    <aside class="sidebar">
      <div class="side-section">出差与项目文档</div>
      <div class="note-item active" data-file="trip-plan.md" onclick="selectFile('trip-plan.md', this)">
        <div class="note-name">周五深圳客户拜访计划</div>
        <div class="note-sub">议程撰写中 · 机酒待合并</div>
      </div>
      <div class="note-item" data-file="travel-policy.md" onclick="selectFile('travel-policy.md', this)">
        <div class="note-name">团队差旅报销标准</div>
        <div class="note-sub">10:00 前到会场 · 酒店 <= ¥650</div>
      </div>
      <div class="note-item" data-file="demo-checklist.md" onclick="selectFile('demo-checklist.md', this)">
        <div class="note-name">现场产品演示检查单</div>
        <div class="note-sub">架构图与私有化白名单</div>
      </div>
    </aside>
    <section class="editor-wrap">
      <div id="mergeBanner" class="merge-banner">已将 Agent 预订整理的航班与酒店方案无冲突合入当前文档</div>
      <div class="doc-meta" id="docMeta">文件：/workspace/trip-plan.md · 实时写入我的独立分支（Agent 后台改动不会覆盖你正在输入的内容）</div>
      <textarea id="editor" spellcheck="false"></textarea>
    </section>
  </div>
</div>
<script>
let currentFile = 'trip-plan.md';
let lastContent = '';
let typingTimer = null;
let isTyping = false;

async function loadFile(name, checkMerge = false) {
  const r = await fetch('/apps/notes/api/file?name=' + encodeURIComponent(name));
  const d = await r.json();
  if (!d.exists) return;
  if (!isTyping && d.content !== lastContent) {
    const hadFlightBefore = lastContent.includes('MU5331');
    lastContent = d.content;
    document.getElementById('editor').value = d.content;
    if (checkMerge && !hadFlightBefore && d.content.includes('MU5331')) {
      const b = document.getElementById('mergeBanner');
      b.classList.add('show');
      const st = document.getElementById('saveState');
      st.textContent = '已完成双端并行合并';
      st.classList.add('merged');
    }
  }
}

function selectFile(name, el) {
  currentFile = name;
  isTyping = false;
  lastContent = '';
  document.querySelectorAll('.note-item').forEach(n => n.classList.remove('active'));
  el.classList.add('active');
  document.getElementById('docMeta').textContent = '文件：/workspace/' + name;
  loadFile(name, false);
}

document.getElementById('editor').addEventListener('input', (e) => {
  isTyping = true;
  const val = e.target.value;
  lastContent = val;
  document.getElementById('saveState').textContent = '正在保存…';
  clearTimeout(typingTimer);
  typingTimer = setTimeout(async () => {
    await fetch('/apps/notes/api/file', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name: currentFile, content: val }),
    });
    document.getElementById('saveState').textContent = '已保存至我的桌面';
    setTimeout(() => { isTyping = false; }, 600);
  }, 180);
});

loadFile(currentFile, false);
setInterval(() => loadFile(currentFile, true), 240);
</script>
</body>
</html>
"""


TRIPDESK_HTML = """<!doctype html>
<html lang="zh-CN" translate="no" class="notranslate">
<head>
<meta charset="utf-8" />
<meta name="google" content="notranslate" />
<title>TripDesk 企业差旅预订</title>
<style>
  * { box-sizing: border-box; }
  html, body {
    margin: 0; padding: 0; height: 100%; overflow: hidden;
    font-family: -apple-system, BlinkMacSystemFont, "Noto Sans CJK SC", "PingFang SC", system-ui, sans-serif;
    background: #f4f6fb; color: #0f172a;
  }
  .browser { display: flex; flex-direction: column; height: 100vh; }
  .safari-bar {
    height: 46px; padding: 0 18px; background: #eef1f6; border-bottom: 1px solid #d8dee9;
    display: flex; align-items: center; justify-content: space-between;
  }
  .traffic { display: flex; gap: 8px; align-items: center; }
  .dot { width: 12px; height: 12px; border-radius: 50%; }
  .dot.r { background: #ff5f57; } .dot.y { background: #febc2e; } .dot.g { background: #28c840; }
  .url-pill {
    background: #ffffff; border: 1px solid #cbd5e1; border-radius: 8px;
    padding: 5px 28px; font-size: 13px; color: #334155; font-weight: 500;
  }
  .tabs { display: flex; gap: 6px; }
  .tab {
    padding: 6px 14px; border-radius: 7px; border: none; font-size: 13px; font-weight: 600;
    cursor: pointer; background: transparent; color: #475569;
  }
  .tab.active { background: #ffffff; color: #0284c7; box-shadow: 0 1px 3px rgba(0,0,0,0.08); }

  .content { flex: 1; padding: 20px 26px; overflow-y: auto; }
  .route-hdr {
    display: flex; align-items: baseline; justify-content: space-between; margin-bottom: 16px;
  }
  .route-hdr h1 { margin: 0; font-size: 22px; font-weight: 700; letter-spacing: -0.02em; }
  .policy-note { font-size: 14px; color: #475569; }

  .columns { display: grid; grid-template-columns: 1.12fr 0.88fr; gap: 20px; }
  .col-title { font-size: 15px; font-weight: 700; color: #334155; margin: 0 0 10px; }

  .option-card {
    background: #ffffff; border: 2px solid #e2e8f0; border-radius: 14px;
    padding: 15px 18px; margin-bottom: 12px;
    display: flex; align-items: center; justify-content: space-between; gap: 12px;
    transition: border-color 0.16s ease, background-color 0.16s ease;
  }
  .option-card.selected { border-color: #0284c7; background: #f0f9ff; }
  .opt-main { display: flex; flex-direction: column; gap: 4px; }
  .opt-title { font-size: 16px; font-weight: 700; color: #0f172a; }
  .opt-sub { font-size: 13px; color: #475569; }
  .opt-good { color: #059669; font-weight: 600; }
  .opt-warn { color: #d97706; }

  .opt-right { display: flex; align-items: center; gap: 14px; flex-shrink: 0; }
  .price { font-size: 20px; font-weight: 700; color: #0f172a; font-variant-numeric: tabular-nums; }
  .select-btn {
    padding: 9px 16px; border-radius: 9px; border: 1px solid #0284c7;
    background: #0284c7; color: #ffffff; font-size: 14px; font-weight: 600; cursor: pointer;
    min-width: 112px;
  }
  .option-card.selected .select-btn { background: #059669; border-color: #059669; }

  .checkout-bar {
    height: 82px; padding: 0 26px; background: #ffffff; border-top: 1px solid #cbd5e1;
    display: flex; align-items: center; justify-content: space-between; gap: 16px;
  }
  .summary-title { font-size: 15px; font-weight: 700; color: #0f172a; }
  .summary-sub { font-size: 13px; color: #64748b; margin-top: 3px; }
  .pin-group { display: flex; align-items: center; gap: 10px; }
  #pinInput {
    width: 196px; padding: 10px 14px; border-radius: 9px; border: 1.5px solid #94a3b8;
    font-size: 15px; outline: none;
  }
  #pinInput:focus { border-color: #0284c7; box-shadow: 0 0 0 3px rgba(2,132,199,0.16); }
  #lockBtn {
    width: 108px; padding: 10px 0; border-radius: 9px; border: none;
    background: #0f172a; color: #ffffff; font-size: 15px; font-weight: 600; cursor: pointer;
    text-align: center;
  }
  .locked-banner {
    display: none; padding: 11px 20px; border-radius: 10px;
    background: #059669; color: #ffffff; font-size: 15px; font-weight: 700;
  }
  #draftView {
    display: none; background: #ffffff; border: 1px solid #cbd5e1; border-radius: 14px;
    padding: 24px 32px; font-size: 15px; line-height: 1.75; white-space: pre-wrap;
  }
</style>
</head>
<body>
<div class="browser">
  <div class="safari-bar">
    <div class="traffic"><span class="dot r"></span><span class="dot y"></span><span class="dot g"></span></div>
    <div class="url-pill">tripdesk.corp.internal / 上海 → 深圳 周五出差预订</div>
    <div class="tabs">
      <button id="tabBook" class="tab active" onclick="showTab('book')">机酒比价预订</button>
      <button id="tabDraft" class="tab" onclick="showTab('draft')">Agent 侧文档预览</button>
    </div>
  </div>

  <div class="content">
    <div id="bookView">
      <div class="route-hdr">
        <h1>周五（12月18日）上海 → 深圳 客户拜访差旅</h1>
        <span class="policy-note">差旅要求：10:00 前抵达福田会场 · 酒店单晚 &le; ¥650</span>
      </div>

      <div class="columns">
        <div>
          <h2 class="col-title">直飞航班（上海 → 深圳宝安）</h2>

          <div id="card-mu5331" class="option-card" style="cursor:pointer" onclick="pickFlight('MU5331', 680)">
            <div class="opt-main">
              <div class="opt-title">东方航空 MU5331 · 07:30 → 09:55</div>
              <div class="opt-sub">虹桥 T2 → 宝安 T3 · <span class="opt-good">赶得上 10:00 拜访 · 全天最低价</span></div>
            </div>
            <div class="opt-right">
              <span class="price">¥680</span>
              <button id="btn-mu5331" class="select-btn" onclick="pickFlight('MU5331', 680)">选择航班</button>
            </div>
          </div>

          <div id="card-ca1893" class="option-card" style="cursor:pointer" onclick="pickFlight('CA1893', 1150)">
            <div class="opt-main">
              <div class="opt-title">中国国航 CA1893 · 08:20 → 10:55</div>
              <div class="opt-sub">浦东 T2 → 宝安 T3 · <span class="opt-warn">10:55 落地，上午会议会迟到</span></div>
            </div>
            <div class="opt-right">
              <span class="price">¥1,150</span>
              <button id="btn-ca1893" class="select-btn" onclick="pickFlight('CA1893', 1150)">选择航班</button>
            </div>
          </div>

          <div id="card-cz3588" class="option-card" style="cursor:pointer" onclick="pickFlight('CZ3588', 740)">
            <div class="opt-main">
              <div class="opt-title">南方航空 CZ3588 · 13:30 → 15:55</div>
              <div class="opt-sub">虹桥 T2 → 宝安 T3 · <span class="opt-warn">下午抵达，错过上午演示</span></div>
            </div>
            <div class="opt-right">
              <span class="price">¥740</span>
              <button id="btn-cz3588" class="select-btn" onclick="pickFlight('CZ3588', 740)">选择航班</button>
            </div>
          </div>
        </div>

        <div>
          <h2 class="col-title">福田会展中心协议酒店（1 晚）</h2>

          <div id="card-atour" class="option-card" style="cursor:pointer" onclick="pickHotel('福田会展中心亚朵酒店', 520)">
            <div class="opt-main">
              <div class="opt-title">深圳福田会展中心亚朵酒店</div>
              <div class="opt-sub">距客户总部步行 5 分钟 · 双早 · <span class="opt-good">符合差标</span></div>
            </div>
            <div class="opt-right">
              <span class="price">¥520</span>
              <button id="btn-atour" class="select-btn" onclick="pickHotel('福田会展中心亚朵酒店', 520)">选择酒店</button>
            </div>
          </div>

          <div id="card-shangrila" class="option-card" style="cursor:pointer" onclick="pickHotel('福田香格里拉大酒店', 1680)">
            <div class="opt-main">
              <div class="opt-title">深圳福田香格里拉大酒店</div>
              <div class="opt-sub">距客户总部步行 8 分钟 · <span class="opt-warn">超出 ¥650 差标</span></div>
            </div>
            <div class="opt-right">
              <span class="price">¥1,680</span>
              <button id="btn-shangrila" class="select-btn" onclick="pickHotel('福田香格里拉大酒店', 1680)">选择酒店</button>
            </div>
          </div>
        </div>
      </div>
    </div>

    <div id="draftView">正在读取 Agent 工作区 /workspace/trip-plan.md ...</div>
  </div>

  <div class="checkout-bar">
    <div>
      <div id="sumTitle" class="summary-title">尚未选择航班与酒店</div>
      <div id="sumSub" class="summary-sub">选妥机酒后，需员工本人接管输入 4 位企业审批码完成锁单</div>
    </div>
    <div id="pinArea" class="pin-group">
      <input id="pinInput" type="text" placeholder="输入本人审批码 (8826)" onkeydown="if(event.key==='Enter') lockOrder()" />
      <button id="lockBtn" onclick="lockOrder()">确认锁单</button>
    </div>
    <div id="lockedBanner" class="locked-banner">✓ 预订已锁定 · 订单号 #TR-20261218（合计 ¥1,200）</div>
  </div>
</div>

<script>
let state = { flight: null, flightPrice: 0, hotel: null, hotelPrice: 0, locked: false };

async function syncState(extra = {}) {
  Object.assign(state, extra);
  await fetch('/api/tripdesk/state', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(state),
  });
  render();
}

function render() {
  const fMap = { 'MU5331': 'card-mu5331', 'CA1893': 'card-ca1893', 'CZ3588': 'card-cz3588' };
  Object.entries(fMap).forEach(([k, id]) => {
    const el = document.getElementById(id);
    const btn = el.querySelector('button');
    const sel = state.flight === k;
    el.classList.toggle('selected', sel);
    btn.textContent = sel ? '✓ 已选航班' : '选择航班';
  });
  const hMap = { '福田会展中心亚朵酒店': 'card-atour', '福田香格里拉大酒店': 'card-shangrila' };
  Object.entries(hMap).forEach(([k, id]) => {
    const el = document.getElementById(id);
    const btn = el.querySelector('button');
    const sel = state.hotel === k;
    el.classList.toggle('selected', sel);
    btn.textContent = sel ? '✓ 已选酒店' : '选择酒店';
  });
  const total = (state.flightPrice || 0) + (state.hotelPrice || 0);
  if (state.flight || state.hotel) {
    document.getElementById('sumTitle').textContent =
      `已选：${state.flight || '待选航班'} + ${state.hotel || '待选酒店'} · 合计 ¥${total}`;
  }
  if (state.locked) {
    document.getElementById('pinArea').style.display = 'none';
    const lb = document.getElementById('lockedBanner');
    lb.style.display = 'block';
    lb.textContent = `✓ 预订已锁定 · 订单号 #TR-20261218（${state.flight} + ${state.hotel} · ¥${total}）`;
  }
}

function pickFlight(code, price) { syncState({ flight: code, flightPrice: price }); }
function pickHotel(name, price) { syncState({ hotel: name, hotelPrice: price }); }

async function lockOrder() {
  const pin = document.getElementById('pinInput').value.trim();
  if (pin === '8826') {
    await syncState({ locked: true, order_id: 'TR-20261218' });
  } else {
    document.getElementById('sumSub').textContent = '审批码错误，请本人切入接管输入 8826';
    document.getElementById('sumSub').style.color = '#dc2626';
  }
}

async function showTab(which) {
  document.getElementById('tabBook').classList.toggle('active', which === 'book');
  document.getElementById('tabDraft').classList.toggle('active', which === 'draft');
  document.getElementById('bookView').style.display = which === 'book' ? 'block' : 'none';
  const dv = document.getElementById('draftView');
  dv.style.display = which === 'draft' ? 'block' : 'none';
  if (which === 'draft') {
    const r = await fetch('/api/cow/file?path=/trip-plan.md');
    const d = await r.json();
    dv.textContent = d.agent_content || '(空)';
  }
}

fetch('/api/tripdesk/state').then(r => r.json()).then(d => { Object.assign(state, d); render(); });
window.addEventListener('keydown', (e) => {
  const inp = document.getElementById('pinInput');
  if (!inp || state.locked || document.activeElement === inp) return;
  if (/^[0-9]$/.test(e.key)) {
    inp.focus();
  }
});
</script>
</body>
</html>
"""


async def notes_page(request: web.Request) -> web.Response:
    return web.Response(text=NOTES_HTML, content_type="text/html")


async def notes_get_file(request: web.Request) -> web.Response:
    name = Path(request.query.get("name", "trip-plan.md")).name
    target = HUMAN_WS / name
    if not target.is_file():
        return web.json_response({"exists": False, "name": name, "content": ""})
    return web.json_response(
        {"exists": True, "name": name, "content": target.read_text(encoding="utf-8", errors="replace")}
    )


async def notes_save_file(request: web.Request) -> web.Response:
    body = await request.json()
    name = Path(str(body.get("name", "trip-plan.md"))).name
    content = str(body.get("content", ""))
    target = HUMAN_WS / name
    target.write_text(content, encoding="utf-8")
    return web.json_response({"ok": True, "name": name, "bytes": len(content.encode("utf-8"))})


async def tripdesk_page(request: web.Request) -> web.Response:
    return web.Response(text=TRIPDESK_HTML, content_type="text/html")


async def tripdesk_get_state(request: web.Request) -> web.Response:
    return web.json_response(TRIPDESK_STATE)


async def tripdesk_set_state(request: web.Request) -> web.Response:
    body = await request.json()
    TRIPDESK_STATE.update(body)
    TRIPDESK_STATE["total"] = int(TRIPDESK_STATE.get("flightPrice") or 0) + int(
        TRIPDESK_STATE.get("hotelPrice") or 0
    )
    return web.json_response({"ok": True, "state": TRIPDESK_STATE})


def register_desktop_app_routes(app: web.Application) -> None:
    app.router.add_get("/apps/notes", notes_page)
    app.router.add_get("/apps/notes/api/file", notes_get_file)
    app.router.add_post("/apps/notes/api/file", notes_save_file)
    app.router.add_get("/tripdesk", tripdesk_page)
    app.router.add_get("/api/tripdesk/state", tripdesk_get_state)
    app.router.add_post("/api/tripdesk/state", tripdesk_set_state)
