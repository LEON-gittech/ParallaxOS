import RFB from "/novnc/core/rfb.js";

let activeSpace = "human";     // "human" | "agent"
let serverMode = "PEEK";       // Keep V_A streaming continuously for instant Space swipe & Live PiP!
let pipVisible = true;
let rfbHuman = null;
let rfbAgent = null;

const $ = (id) => document.getElementById(id);

function showToast(msg, ms = 3000) {
  const el = $("toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(el._t);
  el._t = setTimeout(() => el.classList.add("hidden"), ms);
}

function wsUrl(path) {
  const proto = location.protocol === "https:" ? "wss:" : "ws:";
  return `${proto}//${location.host}${path}`;
}

function connectBothSpaces() {
  if (!rfbHuman) {
    const hEl = $("vnc-human");
    hEl.innerHTML = "";
    rfbHuman = new RFB(hEl, wsUrl("/ws/vnc/human"));
    rfbHuman.scaleViewport = true;
    rfbHuman.resizeSession = false;
    rfbHuman.viewOnly = false;
    rfbHuman.addEventListener("disconnect", () => {
      rfbHuman = null;
      setTimeout(connectBothSpaces, 1500);
    });
  }
  if (!rfbAgent) {
    const aEl = $("vnc-agent");
    aEl.innerHTML = "";
    rfbAgent = new RFB(aEl, wsUrl("/ws/vnc/agent"));
    rfbAgent.scaleViewport = true;
    rfbAgent.resizeSession = false;
    rfbAgent.viewOnly = serverMode !== "TAKEOVER";
    rfbAgent.addEventListener("disconnect", () => {
      rfbAgent = null;
      setTimeout(connectBothSpaces, 1500);
    });
  }
}

// 30 FPS zero-latency Canvas mirror for the floating macOS PiP window
function startPipMirrorLoop() {
  const pipCanvas = $("pip-canvas");
  const ctx = pipCanvas.getContext("2d");
  function tick() {
    if (activeSpace === "human" && pipVisible) {
      const src = document.querySelector("#vnc-agent canvas");
      if (src && src.width > 0 && src.height > 0) {
        ctx.drawImage(src, 0, 0, pipCanvas.width, pipCanvas.height);
      }
    }
    requestAnimationFrame(tick);
  }
  requestAnimationFrame(tick);
}

async function setArbiterMode(mode) {
  serverMode = mode;
  if (rfbAgent) {
    rfbAgent.viewOnly = mode !== "TAKEOVER";
  }
  const r = await fetch("/api/mode", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ mode }),
  });
  const d = await r.json();
  if (d.ok) applyState(d.state);
}

async function switchSpace(target, takeControl = false) {
  activeSpace = target;
  window.activeSpace = target;
  $("space-track").className = target === "agent" ? "at-agent" : "at-human";
  $("seg-human").classList.toggle("active", target === "human");
  $("seg-agent").classList.toggle("active", target === "agent");
  $("seg-human").setAttribute("aria-selected", String(target === "human"));
  $("seg-agent").setAttribute("aria-selected", String(target === "agent"));
  $("active-space-app").textContent = target === "human" ? "备忘录" : "TripDesk 企业差旅";

  // Hide PiP while viewing full-screen Agent Space; restore when returning to My Space
  $("pip-window").classList.toggle("hidden", target === "agent" || !pipVisible);

  if (target === "human") {
    // Release control back to Agent if we had Takeover active
    if (serverMode === "TAKEOVER") {
      await setArbiterMode("PEEK");
    }
  } else {
    await setArbiterMode(takeControl ? "TAKEOVER" : "PEEK");
  }
}

async function toggleControl() {
  if (activeSpace !== "agent") {
    await switchSpace("agent", true);
    return;
  }
  const next = serverMode === "TAKEOVER" ? "PEEK" : "TAKEOVER";
  await setArbiterMode(next);
  showToast(next === "TAKEOVER" ? "已接管 Agent 桌面，现在可直接输入" : "已将控制权交还 Agent");
}

function togglePip() {
  if (activeSpace === "agent") {
    switchSpace("human");
    return;
  }
  pipVisible = !pipVisible;
  $("pip-window").classList.toggle("hidden", !pipVisible);
}

async function acceptTakeoverFromNotif() {
  $("macos-notif").classList.add("hidden");
  await switchSpace("agent", true);
}

function openSpotlight() {
  $("spotlight-backdrop").classList.remove("hidden");
  setTimeout(() => $("goal-input").focus(), 40);
}
function closeSpotlight() {
  $("spotlight-backdrop").classList.add("hidden");
}

