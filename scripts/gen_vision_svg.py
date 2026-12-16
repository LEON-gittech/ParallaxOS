#!/usr/bin/env python3
"""
Generate High-Level Post-AGI Human-Agent Collaboration Paradigm Schematics:
  - assets/collaboration_vision.svg    (English README.md)
  - assets/collaboration_vision_cn.svg (Chinese README_CN.md)

Contrasts today's broken dichotomy (Left: Shared Single Desktop vs. Disconnected Cloud VM)
against ParallaxOS's future co-work model (Right Hero: Parallel Human+Codex/CC Space &
Autonomous Skydive Agent Space over one live local workspace & intranet context).
"""
from __future__ import annotations

from html import escape
from pathlib import Path


def build_vision_svg(lang: str) -> str:
    zh = lang == "zh"
    font_stack = (
        '-apple-system, BlinkMacSystemFont, "PingFang SC", "Noto Sans CJK SC", "Segoe UI", Inter, Roboto, sans-serif'
    )

    t = {
        "hdr": (
            "后 AGI 时代的人机协作新范式：为什么既不能挤在同一桌面，也不能割裂在远端云沙盒？"
            if zh
            else "The Post-AGI Co-Work Paradigm: Beyond Shared-Screen Chaos & Disconnected Cloud VMs"
        ),
        # Left column: Today's Dilemma
        "old_hdr": "传统方案的两难困境" if zh else "TODAY'S BROKEN DICHOTOMY",
        "old1_tag": "方案 A · 传统单桌面直跑 Agent" if zh else "Option A · Local Shared Desktop",
        "old1_b1": "✕ 抢夺鼠标光标与正在打字的键盘焦点" if zh else "✕ Hijacks cursor & active keyboard focus",
        "old1_b2": "✕ 截屏暴露私人消息，注入可读 ~/.ssh" if zh else "✕ Exposes private screen, ~/.ssh & API keys",
        "old1_b3": "✕ 与本地 Codex / CC 撞 git 锁与写覆盖" if zh else "✕ Collides with Codex/CC & git index.lock",
        "old2_tag": "方案 B · 远端独立云沙盒 / 云浏览器" if zh else "Option B · Remote Cloud Sandbox VM",
        "old2_b1": "✕ 无本地文件 Context，反复打包上传下载" if zh else "✕ No local files; manual upload/download",
        "old2_b2": "✕ 不通 localhost 与公司内网 / VPN 环境" if zh else "✕ Cut off from localhost & intranet/VPN",
        "old2_b3": "✕ 登录态割裂，频繁重登 / 2FA 或导 Cookie" if zh else "✕ Cold sessions; repeated login/2FA pain",
        # Center paradigm arrow
        "shift": "范式跃迁" if zh else "PARADIGM",
        "shift2": "ParallaxOS" if zh else "SHIFT",
        # Right Hero Panel
        "new_hdr": (
            "ParallaxOS 未来人机并行协作模型（双独立视窗 · 共享本地 Context）"
            if zh
            else "PARALLAXOS CO-WORK MODEL — TWO PARALLEL SPACES, ONE LIVE LOCAL CONTEXT"
        ),
        # Top lane: Human + Foreground Harnesses
        "h_lane": (
            "我的桌面 (My Space · P_H) — 人类专注区 + 人类侧协同 AI Harness"
            if zh
            else "My Space (P_H) — Human Deep Work + Foreground AI Harnesses"
        ),
        "h_s1_t": "人类创作 + Codex / CC" if zh else "You + Codex / Claude Code",
        "h_s1_s": "写文档与配对编程 (读写 Δ_H)" if zh else "Docs & pair-coding on Δ_H",
        "h_s2_t": "持续心流 + 30fps 画中画" if zh else "Deep Flow + 30fps Corner PiP",
        "h_s2_s": "零焦点丢失 · 余光盯梢进度" if zh else "Zero focus theft · Live glance",
        "h_s3_t": "并排三方对比 · 一键合入" if zh else "3-Way Diff & 1-Click Merge",
        "h_s3_s": "无损汇合 (或 0.48ms 秒撤回)" if zh else "Converge or 0.48 ms rollback",
        # Middle 3 interaction touchpoints
        "b1": "① Spotlight 一句话交办" if zh else "① Spotlight Delegate",
        "b2": "② 0ms 横滑原位登录 / 输审批码" if zh else "② 0ms Swipe In-Place Auth",
        "b3": "③ MVCC 自动三方合并" if zh else "③ MVCC 3-Way Merge",
        # Bottom lane: Autonomous GUI Agent
        "a_lane": (
            "Agent 桌面 (Agent Space · P_A) — 后台自主 GUI + CLI 执行域 (bwrap 沙盒)"
            if zh
            else "Agent Space (P_A) — Autonomous GUI + CLI Computer-Use Agent (bwrap Sandbox)"
        ),
        "a_s1_t": "Skydive + M4 自主执行" if zh else "Skydive + MiniMax-M4 CUA",
        "a_s1_s": "独立网页点选与测试 (写 Δ_A)" if zh else "Clicks web apps & edits Δ_A",
        "a_s2_t": "遇登录 / 审批码请求接管" if zh else "Pauses at Login / PIN Gate",
        "a_s2_s": "同网原位授权 · 免导 Cookie" if zh else "In-place human auth · No leak",
        "a_s3_t": "结果交付至独立分支 Δ_A" if zh else "Verified Result in Branch Δ_A",
        "a_s3_s": "即便误删 rm -rf 也完全隔离" if zh else "Even rm -rf stays contained",
        # Shared Local Context Foundation (2 crisp lines)
        "found_1": (
            "同一宿主零割裂共享底座 — 免云端传文件 · 直通内网服务 · 免导密码与 Cookie"
            if zh
            else "Unified Local Host Foundation — No Cloud File Upload, No VPN Gap, No Cookie Export"
        ),
        "found_2": (
            "零拷贝共享 /workspace (Base Eₖ)   ·   直通 localhost 与企业内网   ·   内核级物理屏蔽 ~/.ssh 与明文 Key"
            if zh
            else "Zero-Copy /workspace (Base Eₖ)   ·   Direct Localhost & Intranet   ·   Kernel-Masked ~/.ssh & API Keys"
        ),
    }

    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 576" width="1200" height="576" role="img" aria-label="{escape(t['hdr'])}">
  <defs>
    <filter id="softShadow" x="-2%" y="-2%" width="104%" height="106%">
      <feDropShadow dx="0" dy="3" stdDeviation="5" flood-color="#0F172A" flood-opacity="0.06"/>
    </filter>
    <marker id="vBlue" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
      <path d="M 1 1.5 L 8.5 5 L 1 8.5 z" fill="#0284C7"/>
    </marker>
    <marker id="vAmber" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
      <path d="M 1 1.5 L 8.5 5 L 1 8.5 z" fill="#D97706"/>
    </marker>
    <marker id="vGreen" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
      <path d="M 1 1.5 L 8.5 5 L 1 8.5 z" fill="#059669"/>
    </marker>
    <marker id="vSlate" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
      <path d="M 1 1.5 L 8.5 5 L 1 8.5 z" fill="#334155"/>
    </marker>
  </defs>

  <!-- Studio Canvas Card -->
  <rect x="4" y="4" width="1192" height="568" rx="20" fill="#FFFFFF" stroke="#CBD5E1" stroke-width="1.5"/>

  <!-- Top Headline -->
  <text x="32" y="42" font-family='{font_stack}' font-size="18.5" font-weight="800" fill="#0F172A" letter-spacing="-0.2">{escape(t['hdr'])}</text>

  <!-- ===================================================================== -->
  <!-- LEFT PANEL (x=28..364, w=336): Today's Broken Dichotomy               -->
  <!-- ===================================================================== -->
  <g filter="url(#softShadow)">
    <rect x="28" y="64" width="336" height="484" rx="16" fill="#F8FAFC" stroke="#CBD5E1" stroke-width="1.6"/>
  </g>
  <rect x="29" y="65" width="334" height="36" rx="15" fill="#F1F5F9"/>
  <text x="196" y="88" text-anchor="middle" font-family='{font_stack}' font-size="12.8" font-weight="800" fill="#334155" letter-spacing="0.3">{escape(t['old_hdr'])}</text>

  <!-- Failure Card A: Shared Desktop -->
  <rect x="44" y="116" width="304" height="198" rx="12" fill="#FFFBFB" stroke="#FCA5A5" stroke-width="1.6"/>
  <rect x="56" y="128" width="280" height="28" rx="8" fill="#FEF2F2"/>
  <text x="196" y="147" text-anchor="middle" font-family='{font_stack}' font-size="13" font-weight="800" fill="#B91C1C">{escape(t['old1_tag'])}</text>

  <text x="58" y="184" font-family='{font_stack}' font-size="12.5" font-weight="700" fill="#0F172A">{escape(t['old1_b1'])}</text>
  <text x="58" y="228" font-family='{font_stack}' font-size="12.5" font-weight="700" fill="#0F172A">{escape(t['old1_b2'])}</text>
  <text x="58" y="272" font-family='{font_stack}' font-size="12.5" font-weight="700" fill="#0F172A">{escape(t['old1_b3'])}</text>

  <!-- Failure Card B: Remote Cloud VM -->
  <rect x="44" y="332" width="304" height="198" rx="12" fill="#FFFBFB" stroke="#FCA5A5" stroke-width="1.6"/>
  <rect x="56" y="344" width="280" height="28" rx="8" fill="#FEF2F2"/>
  <text x="196" y="363" text-anchor="middle" font-family='{font_stack}' font-size="13" font-weight="800" fill="#B91C1C">{escape(t['old2_tag'])}</text>

  <text x="58" y="400" font-family='{font_stack}' font-size="12.5" font-weight="700" fill="#0F172A">{escape(t['old2_b1'])}</text>
  <text x="58" y="444" font-family='{font_stack}' font-size="12.5" font-weight="700" fill="#0F172A">{escape(t['old2_b2'])}</text>
  <text x="58" y="488" font-family='{font_stack}' font-size="12.5" font-weight="700" fill="#0F172A">{escape(t['old2_b3'])}</text>

  <!-- Center Transition Badge (x=368..424) -->
  <line x1="368" y1="306" x2="418" y2="306" stroke="#0284C7" stroke-width="3" marker-end="url(#vBlue)"/>
  <text x="395" y="280" text-anchor="middle" font-family='{font_stack}' font-size="11" font-weight="800" fill="#0369A1">{escape(t['shift'])}</text>
  <text x="395" y="294" text-anchor="middle" font-family='{font_stack}' font-size="11" font-weight="800" fill="#0369A1">{escape(t['shift2'])}</text>

  <!-- ===================================================================== -->
  <!-- RIGHT HERO PANEL (x=426..1172, w=746): ParallaxOS Co-Work Model       -->
  <!-- ===================================================================== -->
  <g filter="url(#softShadow)">
    <rect x="426" y="64" width="746" height="484" rx="16" fill="#F8FAFC" stroke="#0284C7" stroke-width="2.2"/>
  </g>
  <rect x="427.5" y="65.5" width="743" height="36" rx="14.5" fill="#E0F2FE"/>
  <text x="799" y="88" text-anchor="middle" font-family='{font_stack}' font-size="13" font-weight="800" fill="#0369A1" letter-spacing="0.3">{escape(t['new_hdr'])}</text>

  <!-- TOP LANE (y=114..252, h=138): Human Space + Codex / Claude Code -->
  <rect x="444" y="114" width="710" height="138" rx="13" fill="#F0F9FF" stroke="#38BDF8" stroke-width="1.8"/>
  <text x="462" y="137" font-family='{font_stack}' font-size="13" font-weight="800" fill="#0369A1">{escape(t['h_lane'])}</text>

  <!-- 3 Timeline Nodes in Human Space (centers: x=556, x=799, x=1042) -->
  <rect x="456" y="149" width="208" height="88" rx="10" fill="#FFFFFF" stroke="#0284C7" stroke-width="1.6"/>
  <text x="560" y="181" text-anchor="middle" font-family='{font_stack}' font-size="13" font-weight="800" fill="#0F172A">{escape(t['h_s1_t'])}</text>
  <text x="560" y="208" text-anchor="middle" font-family='{font_stack}' font-size="11.8" font-weight="600" fill="#0369A1">{escape(t['h_s1_s'])}</text>

  <line x1="668" y1="193" x2="690" y2="193" stroke="#0284C7" stroke-width="2.2" marker-end="url(#vBlue)"/>

  <rect x="695" y="149" width="208" height="88" rx="10" fill="#FFFFFF" stroke="#0284C7" stroke-width="1.6"/>
  <text x="799" y="181" text-anchor="middle" font-family='{font_stack}' font-size="13" font-weight="800" fill="#0F172A">{escape(t['h_s2_t'])}</text>
  <text x="799" y="208" text-anchor="middle" font-family='{font_stack}' font-size="11.8" font-weight="600" fill="#0369A1">{escape(t['h_s2_s'])}</text>

  <line x1="907" y1="193" x2="929" y2="193" stroke="#0284C7" stroke-width="2.2" marker-end="url(#vBlue)"/>

  <rect x="934" y="149" width="208" height="88" rx="10" fill="#ECFDF5" stroke="#059669" stroke-width="1.8"/>
  <text x="1038" y="181" text-anchor="middle" font-family='{font_stack}' font-size="13" font-weight="800" fill="#065F46">{escape(t['h_s3_t'])}</text>
  <text x="1038" y="208" text-anchor="middle" font-family='{font_stack}' font-size="11.8" font-weight="600" fill="#047857">{escape(t['h_s3_s'])}</text>

  <!-- MIDDLE INTERACTION CORRIDOR (y=252..314, h=62): 3 Clean Vertical Touchpoints -->
  <!-- 1. Delegate (Down: Human -> Agent at x=560) -->
  <line x1="560" y1="241" x2="560" y2="322" stroke="#0284C7" stroke-width="2.3" marker-end="url(#vBlue)"/>
  <rect x="466" y="269" width="188" height="26" rx="13" fill="#FFFFFF" stroke="#0284C7" stroke-width="1.5"/>
  <text x="560" y="286" text-anchor="middle" font-family='{font_stack}' font-size="12" font-weight="800" fill="#0369A1">{escape(t['b1'])}</text>

  <!-- 2. 0ms Swipe In-Place Auth / Takeover (Bidirectional: Human <-> Agent at x=799) -->
  <line x1="799" y1="243" x2="799" y2="322" stroke="#D97706" stroke-width="2.3" marker-start="url(#vAmber)" marker-end="url(#vAmber)"/>
  <rect x="692" y="269" width="214" height="26" rx="13" fill="#FFFBEB" stroke="#D97706" stroke-width="1.6"/>
  <text x="799" y="286" text-anchor="middle" font-family='{font_stack}' font-size="12" font-weight="800" fill="#B45309">{escape(t['b2'])}</text>

  <!-- 3. MVCC 3-Way Merge (Up: Agent -> Merged Human View at x=1038) -->
  <line x1="1038" y1="324" x2="1038" y2="243" stroke="#059669" stroke-width="2.3" marker-end="url(#vGreen)"/>
  <rect x="944" y="269" width="188" height="26" rx="13" fill="#ECFDF5" stroke="#059669" stroke-width="1.6"/>
  <text x="1038" y="286" text-anchor="middle" font-family='{font_stack}' font-size="12" font-weight="800" fill="#047857">{escape(t['b3'])}</text>

  <!-- BOTTOM LANE (y=314..452, h=138): Agent Space (Autonomous Skydive CUA in bwrap) -->
  <rect x="444" y="314" width="710" height="138" rx="13" fill="#FFFBEB" stroke="#D97706" stroke-width="2" stroke-dasharray="6 3.5"/>
  <text x="462" y="337" font-family='{font_stack}' font-size="13" font-weight="800" fill="#B45309">{escape(t['a_lane'])}</text>

  <rect x="456" y="349" width="208" height="88" rx="10" fill="#FFFFFF" stroke="#F59E0B" stroke-width="1.6"/>
  <text x="560" y="381" text-anchor="middle" font-family='{font_stack}' font-size="13" font-weight="800" fill="#0F172A">{escape(t['a_s1_t'])}</text>
  <text x="560" y="408" text-anchor="middle" font-family='{font_stack}' font-size="11.8" font-weight="600" fill="#B45309">{escape(t['a_s1_s'])}</text>

  <line x1="668" y1="393" x2="690" y2="393" stroke="#D97706" stroke-width="2.2" marker-end="url(#vAmber)"/>

  <rect x="695" y="349" width="208" height="88" rx="10" fill="#FFFFFF" stroke="#D97706" stroke-width="1.6"/>
  <text x="799" y="381" text-anchor="middle" font-family='{font_stack}' font-size="13" font-weight="800" fill="#0F172A">{escape(t['a_s2_t'])}</text>
  <text x="799" y="408" text-anchor="middle" font-family='{font_stack}' font-size="11.8" font-weight="600" fill="#B45309">{escape(t['a_s2_s'])}</text>

  <line x1="907" y1="393" x2="929" y2="393" stroke="#D97706" stroke-width="2.2" marker-end="url(#vAmber)"/>

  <rect x="934" y="349" width="208" height="88" rx="10" fill="#FFFFFF" stroke="#059669" stroke-width="1.6"/>
  <text x="1038" y="381" text-anchor="middle" font-family='{font_stack}' font-size="13" font-weight="800" fill="#0F172A">{escape(t['a_s3_t'])}</text>
  <text x="1038" y="408" text-anchor="middle" font-family='{font_stack}' font-size="11.8" font-weight="600" fill="#047857">{escape(t['a_s3_s'])}</text>

  <!-- SHARED LOCAL CONTEXT FOUNDATION BAR (y=466..534, h=66) -->
  <rect x="444" y="466" width="710" height="66" rx="12" fill="#ECFDF5" stroke="#059669" stroke-width="1.8"/>
  <text x="799" y="493" text-anchor="middle" font-family='{font_stack}' font-size="12.8" font-weight="800" fill="#065F46">{escape(t['found_1'])}</text>
  <text x="799" y="516" text-anchor="middle" font-family='{font_stack}' font-size="11.6" font-weight="700" fill="#0F172A">{escape(t['found_2'])}</text>
</svg>
'''
    return svg


def main() -> None:
    repo = Path(__file__).resolve().parent.parent
    assets = repo / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    (assets / "collaboration_vision.svg").write_text(build_vision_svg("en"), encoding="utf-8")
    (assets / "collaboration_vision_cn.svg").write_text(build_vision_svg("zh"), encoding="utf-8")
    print("GENERATED_VISION_SVGS_OK")


if __name__ == "__main__":
    main()
