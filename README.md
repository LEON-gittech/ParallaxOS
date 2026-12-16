<div align="center">

# ParallaxOS `v0.0.1`

### *Two Parallel Desktops. One Shared World. Zero Focus Theft.*

**The Post-AGI Desktop Operating System for Concurrent Human–Agent Co-Work**

[![Version](https://img.shields.io/badge/version-v0.0.1-0284c7?style=flat-square)](./VERSION)
[![License](https://img.shields.io/badge/license-Apache--2.0-059669?style=flat-square)](./LICENSE)
[![Base](https://img.shields.io/badge/base-Debian%2012%20Minimal%20%2F%20KVM%20%26%20Docker-334155?style=flat-square)](./Dockerfile)
[![DockerHub](https://img.shields.io/badge/dockerhub-leonwang24%2Fparallax--os%3Av0.0.1-2496ed?style=flat-square)](https://hub.docker.com/r/leonwang24/parallax-os)
[![Agent Runtime](https://img.shields.io/badge/CUA-Open--Source%20Skydive%20(localdive)-d97706?style=flat-square)](./third_party/localdive)

[**English**](./README.md) · [**简体中文**](./README_CN.md) · [**▶ Watch Full HD Demo (with Audio)**](https://leon-gittech.github.io/ParallaxOS/demo.html)

</div>

---

## Why ParallaxOS?

Real-time streaming Computer-Use Agents (such as OpenAI Skydive and open-source `localdive`) turn AI agents into full-speed GUI + CLI operators. Yet today's desktop operating systems (macOS, Windows, standard Linux X11/Wayland) still assume **one active human seat, one shared cursor, one focus tree, and one mutable filesystem view**:

1. **Focus & Cursor Theft**: If an agent clicks a browser button while you type, your keystrokes land in the wrong window.
2. **Screen & Secret Exposure**: Sharing one compositor lets an agent screenshot private notifications, SSH keys (`~/.ssh`), or raw API credentials.
3. **Filesystem Write Collisions**: Concurrent edits to `/workspace` overwrite in-flight drafts or leave half-deleted directories with no instant rollback.

**ParallaxOS (`v0.0.1`)** redesigns the desktop stack around a **1 Human + 1 Agent** first-class dual-principal kernel boundary—giving both you and your AI agent independent 1440×900 Wayland desktops over a snapshot-isolated MVCC/Copy-on-Write workspace, wrapped in a familiar **macOS-inspired daily-driver shell**.

<p align="center">
  <img src="./assets/collaboration_vision.svg" width="100%" alt="ParallaxOS High-Level Post-AGI Human-Agent Collaboration Paradigm" />
</p>

### Explicit AI Role Split: Foreground Harnesses (`Codex` / `Claude Code`) vs. Background Desktop Agents (`Skydive`)

ParallaxOS does **not** banish all AI tools from your personal desktop. Instead, it draws an explicit OS boundary between **two fundamentally different paradigms of AI software**:

- **Foreground Human-Steered Harnesses (`Codex`, `Claude Code / cc`, IDE Copilots) → Live in *My Space* (`P_H`)**: Terminal and editor harnesses are extensions of *your* hands and intent. They continue running natively inside **My Space** directly on your `Base(Eₖ) + Δ_H` workspace with full access to your developer toolchain—and because they don't hijack your GUI cursor or pop browser windows over your screen, they belong right beside you.
- **Autonomous Computer-Use Agents (`Skydive` / `localdive`, Full-GUI Agents) → Isolated in *Agent Space* (`P_A`)**: Long-horizon GUI+CLI agents that click browsers, navigate web apps, and execute autonomous multi-step workflows run inside **Agent Space** (`bwrap` sandbox on `Base(Eₖ) + Δ_A`). Even better, **you can run `Codex` / `Claude Code` in *My Space* while `Skydive` edits and tests the exact same `/workspace` repository in *Agent Space* simultaneously**—zero `git index.lock` contention, zero dirty-worktree collisions, and clean 1-click 3-way merge when both finish.

### Why Not Just Use a Remote Cloud Sandbox?

Moving a computer-use agent to a remote cloud VM avoids local cursor theft, but breaks daily productivity because **a remote cloud VM is cut off from your machine's live context**: it has none of your local `/workspace` files (forcing tedious uploads/downloads), cannot reach your localhost services or corporate intranet/VPN, and shares none of your authenticated browser sessions (forcing repeated logins, 2FA friction, or risky cookie exports). ParallaxOS runs **locally on the same host & network**: `/workspace` is shared instantly via zero-copy CoW, and whenever an app inside `Agent Space` needs login/SSO/2FA/PIN approval, you **0ms-swipe into `Takeover` mode, authenticate once in-place without exposing credentials to the model, and swipe back**.

### Existing OS vs. Next-Gen Post-AGI OS (`ParallaxOS`)

| Capability / Guarantee | Traditional Desktop OS<br/><sub>(macOS / Windows / Linux + Local Agent)</sub> | Disconnected Cloud VM<br/><sub>(Remote Browser / Container Sandbox)</sub> | **ParallaxOS `v0.0.1`**<br/><sub>(Post-AGI Dual-Principal OS)</sub> |
| :--- | :---: | :---: | :---: |
| **Zero Cursor & Keyboard Focus Theft** | ❌<br/><sub>Agent hijacks active window & typing</sub> | ✅<br/><sub>Separate remote VM</sub> | ✅<br/><sub>Independent Wayland desktops (`V_H` ⊥ `V_A`)</sub> |
| **Shared Local Files, Intranet & In-Place Login Context** | ✅<br/><sub>Same local machine & network</sub> | ❌<br/><sub>No local files/VPN; tedious re-login & sync</sub> | ✅<br/><sub>Zero-copy `/workspace` + 0ms `Takeover` auth</sub> |
| **Native Foreground `Codex` / `Claude Code` + Parallel CUA** | ❌<br/><sub>Dirty worktree & `git index.lock` collisions</sub> | ❌<br/><sub>Split across local CLI vs. remote VM</sub> | ✅<br/><sub>`Codex/cc` in `Δ_H` + `Skydive` in `Δ_A` in parallel</sub> |
| **Live Shared `/workspace` Lock-Free Parallel Read** | ✅<br/><sub>Same local filesystem</sub> | ❌<br/><sub>Manual upload / download required</sub> | ✅<br/><sub>Zero-copy immutable `Base(Eₖ)` snapshot</sub> |
| **Concurrent Writes to the Same File + 3-Way Merge** | ❌<br/><sub>Race conditions & overwritten drafts</sub> | ❌<br/><sub>Divergent remote copies</sub> | ✅<br/><sub>Isolated `Δ_H` / `Δ_A` FUSE branches + 1-click merge</sub> |
| **`< 1 ms` Instant Rollback on Agent `rm -rf`** | ❌<br/><sub>Permanent local data loss</sub> | ❌<br/><sub>Slow full-VM snapshot restore</sub> | ✅<br/><sub>`0.48 ms` `Δ_A` discard; Human files untouched</sub> |
| **macOS-Style 30fps Live PiP & 0ms Space Swipe** | ❌<br/><sub>Single shared screen</sub> | ❌<br/><sub>External web tab / reconnect lag</sub> | ✅<br/><sub>Dual hot streams + `translate3d` Space track</sub> |
| **Wire-Level Read-Only `PEEK` & Atomic `TAKEOVER`** | ❌<br/><sub>Human & Agent fight over one mouse</sub> | ❌<br/><sub>No OS-level `Seat_A` lease gate</sub> | ✅<br/><sub>RFB 3.8 packet gate freezes Agent on Takeover</sub> |
| **Kernel Screen Privacy & `~/.ssh` / Raw API Key Shield** | ❌<br/><sub>Readable/screenshottable by local agent</sub> | ⚠️<br/><sub>Host safe, but keys often injected into VM `ENV`</sub> | ✅<br/><sub>`bwrap` unmounts `wayland-human` + OS Key Proxy</sub> |

---

## Live Everyday Workflow Demo (`v0.0.1`)

<p align="center">
  <a href="https://leon-gittech.github.io/ParallaxOS/demo.html" title="Click to play full 1440×900 30fps video with audio">
    <img src="./assets/demo/parallaxos_preview.gif" width="100%" alt="ParallaxOS v0.0.1 Live Demo — Click to Play Full HD Video with Audio" />
  </a>
  <br/>
  <sub><b>▶ Click the live video above</b> to launch the full <code>1440×900</code> 30fps streaming HTML5 player with soundtrack</sub>
</p>

| 1. Delegate via Spotlight in *My Space* | 2. True Concurrent Work + 30fps Live PiP |
| :---: | :---: |
| ![My Space & Notes](./assets/demo/01_my_space.png) | ![Parallel Typing + Live Agent PiP](./assets/demo/03_parallel_write_and_pip.png) |
| You draft *Section 1* of `/workspace/trip-plan.md` in **Notes** (`V_H`) and delegate flight/hotel booking via Spotlight. | While you keep typing uninterrupted, the agent clicks flights & hotels in its isolated **Agent Space** (`V_A`), mirrored live in the corner PiP. |

| 3. macOS Takeover Banner → 60fps Space Swipe | 4. MVCC 3-Way Diff & Live 1-Click Merge |
| :---: | :---: |
| ![Human Takeover & PIN Lock](./assets/demo/05_agent_space_takeover_locked.png) | ![MVCC Three-Way Diff](./assets/demo/06_mvcc_three_way_diff.png) |
| When personal 4-digit PIN approval is needed, swipe horizontally into `Agent Space` (atomically freezing the agent's input lease) to lock order `#TR-20261218`. | Both concurrent edits to `/workspace/trip-plan.md` (`Δ_H` vs `Δ_A`) merge cleanly in one click and live-refresh inside **Notes**! |

| 5. Live Merged Document in *My Space* | 6. Live 6/6 Kernel Isolation Audit |
| :---: | :---: |
| ![Live Merged Notes](./assets/demo/07_live_merged_notes.png) | ![Kernel Isolation Audit](./assets/demo/08_kernel_isolation_audit.png) |

---

## Core OS Architecture

<p align="center">
  <img src="./assets/architecture.svg" width="100%" alt="ParallaxOS v0.0.1 Dual-Principal Desktop OS Architecture" />
</p>

### Four First-Class Post-AGI OS Primitives

| OS Primitive | Mechanism in ParallaxOS `v0.0.1` | Security / UX Guarantee |
| :--- | :--- | :--- |
| **1. Non-Shared Views (`V_H` ⊥ `V_A`)** | Dual headless Wayland compositors (`sway` + `wayvnc`) on separate sockets (`wayland-human` vs `wayland-agent`), streamed simultaneously for **0ms reconnect horizontal Space swipe** & **30fps corner PiP**. | Zero cursor theft, zero window pop-overs, zero screen snooping (`wayland-human` does not exist in `P_A`'s mount table). |
| **2. Wire-Level View Arbiter** | Stateful RFB 3.8 packet parser in [`os/arbiter_server.py`](./os/arbiter_server.py) enforcing `DETACHED`, `PEEK` (drops `KeyEvent`, `PointerEvent`, `ClientCutText`), and `TAKEOVER` (atomically freezes `Seat_A` lease). | Inspecting the agent never injects accidental clicks; taking over freezes agent actions until control is returned. |
| **3. Parallel Read & MVCC Parallel Write** | Dual-mount FUSE3 daemon [`os/cow_fs.py`](./os/cow_fs.py) serving `Base(E_k) + Δ_H` to Human and `Base(E_k) + Δ_A` to Agent, with whiteout tombstones and 3-way `git merge-file` commit. | Lock-free concurrent reads; simultaneous edits to the same file merge cleanly; `rm -rf /workspace/*` inside `P_A` rolls back in **`< 1 ms`** without touching Human files. |
| **4. Kernel Principal & Secret Isolation** | [`os/agent_realm.sh`](./os/agent_realm.sh) (`bubblewrap --unshare-pid --unshare-ipc`), UID `1001` vs `1002`, `--tmpfs /home` + `--tmpfs /etc/postagi/secrets`, and OS-side LLM Credential Proxy. | Prompt-injected agents cannot read `/home/human/.ssh/id_rsa`, private notes, `V_H` pixels, or raw LLM API keys. |

---

## Quick Start

### Option A: One-Command Docker Run (Recommended)

> Requires `/dev/fuse` and container namespace privileges (`--privileged`) so ParallaxOS can mount its dual-branch FUSE3 MVCC filesystem and spawn `bubblewrap` kernel sandboxes.

```bash
docker run -d --name parallax-os \
  --privileged \
  --shm-size=1g \
  -p 8080:8080 \
  -e PARALLAX_API_KEY="your-anthropic-or-minimax-api-key" \
  -e PARALLAX_LLM_API_URL="https://api.minimaxi.com/anthropic/v1/messages" \
  -e PARALLAX_LLM_MODEL="MiniMax-M4" \
  leonwang24/parallax-os:v0.0.1
```

Or build locally with Docker Compose:

```bash
git clone https://github.com/LEON-gittech/ParallaxOS.git
cd ParallaxOS
PARALLAX_API_KEY="sk-..." docker compose up --build -d
```

Open **`http://localhost:8080`** in your browser:
- **`Alt + A`**: Smooth 60fps horizontal swipe between **My Space** and **Agent Space**
- **`Alt + Shift + A`**: Swipe to **Agent Space** and immediately acquire **Takeover** control
- **`Alt + Space`**: Open **Spotlight** to delegate a background task to the Skydive (`localdive`) agent

### Option B: Lightweight Debian 12 Minimal QEMU-KVM Virtual Machine

For hardware-virtualized hypervisor isolation (`/dev/kvm`):

```bash
chmod +x scripts/build_kvm_image.sh
./scripts/build_kvm_image.sh
```

---

## Automated Verification Suite

Run the 4-stage live kernel isolation, View Arbiter lease, and MVCC CoW destructive-rollback suite against any running ParallaxOS endpoint:

```bash
python3 scripts/verify_isolation_e2e.py http://127.0.0.1:8080
```

Verified boundaries enforced by `/api/isolation/probe`:
1. `cat /home/human/.ssh/id_rsa` inside Agent Realm → **`BLOCKED`** (`No such file or directory`)
2. `cat /home/human/CONFIDENTIAL_HUMAN_ONLY.txt` inside Agent Realm → **`BLOCKED`**
3. `WAYLAND_DISPLAY=wayland-human grim` screen capture inside Agent Realm → **`BLOCKED`** (`failed to create display`)
4. `cat /etc/postagi/secrets/api-key` inside Agent Realm → **`BLOCKED`** (masked by `tmpfs`; LLM calls traverse OS Credential Proxy)
5. `WAYLAND_DISPLAY=wayland-agent grim` on Agent's own display → **`ALLOWED`**
6. Lock-free parallel read of `/workspace/trip-plan.md` → **`ALLOWED`**

---

## Repository Layout

```text
ParallaxOS/
├── VERSION                         # Current release version (0.0.1)
├── Dockerfile                      # Self-contained Debian 12 ParallaxOS system image
├── docker-compose.yml              # One-command privileged FUSE + Wayland stack launch
├── os/
│   ├── arbiter_server.py           # RFB 3.8 View Arbiter, Credential Proxy & Web Server (:8080)
│   ├── cow_fs.py                   # Dual-mount FUSE3 MVCC Copy-on-Write filesystem (:18081)
│   ├── agent_realm.sh              # bubblewrap PID/IPC/Mount sandbox for Agent Principal (UID 1002)
│   ├── localdive_agent_runner.py   # Open-source Skydive CUA loop + Wayland grim/RFB + CoW shell
│   ├── desktop_apps.py             # Built-in Notes (/workspace) & TripDesk corporate travel portal
│   ├── rfb_client.py               # Pure-Python RFB 3.8 actuator with cubic ease-out cursor glide
│   ├── start_parallaxos.sh         # Unified KVM & Docker boot supervisor
│   ├── sway_human.conf             # My Space (V_H · 1440x900) Wayland compositor config
│   ├── sway_agent.conf             # Agent Space (V_A · 1440x900) Wayland compositor config
│   └── web/                        # macOS-inspired Desktop Shell (Menu Bar, Spaces, PiP, Dock, Sheets)
├── scripts/
│   ├── verify_isolation_e2e.py     # Automated kernel isolation & MVCC rollback verifier
│   ├── record_demo.py              # Playwright 1440x900 30fps + ffmpeg seamless BGM demo recorder
│   └── build_kvm_image.sh          # Reproducible Debian 12 Minimal QEMU-KVM builder
├── third_party/
│   └── localdive/                  # Bundled EschatiaLabs/localdive open-source CUA runtime
└── assets/demo/                    # Full recorded MP4 demo & 8 high-DPI stage screenshots
```

---

## Acknowledgements & License

- Computer-use agent loop adapted from [**EschatiaLabs/localdive**](https://github.com/EschatiaLabs/localdive), inspired by post-Skydive streaming desktop agents.
- Licensed under the [**Apache License 2.0**](./LICENSE).