function fillTripPreset() {
  const inp = $("goal-input");
  inp.value =
    "帮我去企业差旅选周五 10:00 前到深圳最划算的直飞航班和福田会展中心旁符合差标的酒店，把方案填进拜访计划第二部分，锁单前通知我输审批码。";
  inp.focus();
  inp.setSelectionRange(0, 0);
}

async function submitSpotlight(customGoal = null) {
  const goal = (customGoal || $("goal-input").value).trim();
  if (!goal) return;
  closeSpotlight();
  pipVisible = true;
  if (activeSpace === "human") {
    $("pip-window").classList.remove("hidden");
  }
  const r = await fetch("/api/agent/run", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ goal, max_steps: 10, allow_risky: true }),
  });
  const d = await r.json();
  if (d.ok) {
    applyState(d.state);
    showToast("已交办给 Agent 桌面后台执行，你可以继续编辑文档");
  } else {
    showToast("Agent 正忙：" + d.error);
  }
}

function applyState(st) {
  serverMode = st.mode || "PEEK";
  const inControl = serverMode === "TAKEOVER";
  if (rfbAgent) {
    rfbAgent.viewOnly = !inControl;
  }

  // Agent Space top HUD
  $("agent-observe-shield").classList.toggle("hidden", inControl);
  $("agent-hud-bar").classList.toggle("in-control", inControl);
  $("agent-hud-text").textContent = inControl
    ? "你正在直接控制 Agent 桌面（Agent 输入已冻结）"
    : "正在查看 Agent 桌面（只读模式，不干扰 Agent 操作）";
  $("btn-take-control").textContent = inControl ? "交还 Agent" : "接管操作";

  // Menu Bar Live Activity & Dot
  const running = Boolean(st.agent_running);
  const banner = st.takeover_banner;
  const dot = $("agent-dot");
  dot.className = "state-dot " + (banner ? "wait" : running ? "busy" : "idle");

  const statusText = st.agent_status || "Agent 空闲";
  $("activity-text").textContent = running ? `Agent: ${statusText}` : banner ? "等待你确认锁单" : "Agent 画中画";
  $("pip-status").textContent = running ? `Agent 桌面 · ${statusText}` : "Agent 桌面 · 实时画中画";

  // Live Animated Agent Pointer (1440x900)
  const cur = st.agent_cursor;
  const fresh = cur && cur.ts && Date.now() / 1000 - cur.ts < 12 && !inControl;
  for (const [elId, lblId] of [["full-agent-cursor", "full-agent-label"], ["pip-agent-cursor", null]]) {
    const el = $(elId);
    if (fresh) {
      el.style.left = `${(cur.x / 1440) * 100}%`;
      el.style.top = `${(cur.y / 900) * 100}%`;
      if (lblId && $(lblId)) $(lblId).textContent = cur.label || "Agent";
      el.classList.remove("hidden");
    } else {
      el.classList.add("hidden");
    }
  }

  // macOS Takeover Notification Banner
  if (banner && !inControl) {
    $("notif-title").textContent = banner.title || "需要你确认操作";
    $("notif-body").textContent = banner.message || "";
    $("macos-notif").classList.remove("hidden");
  } else if (inControl) {
    $("macos-notif").classList.add("hidden");
  }
}

function escapeHtml(s) {
  return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

async function refreshSyncStatus() {
  try {
    const r = await fetch("/api/cow/status");
    const d = await r.json();
    const files = d.files || [];
    const totalChanges = files.length;
    $("sync-count").textContent = String(totalChanges);
    $("sync-count").classList.toggle("hidden", totalChanges === 0);
    $("dock-badge").textContent = String(totalChanges);
    $("dock-badge").classList.toggle("hidden", totalChanges === 0);
    $("sync-heading").textContent =
      totalChanges > 0 ? `${totalChanges} 份文档有并行修改待合并（基线版本 ${d.epoch}）` : `所有文档均已同步（基线版本 ${d.epoch}）`;

    if (files.length === 0) {
      $("sync-file-list").innerHTML =
        `<div class="sync-item"><div class="sheet-desc">当前「我的桌面」与「Agent 桌面」没有未合并的差异。</div></div>`;
      return;
    }

    const statusLabel = {
      both_clean_merge: "双端并行修改不同段落 · 可自动无冲突合并",
      agent_only: "Agent 新增或修改 · 可直接合入",
      human_only: "仅你在我的桌面修改",
      both_identical: "双端修改一致",
      conflict: "同一行存在冲突 · 请选择保留版本",
    };

    $("sync-file-list").innerHTML = files
      .map((f) => {
        const warn = f.status === "conflict" || f.agent_state === "deleted";
        const label =
          f.agent_state === "deleted"
            ? "Agent 分支删除了此文件（你的桌面原件完好无损）"
            : statusLabel[f.status] || f.status;
        return `<div class="sync-item">
          <div class="sync-item-hdr">
            <span class="sync-filename">${escapeHtml(f.path)}</span>
            <span class="sync-status ${warn ? "warn" : ""}">${escapeHtml(label)}</span>
          </div>
          <div class="diff-columns">
            <div class="diff-box">
              <div class="diff-box-title">你在「我的桌面」的修改</div>
              <pre class="diff-pre">${escapeHtml(f.human_diff || "（未改动此文件）")}</pre>
            </div>
            <div class="diff-box">
              <div class="diff-box-title">Agent 在「Agent 桌面」的修改</div>
              <pre class="diff-pre">${escapeHtml(f.agent_diff || "（未改动此文件）")}</pre>
            </div>
          </div>
        </div>`;
      })
      .join("");
  } catch (_) {}
}

async function commitMerge() {
  const r = await fetch("/api/cow/commit", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ scope: "merge_all" }),
  });
  const d = await r.json();
  if (d.ok) {
    await refreshSyncStatus();
    closeSheet();
    showToast("已无冲突合并至你的文档，备忘录已实时刷新");
  } else {
    showToast("存在同行冲突，请先撤回或手动确认");
  }
}

