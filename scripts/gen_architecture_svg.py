#!/usr/bin/env python3
"""
Generate publication-grade vector SVG architecture diagrams for ParallaxOS v0.0.1:
  - assets/architecture.svg    (English README.md)
  - assets/architecture_cn.svg (Chinese README_CN.md)

Follows a strict 3-tier x 3-column orthogonal grid (1200x760) with zero crossing connectors,
role-consistent semantic color families, high-contrast dark/accent ink (no washed-out gray text),
and self-contained light card framing that renders cleanly in both GitHub Light and Dark themes.
"""
from __future__ import annotations

from html import escape
from pathlib import Path


def build_svg(lang: str) -> str:
    zh = lang == "zh"
    font_stack = (
        '-apple-system, BlinkMacSystemFont, "PingFang SC", "Noto Sans CJK SC", "Segoe UI", Inter, Roboto, sans-serif'
    )
    mono_stack = 'ui-monospace, SFMono-Regular, "SF Mono", Menlo, Consolas, "Noto Sans Mono CJK SC", monospace'

    t = {
        "title": (
            "ParallaxOS v0.0.1 — 后 AGI 时代双主体并行桌面系统架构"
            if zh
            else "ParallaxOS v0.0.1 — Dual-Principal Desktop OS Architecture"
        ),
        "leg_h": "人类主体域 (P_H)" if zh else "Human Realm (P_H)",
        "leg_c": "OS 仲裁控制面" if zh else "OS Control Spine",
        "leg_a": "bwrap 内核沙盒 (P_A)" if zh else "bwrap Sandbox (P_A)",
        "leg_s": "MVCC 并行文件系统" if zh else "MVCC CoW Storage",
        # Tier 1
        "t1_hdr": (
            "macOS 风格统一桌面交互外壳 (:8080)"
            if zh
            else "macOS-Style Unified Desktop Shell (:8080)"
        ),
        "seg_h": "我的桌面 · V_H" if zh else "My Space · V_H",
        "seg_a": "Agent 桌面 · V_A" if zh else "Agent Space · V_A",
        "t1_l_title": "我的桌面 (1440×900 原生全幅)" if zh else "My Space (1440×900 Native 1:1)",
        "t1_l_sub": "独占键鼠与输入焦点 · 零弹窗抢占" if zh else "Exclusive Human Focus · Zero Cursor Theft",
        "t1_c_title": "60fps 零重连横滑 · 并行合并面板" if zh else "60fps Space Swipe & Sync Sheet",
        "t1_c_sub": "0ms 黑屏切换 · 三方对比合入与毫秒撤回" if zh else "0ms Reconnect · 3-Way Diff & <1ms Rollback",
        "t1_r_title": "30fps 实时画中画 · 无缝接管横幅" if zh else "30fps Live PiP & Takeover Banner",
        "t1_r_sub": "右下角实时镜像光标 · Spotlight 交办任务" if zh else "Live Corner Mirror · Spotlight Task Prompt",
        # Corridor 1->2
        "c12_l": "直连全读写 WebSocket RFB" if zh else "Direct R/W WebSocket RFB",
        "c12_c": "状态切换与合并 REST / WS" if zh else "Mode & Sync REST / Events WS",
        "c12_r": "受仲裁 V_A 视频流与接管通道" if zh else "Arbiter-Gated V_A Stream",
        # Tier 2 Left (Human)
        "t2_h_hdr": "人类主体域 P_H · UID 1001" if zh else "HUMAN PRINCIPAL REALM · P_H (UID 1001)",
        "h1_t": "独立无头 Wayland 合成器 V_H" if zh else "Isolated Headless Wayland V_H",
        "h1_s": "sway (wayland-human) + wayvnc :5901",
        "h2_t": "人类桌面应用与协同 AI Harness" if zh else "Human Apps & Co-Pilot Harnesses",
        "h2_s": "备忘录 · Codex / Claude Code (直接读写 Δ_H)" if zh else "Notes · Codex / Claude Code CLI (on Δ_H)",
        "h3_t": "私人机密主目录 (/home/human)" if zh else "Private Human Vault (/home/human)",
        "h3_s": ".ssh/id_rsa 私钥 · 私人机密文档 (0700)" if zh else ".ssh/id_rsa · Confidential Notes (mode 0700)",
        # Tier 2 Center (Control Spine)
        "t2_c_hdr": "ParallaxOS 内核仲裁与安全中枢" if zh else "PARALLAXOS CONTROL & SECURITY SPINE",
        "c1_t": "RFB 3.8 协议层视窗仲裁器" if zh else "Wire-Level RFB 3.8 View Arbiter",
        "c1_s1": "PEEK 只读：服务端丢弃键鼠与剪贴板写入包" if zh else "PEEK: Drops Key, Pointer & Clipboard Packets",
        "c1_s2": "TAKEOVER 接管：原子冻结 Agent Seat_A 租约" if zh else "TAKEOVER: Freezes Agent Seat_A Input Lease",
        "c2_t": "OS 托管模型凭据代理" if zh else "OS LLM Credential Proxy",
        "c2_s1": "沙盒外注入密钥 (/etc/postagi/secrets)" if zh else "Injects API Key Outside Sandbox (/etc/postagi)",
        "c2_s2": "回环网关 /internal/llm/v1/messages" if zh else "Loopback /internal/llm/v1/messages -> LLM",
        "c3_t": "✕ 内核硬隔离：阻断偷拍 V_H · 禁读私钥与明文 Key" if zh else "✕ Kernel Wall: Blocks V_H Capture, ~/.ssh & Raw Key",
        # Tier 2 Right (Agent)
        "t2_a_hdr": "Agent 主体域 P_A · UID 1002 (bwrap 沙盒)" if zh else "AGENT REALM · P_A (UID 1002 · bwrap SANDBOX)",
        "a1_t": "独立无头 Wayland 合成器 V_A" if zh else "Isolated Headless Wayland V_A",
        "a1_s": "sway (wayland-agent) + wayvnc :5902",
        "a2_t": "开源 Skydive 运行时 (localdive)" if zh else "Open-Source Skydive CUA (localdive)",
        "a2_s": "grim 视觉截屏 + 缓动光标 RFB 键鼠注入" if zh else "grim Screen Capture + Smooth RFB Actuator",
        "a3_t": "沙盒应用与 CoW 工作区终端" if zh else "Sandboxed Apps & CoW Shell",
        "a3_s": "TripDesk 企业差旅 · 独立 PID / IPC / /tmp" if zh else "TripDesk Browser · Unshared PID / IPC / /tmp",
        # Horizontal bridge labels
        "hb_top": "帧流 / 租约" if zh else "RFB / Lease",
        "hb_bot": "无密钥调用" if zh else "Keyless HTTP",
        # Corridor 2->3
        "c23_l": "人类 VFS 挂载 (/workspace)" if zh else "Human VFS Mount (/workspace)",
        "c23_c": "三方合并与撤回控制 (:18081)" if zh else "3-Way Merge & Rollback (:18081)",
        "c23_r": "bwrap 绑定挂载 (/workspace)" if zh else "bwrap Bind Mount (/workspace)",
        # Tier 3 (MVCC CoWFS)
        "t3_hdr": (
            "PostAGI-CoWFS — 双挂载点 FUSE3 MVCC 写时复制并行文件系统"
            if zh
            else "PostAGI-CoWFS — Dual-Mount FUSE3 MVCC Copy-on-Write Workspace Filesystem"
        ),
        "s_l_t": "人类写分支：Base(Eₖ) + Δ_H" if zh else "Human Write Branch: Base(Eₖ) + Δ_H",
        "s_l_s": "无锁并行读 · 备忘录实时编辑互不阻塞" if zh else "Lock-Free Parallel Reads · Live Notes Edits",
        "s_c_t": "不可变基线快照 Base(Eₖ) → Base(Eₖ₊₁)" if zh else "Immutable Snapshot Base(Eₖ) → Base(Eₖ₊₁)",
        "s_c_s": "git merge-file 自动三方合并 · 白化墓碑记录" if zh else "git merge-file 3-Way Commit · Whiteout Tombstones",
        "s_r_t": "Agent 写分支：Base(Eₖ) + Δ_A" if zh else "Agent Write Branch: Base(Eₖ) + Δ_A",
        "s_r_s": "rm -rf 破坏完全隔离 · 0.48 ms 秒级无损撤回" if zh else "rm -rf Contained · 0.48 ms Instant Rollback",
        "merge_lbl": "合入" if zh else "merge",
    }

    def pill(cx: float, cy: float, text: str, stroke: str, ink: str, fill: str = "#FFFFFF", w: int | None = None) -> str:
        est_w = w or max(110, int(len(text) * (13.8 if zh else 8.0) + 26))
        x = cx - est_w / 2
        y = cy - 13
        return (
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{est_w}" height="26" rx="13" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="1.5"/>'
            f'<text x="{cx:.1f}" y="{cy + 4.5:.1f}" text-anchor="middle" '
            f'font-family=\'{font_stack}\' font-size="12.5" font-weight="700" fill="{ink}">{escape(text)}</text>'
        )

    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 760" width="1200" height="760" role="img" aria-label="{escape(t['title'])}">
  <defs>
    <filter id="cardShadow" x="-2%" y="-2%" width="104%" height="106%">
      <feDropShadow dx="0" dy="3" stdDeviation="5" flood-color="#0F172A" flood-opacity="0.06"/>
    </filter>
    <marker id="arrBlue" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">
      <path d="M 1 1.5 L 8.5 5 L 1 8.5 z" fill="#0284C7"/>
    </marker>
    <marker id="arrSlate" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">
      <path d="M 1 1.5 L 8.5 5 L 1 8.5 z" fill="#334155"/>
    </marker>
    <marker id="arrAmber" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">
      <path d="M 1 1.5 L 8.5 5 L 1 8.5 z" fill="#D97706"/>
    </marker>
    <marker id="arrGreen" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">
      <path d="M 1 1.5 L 8.5 5 L 1 8.5 z" fill="#059669"/>
    </marker>
  </defs>

  <!-- Self-contained Studio Canvas (crisp on both GitHub Light and Dark themes) -->
  <rect x="4" y="4" width="1192" height="752" rx="20" fill="#FFFFFF" stroke="#CBD5E1" stroke-width="1.5"/>

  <!-- Top Header & Semantic Role Legend -->
  <text x="32" y="43" font-family='{font_stack}' font-size="18.5" font-weight="800" fill="#0F172A" letter-spacing="-0.3">{escape(t['title'])}</text>

  <g transform="translate(580, 23)">
    <rect x="0" y="0" width="144" height="26" rx="13" fill="#F0F9FF" stroke="#0284C7" stroke-width="1.3"/>
    <circle cx="14" cy="13" r="4.5" fill="#0284C7"/>
    <text x="25" y="17.5" font-family='{font_stack}' font-size="11.5" font-weight="700" fill="#0369A1">{escape(t['leg_h'])}</text>

    <rect x="152" y="0" width="130" height="26" rx="13" fill="#F8FAFC" stroke="#475569" stroke-width="1.3"/>
    <circle cx="166" cy="13" r="4.5" fill="#334155"/>
    <text x="177" y="17.5" font-family='{font_stack}' font-size="11.5" font-weight="700" fill="#1E293B">{escape(t['leg_c'])}</text>

    <rect x="290" y="0" width="156" height="26" rx="13" fill="#FFFBEB" stroke="#D97706" stroke-width="1.5" stroke-dasharray="4 2.5"/>
    <circle cx="304" cy="13" r="4.5" fill="#D97706"/>
    <text x="315" y="17.5" font-family='{font_stack}' font-size="11.5" font-weight="700" fill="#B45309">{escape(t['leg_a'])}</text>

    <rect x="454" y="0" width="136" height="26" rx="13" fill="#ECFDF5" stroke="#059669" stroke-width="1.3"/>
    <circle cx="468" cy="13" r="4.5" fill="#059669"/>
    <text x="479" y="17.5" font-family='{font_stack}' font-size="11.5" font-weight="700" fill="#047857">{escape(t['leg_s'])}</text>
  </g>

  <!-- ===================================================================== -->
  <!-- TIER 1: macOS-Style ParallaxOS Desktop Shell (:8080)                  -->
  <!-- ===================================================================== -->
  <g filter="url(#cardShadow)">
    <rect x="32" y="68" width="1136" height="132" rx="16" fill="#F8FAFC" stroke="#94A3B8" stroke-width="1.6"/>
  </g>
  <rect x="33" y="69" width="1134" height="38" rx="15" fill="#EEF2F7"/>
  <line x1="32" y1="107" x2="1168" y2="107" stroke="#CBD5E1" stroke-width="1.2"/>

  <!-- macOS Traffic Lights -->
  <circle cx="54" cy="88" r="5.5" fill="#FF5F57"/>
  <circle cx="72" cy="88" r="5.5" fill="#FEBC2E"/>
  <circle cx="90" cy="88" r="5.5" fill="#28C840"/>
  <text x="110" y="93" font-family='{font_stack}' font-size="14.5" font-weight="800" fill="#0F172A">{escape(t['t1_hdr'])}</text>

  <!-- Segmented Space Switcher in Top Bar -->
  <rect x="780" y="75" width="368" height="26" rx="8" fill="#CBD5E1"/>
  <rect x="783" y="77.5" width="180" height="21" rx="6" fill="#FFFFFF"/>
  <text x="873" y="92" text-anchor="middle" font-family='{font_stack}' font-size="12" font-weight="700" fill="#0369A1">{escape(t['seg_h'])}</text>
  <circle cx="988" cy="88" r="4" fill="#059669"/>
  <text x="1062" y="92" text-anchor="middle" font-family='{font_stack}' font-size="12" font-weight="700" fill="#1E293B">{escape(t['seg_a'])}</text>

  <!-- Tier 1 Sub-cards aligned with the 3 vertical columns (centers: 204, 600, 996) -->
  <rect x="52" y="119" width="304" height="68" rx="11" fill="#FFFFFF" stroke="#38BDF8" stroke-width="1.6"/>
  <text x="204" y="146" text-anchor="middle" font-family='{font_stack}' font-size="14.5" font-weight="800" fill="#0369A1">{escape(t['t1_l_title'])}</text>
  <text x="204" y="170" text-anchor="middle" font-family='{font_stack}' font-size="12.5" font-weight="600" fill="#0F172A">{escape(t['t1_l_sub'])}</text>

  <rect x="424" y="119" width="352" height="68" rx="11" fill="#FFFFFF" stroke="#64748B" stroke-width="1.6"/>
  <text x="600" y="146" text-anchor="middle" font-family='{font_stack}' font-size="14.5" font-weight="800" fill="#0F172A">{escape(t['t1_c_title'])}</text>
  <text x="600" y="170" text-anchor="middle" font-family='{font_stack}' font-size="12.5" font-weight="600" fill="#334155">{escape(t['t1_c_sub'])}</text>

  <rect x="844" y="119" width="304" height="68" rx="11" fill="#FFFFFF" stroke="#F59E0B" stroke-width="1.6"/>
  <text x="996" y="146" text-anchor="middle" font-family='{font_stack}' font-size="14.5" font-weight="800" fill="#B45309">{escape(t['t1_r_title'])}</text>
  <text x="996" y="170" text-anchor="middle" font-family='{font_stack}' font-size="12.5" font-weight="600" fill="#0F172A">{escape(t['t1_r_sub'])}</text>

  <!-- ===================================================================== -->
  <!-- CORRIDOR 1 -> 2 (y = 200 .. 258)                                      -->
  <!-- ===================================================================== -->
  <!-- Left: Shell <-> Human V_H -->
  <line x1="204" y1="204" x2="204" y2="253" stroke="#0284C7" stroke-width="2.4" marker-start="url(#arrBlue)" marker-end="url(#arrBlue)"/>
  {pill(204, 229, t['c12_l'], "#0284C7", "#0369A1", "#F0F9FF", 210)}

  <!-- Center: Shell <-> Control Spine -->
  <line x1="600" y1="204" x2="600" y2="253" stroke="#334155" stroke-width="2.4" marker-start="url(#arrSlate)" marker-end="url(#arrSlate)"/>
  {pill(600, 229, t['c12_c'], "#475569", "#0F172A", "#F8FAFC", 222)}

  <!-- Right: Shell PiP/Takeover <-> RFB Arbiter (clean orthogonal dogleg into Control Spine top-right!) -->
  <path d="M 996 204 L 996 229 L 732 229 L 732 253" fill="none" stroke="#D97706" stroke-width="2.4" marker-start="url(#arrAmber)" marker-end="url(#arrAmber)"/>
  {pill(896, 229, t['c12_r'], "#D97706", "#B45309", "#FFFBEB", 216)}

  <!-- ===================================================================== -->
  <!-- TIER 2: Dual Principal Realms + OS Control & Security Spine           -->
  <!-- ===================================================================== -->

  <!-- LEFT COLUMN (x=32..376, w=344): Human Principal Realm P_H -->
  <g filter="url(#cardShadow)">
    <rect x="32" y="258" width="344" height="292" rx="16" fill="#F0F9FF" stroke="#0284C7" stroke-width="2"/>
  </g>
  <rect x="33" y="259" width="342" height="36" rx="15" fill="#E0F2FE"/>
  <text x="204" y="282" text-anchor="middle" font-family='{font_stack}' font-size="13" font-weight="800" fill="#0369A1" letter-spacing="0.3">{escape(t['t2_h_hdr'])}</text>

  <rect x="50" y="308" width="308" height="68" rx="11" fill="#FFFFFF" stroke="#38BDF8" stroke-width="1.5"/>
  <text x="204" y="335" text-anchor="middle" font-family='{font_stack}' font-size="14.5" font-weight="800" fill="#0F172A">{escape(t['h1_t'])}</text>
  <text x="204" y="358" text-anchor="middle" font-family='{mono_stack}' font-size="12.5" font-weight="600" fill="#0369A1">{escape(t['h1_s'])}</text>

  <rect x="50" y="388" width="308" height="68" rx="11" fill="#FFFFFF" stroke="#38BDF8" stroke-width="1.5"/>
  <text x="204" y="415" text-anchor="middle" font-family='{font_stack}' font-size="14.5" font-weight="800" fill="#0F172A">{escape(t['h2_t'])}</text>
  <text x="204" y="438" text-anchor="middle" font-family='{font_stack}' font-size="12.5" font-weight="600" fill="#0369A1">{escape(t['h2_s'])}</text>

  <rect x="50" y="468" width="308" height="66" rx="11" fill="#FFFFFF" stroke="#0284C7" stroke-width="1.6"/>
  <text x="204" y="495" text-anchor="middle" font-family='{font_stack}' font-size="14" font-weight="800" fill="#0369A1">{escape(t['h3_t'])}</text>
  <text x="204" y="518" text-anchor="middle" font-family='{mono_stack}' font-size="12" font-weight="600" fill="#0F172A">{escape(t['h3_s'])}</text>

  <!-- CENTER COLUMN (x=414..786, w=372): ParallaxOS Control & Security Spine -->
  <g filter="url(#cardShadow)">
    <rect x="414" y="258" width="372" height="292" rx="16" fill="#F8FAFC" stroke="#334155" stroke-width="2"/>
  </g>
  <rect x="415" y="259" width="370" height="36" rx="15" fill="#E2E8F0"/>
  <text x="600" y="282" text-anchor="middle" font-family='{font_stack}' font-size="13" font-weight="800" fill="#0F172A" letter-spacing="0.3">{escape(t['t2_c_hdr'])}</text>

  <!-- Box C1: RFB 3.8 Wire-Level View Arbiter -->
  <rect x="432" y="308" width="336" height="80" rx="11" fill="#FFFFFF" stroke="#475569" stroke-width="1.6"/>
  <text x="600" y="331" text-anchor="middle" font-family='{font_stack}' font-size="14.5" font-weight="800" fill="#0F172A">{escape(t['c1_t'])}</text>
  <text x="600" y="353" text-anchor="middle" font-family='{font_stack}' font-size="12.2" font-weight="700" fill="#0369A1">{escape(t['c1_s1'])}</text>
  <text x="600" y="373" text-anchor="middle" font-family='{font_stack}' font-size="12.2" font-weight="700" fill="#047857">{escape(t['c1_s2'])}</text>

  <!-- Box C2: OS Credential Proxy -->
  <rect x="432" y="398" width="336" height="76" rx="11" fill="#FFFFFF" stroke="#475569" stroke-width="1.6"/>
  <text x="600" y="421" text-anchor="middle" font-family='{font_stack}' font-size="14.5" font-weight="800" fill="#0F172A">{escape(t['c2_t'])}</text>
  <text x="600" y="442" text-anchor="middle" font-family='{font_stack}' font-size="12.2" font-weight="600" fill="#334155">{escape(t['c2_s1'])}</text>
  <text x="600" y="461" text-anchor="middle" font-family='{mono_stack}' font-size="11.8" font-weight="700" fill="#B45309">{escape(t['c2_s2'])}</text>

  <!-- Box C3: Hard Kernel Isolation Wall -->
  <rect x="432" y="486" width="336" height="48" rx="11" fill="#FEF2F2" stroke="#DC2626" stroke-width="1.6"/>
  <text x="600" y="515" text-anchor="middle" font-family='{font_stack}' font-size="12.5" font-weight="800" fill="#B91C1C">{escape(t['c3_t'])}</text>

  <!-- RIGHT COLUMN (x=824..1168, w=344): Agent Principal Realm P_A (bwrap Sandbox) -->
  <g filter="url(#cardShadow)">
    <rect x="824" y="258" width="344" height="292" rx="16" fill="#FFFBEB" stroke="#D97706" stroke-width="2.4" stroke-dasharray="7 4"/>
  </g>
  <rect x="826" y="260" width="340" height="35" rx="14" fill="#FEF3C7"/>
  <text x="996" y="282" text-anchor="middle" font-family='{font_stack}' font-size="12.5" font-weight="800" fill="#B45309" letter-spacing="0.2">{escape(t['t2_a_hdr'])}</text>

  <rect x="842" y="308" width="308" height="68" rx="11" fill="#FFFFFF" stroke="#F59E0B" stroke-width="1.5"/>
  <text x="996" y="335" text-anchor="middle" font-family='{font_stack}' font-size="14.5" font-weight="800" fill="#0F172A">{escape(t['a1_t'])}</text>
  <text x="996" y="358" text-anchor="middle" font-family='{mono_stack}' font-size="12.5" font-weight="600" fill="#B45309">{escape(t['a1_s'])}</text>

  <rect x="842" y="398" width="308" height="68" rx="11" fill="#FFFFFF" stroke="#F59E0B" stroke-width="1.5"/>
  <text x="996" y="425" text-anchor="middle" font-family='{font_stack}' font-size="14.5" font-weight="800" fill="#0F172A">{escape(t['a2_t'])}</text>
  <text x="996" y="448" text-anchor="middle" font-family='{font_stack}' font-size="12.5" font-weight="600" fill="#B45309">{escape(t['a2_s'])}</text>

  <rect x="842" y="476" width="308" height="58" rx="11" fill="#FFFFFF" stroke="#D97706" stroke-width="1.5"/>
  <text x="996" y="501" text-anchor="middle" font-family='{font_stack}' font-size="14" font-weight="800" fill="#0F172A">{escape(t['a3_t'])}</text>
  <text x="996" y="522" text-anchor="middle" font-family='{font_stack}' font-size="12.2" font-weight="600" fill="#B45309">{escape(t['a3_s'])}</text>

  <!-- Internal vertical link inside Agent Realm: Skydive (a2) <-> Wayland V_A (a1) -->
  <line x1="996" y1="395" x2="996" y2="379" stroke="#D97706" stroke-width="2.2" marker-end="url(#arrAmber)"/>

  <!-- Horizontal Bridges between Control Spine (x=768) and Agent Realm (x=842) -->
  <line x1="772" y1="342" x2="838" y2="342" stroke="#334155" stroke-width="2.3" marker-start="url(#arrSlate)" marker-end="url(#arrSlate)"/>
  <rect x="769" y="315" width="72" height="20" rx="6" fill="#FFFFFF" stroke="#64748B" stroke-width="1.2"/>
  <text x="805" y="329" text-anchor="middle" font-family='{font_stack}' font-size="10.8" font-weight="700" fill="#1E293B">{escape(t['hb_top'])}</text>

  <line x1="838" y1="436" x2="772" y2="436" stroke="#D97706" stroke-width="2.3" marker-end="url(#arrAmber)"/>
  <rect x="767" y="409" width="76" height="20" rx="6" fill="#FFFBEB" stroke="#D97706" stroke-width="1.2"/>
  <text x="805" y="423" text-anchor="middle" font-family='{font_stack}' font-size="10.8" font-weight="700" fill="#B45309">{escape(t['hb_bot'])}</text>

  <!-- ===================================================================== -->
  <!-- CORRIDOR 2 -> 3 (y = 550 .. 606)                                      -->
  <!-- ===================================================================== -->
  <line x1="204" y1="554" x2="204" y2="601" stroke="#059669" stroke-width="2.4" marker-start="url(#arrGreen)" marker-end="url(#arrGreen)"/>
  {pill(204, 578, t['c23_l'], "#059669", "#047857", "#ECFDF5", 216)}

  <line x1="600" y1="554" x2="600" y2="601" stroke="#059669" stroke-width="2.4" marker-start="url(#arrGreen)" marker-end="url(#arrGreen)"/>
  {pill(600, 578, t['c23_c'], "#059669", "#047857", "#ECFDF5", 232)}

  <line x1="996" y1="554" x2="996" y2="601" stroke="#059669" stroke-width="2.4" marker-start="url(#arrGreen)" marker-end="url(#arrGreen)"/>
  {pill(996, 578, t['c23_r'], "#059669", "#047857", "#ECFDF5", 216)}

  <!-- ===================================================================== -->
  <!-- TIER 3: PostAGI-CoWFS (Dual-Mount FUSE3 MVCC Workspace)               -->
  <!-- ===================================================================== -->
  <g filter="url(#cardShadow)">
    <rect x="32" y="606" width="1136" height="134" rx="16" fill="#ECFDF5" stroke="#059669" stroke-width="2"/>
  </g>
  <rect x="33" y="607" width="1134" height="35" rx="15" fill="#D1FAE5"/>
  <text x="600" y="630" text-anchor="middle" font-family='{font_stack}' font-size="14" font-weight="800" fill="#065F46">{escape(t['t3_hdr'])}</text>

  <!-- Left Branch: Base(E_k) + Delta_H -->
  <rect x="52" y="654" width="304" height="72" rx="11" fill="#FFFFFF" stroke="#0284C7" stroke-width="1.8"/>
  <text x="204" y="682" text-anchor="middle" font-family='{font_stack}' font-size="14.5" font-weight="800" fill="#0369A1">{escape(t['s_l_t'])}</text>
  <text x="204" y="707" text-anchor="middle" font-family='{font_stack}' font-size="12.3" font-weight="600" fill="#0F172A">{escape(t['s_l_s'])}</text>

  <!-- Center Epoch Snapshot: Base(E_k) -> E_{{k+1}} -->
  <rect x="420" y="654" width="360" height="72" rx="11" fill="#FFFFFF" stroke="#059669" stroke-width="2.2"/>
  <text x="600" y="682" text-anchor="middle" font-family='{font_stack}' font-size="14.5" font-weight="800" fill="#065F46">{escape(t['s_c_t'])}</text>
  <text x="600" y="707" text-anchor="middle" font-family='{font_stack}' font-size="12.3" font-weight="600" fill="#0F172A">{escape(t['s_c_s'])}</text>

  <!-- Right Branch: Base(E_k) + Delta_A -->
  <rect x="844" y="654" width="304" height="72" rx="11" fill="#FFFFFF" stroke="#D97706" stroke-width="1.8"/>
  <text x="996" y="682" text-anchor="middle" font-family='{font_stack}' font-size="14.5" font-weight="800" fill="#B45309">{escape(t['s_r_t'])}</text>
  <text x="996" y="707" text-anchor="middle" font-family='{font_stack}' font-size="12.3" font-weight="600" fill="#0F172A">{escape(t['s_r_s'])}</text>

  <!-- 3-Way Merge Arrows into Base(E_{{k+1}}) -->
  <line x1="360" y1="690" x2="415" y2="690" stroke="#059669" stroke-width="2.2" marker-end="url(#arrGreen)"/>
  <text x="387" y="682" text-anchor="middle" font-family='{font_stack}' font-size="11.5" font-weight="800" fill="#047857">{escape(t['merge_lbl'])}</text>

  <line x1="840" y1="690" x2="785" y2="690" stroke="#059669" stroke-width="2.2" marker-end="url(#arrGreen)"/>
  <text x="813" y="682" text-anchor="middle" font-family='{font_stack}' font-size="11.5" font-weight="800" fill="#047857">{escape(t['merge_lbl'])}</text>
</svg>
'''
    return svg


def main() -> None:
    repo = Path(__file__).resolve().parent.parent
    assets = repo / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    (assets / "architecture.svg").write_text(build_svg("en"), encoding="utf-8")
    (assets / "architecture_cn.svg").write_text(build_svg("zh"), encoding="utf-8")
    print("GENERATED_SVGS_OK")


if __name__ == "__main__":
    main()