async function revertAgent() {
  const r = await fetch("/api/cow/rollback_agent", { method: "POST" });
  const d = await r.json();
  await refreshSyncStatus();
  showToast(`已撤回 Agent 侧全部未合并改动（耗时 ${d.rollback_ms} ms）`);
}

async function simulateAgentDelete() {
  await fetch("/api/cow/demo_parallel_write", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ kind: "agent_rm_rf" }),
  });
  await refreshSyncStatus();
  showToast("已在 Agent 沙盒执行 rm -rf /workspace/* — 你的桌面文档完好无损，点「撤回 Agent 改动」即可秒级恢复");
}

async function runIsolationCheck() {
  $("privacy-list").innerHTML = `<div class="privacy-row"><span class="sheet-desc">正在 Agent 命名空间内执行内核级越权测试…</span></div>`;
  const r = await fetch("/api/isolation/probe", { method: "POST" });
  const d = await r.json();
  $("privacy-list").innerHTML = (d.checks || [])
    .map(
      (c) => `<div class="privacy-row">
        <div>
          <div class="privacy-name">${escapeHtml(c.name)}</div>
          <div class="privacy-detail">${escapeHtml(c.out || "(已拦截)")}</div>
        </div>
        <span class="privacy-ok">${c.passed ? "✓ 已验证通过" : "未通过"}</span>
      </div>`
    )
    .join("");
}

function openSheet(which) {
  $("sheet-backdrop").classList.remove("hidden");
  const isSync = which === "sync";
  $("sheet-tab-sync").classList.toggle("active", isSync);
  $("sheet-tab-privacy").classList.toggle("active", !isSync);
  $("sheet-sync").classList.toggle("hidden", !isSync);
  $("sheet-privacy").classList.toggle("hidden", isSync);
  if (isSync) refreshSyncStatus();
  else runIsolationCheck();
}

function closeSheet() {
  $("sheet-backdrop").classList.add("hidden");
}

function connectEvents() {
  const ws = new WebSocket(wsUrl("/ws/events"));
  ws.onmessage = (ev) => {
    try {
      const msg = JSON.parse(ev.data);
      if (msg.state) applyState(msg.state);
    } catch (_) {}
  };
  ws.onclose = () => setTimeout(connectEvents, 1500);
}

// Keyboard shortcuts: Alt+A switches Spaces smoothly; Alt+Space opens Spotlight
window.addEventListener("keydown", (e) => {
  if (e.altKey && (e.key === "a" || e.key === "A")) {
    e.preventDefault();
    if (e.shiftKey) {
      switchSpace("agent", true);
    } else {
      switchSpace(activeSpace === "human" ? "agent" : "human", false);
    }
  } else if (e.altKey && e.code === "Space") {
    e.preventDefault();
    openSpotlight();
  } else if (e.key === "Escape") {
    closeSpotlight();
    closeSheet();
  }
});

Object.assign(window, {
  activeSpace,
  switchSpace,
  toggleControl,
  togglePip,
  acceptTakeoverFromNotif,
  openSpotlight,
  closeSpotlight,
  fillTripPreset,
  submitSpotlight,
  openSheet,
  closeSheet,
  commitMerge,
  revertAgent,
  simulateAgentDelete,
  runIsolationCheck,
});

// Initialize both hot VNC spaces in PEEK mode so PiP & Space Swipe are instant (0ms reconnect!)
setArbiterMode("PEEK");
connectBothSpaces();
startPipMirrorLoop();
connectEvents();
refreshSyncStatus();
setInterval(refreshSyncStatus, 2200);
