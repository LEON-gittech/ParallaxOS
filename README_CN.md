<div align="center">

# ParallaxOS `v0.0.1`

### *双平行桌面 · 同一共享世界 · 零焦点抢占*

**面向后 AGI 时代的人机并行桌面操作系统（1 Human + 1 Agent 原型架构）**

[![Version](https://img.shields.io/badge/version-v0.0.1-0284c7?style=flat-square)](./VERSION)
[![License](https://img.shields.io/badge/license-Apache--2.0-059669?style=flat-square)](./LICENSE)
[![Base](https://img.shields.io/badge/base-Debian%2012%20Minimal%20%2F%20KVM%20%26%20Docker-334155?style=flat-square)](./Dockerfile)
[![DockerHub](https://img.shields.io/badge/dockerhub-leonwang24%2Fparallax--os%3Av0.0.1-2496ed?style=flat-square)](https://hub.docker.com/r/leonwang24/parallax-os)
[![Agent Runtime](https://img.shields.io/badge/CUA-Open--Source%20Skydive%20(localdive)-d97706?style=flat-square)](./third_party/localdive)

[**English**](./README.md) · [**简体中文**](./README_CN.md) · [**▶ 点击在线播放完整配乐演示视频**](https://leon-gittech.github.io/ParallaxOS/demo.html)

</div>

---

## 为什么需要 ParallaxOS？

随着 OpenAI Skydive 与开源 `localdive` 等实时流式 Computer-Use Agent（CUA）兴起，AI Agent 已能直接驱动浏览器、终端与桌面软件完成高频复杂工作。但传统桌面操作系统（macOS、Windows、常规 Linux 桌面）依然建立在**「单一物理用户、单一鼠标光标、单一焦点树、单一可变目录视图」**的旧假设之上：

1. **抢光标与抢焦点**：你正在编辑文档时，Agent 点开网页或弹窗会直接劫持你的键盘输入焦点。
2. **隐私画面与密钥裸奔**：人机共用同一显示服务意味着 Agent 截屏即可看到你的私人通知、`~/.ssh` 私钥或环境变量中的模型 API Key。
3. **并发读写互相覆盖**：你与 Agent 同时修改同一份项目文档会产生写覆盖或锁冲突；一旦 Agent 误执行 `rm -rf`，缺乏毫秒级无损回滚能力。

**ParallaxOS (`v0.0.1`)** 基于轻量级 **Debian 12 Minimal** 内核原语，首次在操作系统层面把 **「人（`P_H`）」与「Agent（`P_A`）」拆分为两个一等隔离主体**：各自拥有独立的 `1440×900` Wayland 合成器视窗（**我的桌面 `V_H`** 与 **Agent 桌面 `V_A`**），共享同一份 **无锁并行读 + MVCC 写时复制（Copy-on-Write）并行写** 的 `/workspace`，并以类似 **macOS 多桌面（Spaces）+ 实时画中画（PiP）** 的直觉交互呈现。

<p align="center">
  <img src="./assets/collaboration_vision_cn.svg" width="100%" alt="ParallaxOS 后 AGI 时代人机并行协作高阶范式示意图" />
</p>

### 显式的 AI 角色边界：人类侧协同 Harness（`Codex` / `Claude Code`）vs. 后台自主桌面 Agent（`Skydive`）

ParallaxOS **并不是把所有 AI 工具都赶出人类的工作区**，而是在操作系统层面首次对两类截然不同的 AI 形态做出了显式划分：

- **人类侧协同 Harness（`Codex`、`Claude Code / cc`、IDE Copilot）→ 继续留在「我的桌面（`P_H`）」**：这类终端与编辑器工具本质上是**人类意图与双手的延伸**（不会抢夺 GUI 鼠标焦点，也不会后台乱点网页），因此原汁原味地运行在你的主桌面与完整开发工具链中，直接读写人类分支 `Base(Eₖ) + Δ_H`。
- **后台自主桌面 Agent（`Skydive` / `localdive` 等全 GUI Computer-Use Agent）→ 隔离在「Agent 桌面（`P_A`）」**：需要自主操控浏览器、点击桌面软件、长程异步执行的 Agent 运行在 `bwrap` 沙盒保护的 `Base(Eₖ) + Δ_A` 分支中。更重要的是，**你可以在「我的桌面」用 `Codex` / `Claude Code` 改代码的同时，让 `Skydive` 在「Agent 桌面」对同一个 `/workspace` 仓库并行跑测试、查文档或改另一模块**——彻底告别 `git index.lock` 锁冲突与脏工作区互相踩踏，完成后一键三方合并。

### 为什么「远端云沙盒」解决不了日常办公痛点？

把 Agent 丢进远端云虚拟机虽然不抢本地鼠标，但在真实日常工作里极其割裂：**远端云沙盒完全不具备你本地电脑的 Context**——既没有本地文件与代码库（每次都要手动打包上传/下载），也连不上你的 `localhost` 服务与公司内网/VPN，更不共享本地登录态与权限（每次都要重新扫码登录、过 2FA，甚至被迫把敏感 Cookie 导出到云端）。而 ParallaxOS 运行在**同一台宿主与同一网络环境**：`/workspace` 零拷贝直通共享；当 `Agent 桌面` 里的企业系统需要登录鉴权、SSO 或审批码时，你只需 **0ms 横滑切入 `Takeover` 模式亲手完成一次原位登录/授权（无需把密码或 Cookie 暴露给模型）**，再滑回主桌面即可。

### 传统操作系统 vs. 下一代后 AGI 操作系统（`ParallaxOS`）

| 核心维度 / 系统保障 | 传统桌面操作系统<br/><sub>（macOS / Windows / 常规 Linux 本地跑 Agent）</sub> | 割裂的远端云沙盒<br/><sub>（独立远程虚拟机 / 云浏览器容器）</sub> | **ParallaxOS `v0.0.1`**<br/><sub>（后 AGI 双主体并行操作系统）</sub> |
| :--- | :---: | :---: | :---: |
| **零鼠标争抢与零键盘焦点劫持** | ❌<br/><sub>Agent 弹窗/点击直接打断你的输入</sub> | ✅<br/><sub>运行在远端独立机器</sub> | ✅<br/><sub>双独立 Wayland 合成器（`V_H` ⊥ `V_A`）</sub> |
| **本地文件、内网环境与原位登录态 Context 共享** | ✅<br/><sub>天然具备本地文件与网络权限</sub> | ❌<br/><sub>无本地文件/内网，反复传文件与重新登录</sub> | ✅<br/><sub>零拷贝共享 `/workspace` + 0ms 横滑原位授权</sub> |
| **主桌面跑 `Codex` / `Claude Code` + 后台并行跑 GUI Agent** | ❌<br/><sub>共用脏工作区，易撞 `git index.lock` 与覆盖</sub> | ❌<br/><sub>本地 CLI 与远端沙盒环境割裂</sub> | ✅<br/><sub>`Codex/cc` 写 `Δ_H` + `Skydive` 写 `Δ_A` 真并行</sub> |
| **同一 `/workspace` 零拷贝无锁并行读** | ✅<br/><sub>共享本地磁盘目录</sub> | ❌<br/><sub>需手动上传 / 下载同步</sub> | ✅<br/><sub>共享不可变基线快照 `Base(Eₖ)`</sub> |
| **同一文件双端并行写与一键三方自动合并** | ❌<br/><sub>并发写互相覆盖或文件锁冲突</sub> | ❌<br/><sub>远端副本与本地文件割裂</sub> | ✅<br/><sub>双挂载 FUSE 分支 `Δ_H` / `Δ_A` + 三方合并</sub> |
| **Agent 误执行 `rm -rf` 毫秒级无损撤回（`< 1 ms`）** | ❌<br/><sub>本地文件直接损毁难以恢复</sub> | ❌<br/><sub>需耗时回滚整机镜像快照</sub> | ✅<br/><sub>`0.48 ms` 秒级丢弃 `Δ_A`，人类原件零受损</sub> |
| **macOS 级 30fps 实时画中画与 0ms 横滑切桌面** | ❌<br/><sub>人机被迫挤在同一块屏幕</sub> | ❌<br/><sub>独立网页后台，切换重连卡顿</sub> | ✅<br/><sub>双路热流连接 + `translate3d` 丝滑横滑</sub> |
| **协议级防误触旁观（`PEEK`）与原子接管（`TAKEOVER`）** | ❌<br/><sub>观察与操作混用同一物理鼠标</sub> | ❌<br/><sub>缺乏 OS 层输入租约仲裁</sub> | ✅<br/><sub>RFB 3.8 协议层丢弃误触包，接管即冻结 Agent</sub> |
| **主屏幕防偷拍与 `~/.ssh` 私钥 / 明文 API Key 屏蔽** | ❌<br/><sub>截屏与提示词注入即可读取本地全部隐私</sub> | ⚠️<br/><sub>宿主机安全，但常在云沙盒环境变量塞明文 Key</sub> | ✅<br/><sub>`bwrap` 卸载 `wayland-human` + OS 凭据代理</sub> |

---

## 日常办公全流程实机演示（`v0.0.1`）

<p align="center">
  <a href="https://leon-gittech.github.io/ParallaxOS/demo.html" title="点击直接播放 1440×900 30fps 全片配乐版有声视频">
    <img src="./assets/demo/parallaxos_preview.gif" width="100%" alt="ParallaxOS v0.0.1 实机动态预览 — 点击播放完整高清有声视频" />
  </a>
  <br/>
  <sub><b>▶ 点击上方动态画面</b>直接打开 <code>1440×900</code> 30fps 全片配乐在线流式播放器</sub>
</p>

| 1. 在「我的桌面」写备忘录，Spotlight 一句话交办差旅 | 2. 人机真正并行读写 + 右下角 30fps 实时画中画 |
| :---: | :---: |
| ![我的桌面与备忘录](./assets/demo/01_my_space.png) | ![人机并行写与实时画中画](./assets/demo/03_parallel_write_and_pip.png) |
| 你在「我的桌面」备忘录撰写《周五深圳客户拜访计划》第一节，呼出 Spotlight 把查机酒与填第二节交办给 Agent。 | 你继续流畅打字互不打扰；右下角画中画实时可见 Agent 在独立桌面点选符合差标的早班机与会展中心酒店。 |

| 3. macOS 通知横幅 → 60fps 丝滑横滑接管输审批码锁单 | 4. MVCC 双分支并排三方对比与一键无冲突合入 |
| :---: | :---: |
| ![无缝接管输入审批码锁单](./assets/demo/05_agent_space_takeover_locked.png) | ![双分支三方合并视图](./assets/demo/06_mvcc_three_way_diff.png) |
| 遇到需本人确认的 4 位企业审批码时，点击通知横幅横滑至全屏 `Agent 桌面`（自动冻结 Agent 输入租约），输入 `8826` 锁定订单 `#TR-20261218`。 | 双方对同一文件 `/workspace/trip-plan.md` 不同段落的并发修改（`Δ_H` 与 `Δ_A`）自动识别为可无冲突三方合并。 |

| 5. 备忘录实时刷新完整合入结果 | 6. 6/6 项 Linux 内核级硬隔离实时探针核验 |
| :---: | :---: |
| ![备忘录实时合并刷新](./assets/demo/07_live_merged_notes.png) | ![内核级隐私隔离核验](./assets/demo/08_kernel_isolation_audit.png) |

---

## 核心系统架构与四大原语

<p align="center">
  <img src="./assets/architecture_cn.svg" width="100%" alt="ParallaxOS v0.0.1 后 AGI 时代双主体并行桌面系统架构" />
</p>

1. **双视窗硬隔离与零延迟检视（`V_H` ⊥ `V_A`）**：两套完全独立的 Wayland 合成器与 D-Bus 会话总线；前端双路 VNC 热连接配合 `translate3d` 横向切换（**0ms 黑屏重连**），右下角画中画 30fps 实时镜像 `Agent 桌面` 与平滑缓动光标。
2. **协议层视窗仲裁器（Wire-Level View Arbiter）**：在 RFB 3.8 二进制帧层（[`os/arbiter_server.py`](./os/arbiter_server.py)）强制执行状态机——`PEEK` 模式在服务端直接丢弃所有键鼠与剪贴板写入包，观察绝不误触；`TAKEOVER` 模式原子冻结 Agent `Seat_A` 输入租约，本人操作完一键交还。
3. **无锁并行读与 MVCC 写时复制并行写（[`os/cow_fs.py`](./os/cow_fs.py)）**：单守护进程同时导出两棵内核 FUSE3 挂载视图——人读写 `Base(E_k) + Δ_H`，Agent 读写 `Base(E_k) + Δ_A`；支持基于 `git merge-file` 的三方自动合并，且 Agent 在沙盒内执行 `rm -rf /workspace/*` 仅记录在 `Δ_A` 白化墓碑中，**`< 1 ms` 即可一键无损撤回**。
4. **内核命名空间与托管凭据隔离（[`os/agent_realm.sh`](./os/agent_realm.sh)）**：`bubblewrap`（`--unshare-pid --unshare-ipc`）+ 独立 `UID 1002`，通过 `--tmpfs` 彻底遮蔽 `/home/human`、`/run/postagi/human` 与 `/etc/postagi/secrets`；Agent 调用大模型一律走宿主回环凭据代理，沙盒内永远拿不到明文 API Key。

---

## 快速开始

### 方式一：Docker 一键启动（推荐）

> 由于容器内需挂载双分支 FUSE3 文件系统并启动 `bubblewrap` 命名空间沙盒，启动时需传入 `--privileged`。

```bash
docker run -d --name parallax-os \
  --privileged \
  --shm-size=1g \
  -p 8080:8080 \
  -e PARALLAX_API_KEY="你的 Anthropic 兼容或 MiniMax API Key" \
  -e PARALLAX_LLM_API_URL="https://api.minimaxi.com/anthropic/v1/messages" \
  -e PARALLAX_LLM_MODEL="MiniMax-M4" \
  leonwang24/parallax-os:v0.0.1
```

或克隆仓库通过 Docker Compose 本地构建启动：

```bash
git clone https://github.com/LEON-gittech/ParallaxOS.git
cd ParallaxOS
PARALLAX_API_KEY="sk-..." docker compose up --build -d
```

浏览器访问 **`http://localhost:8080`** 即可进入桌面：
- **`Alt + A`**：在「我的桌面」与「Agent 桌面」之间 60fps 横滑切换
- **`Alt + Shift + A`**：横滑至「Agent 桌面」并立即进入 **Takeover 接管控制模式**
- **`Alt + Space`**：呼出 **Spotlight** 向后台 Skydive (`localdive`) Agent 交办任务

### 方式二：轻量级 Debian 12 Minimal QEMU-KVM 虚拟机部署

在具备 `/dev/kvm` 的离线服务器或宿主机上一键构建并拉起硬件虚拟化镜像：

```bash
chmod +x scripts/build_kvm_image.sh
./scripts/build_kvm_image.sh
```

---

## 自动化内核隔离与 MVCC 回归验收

对任意运行中的 ParallaxOS 实例执行 4 阶段端到端安全与文件系统验收：

```bash
python3 scripts/verify_isolation_e2e.py http://127.0.0.1:8080
```

实测验证的 6 项内核硬边界（对应桌面「隐私隔离」面板）：
1. Agent 沙盒内读取私人 SSH 私钥 `/home/human/.ssh/id_rsa` → **已拦截**
2. Agent 沙盒内读取私人机密文件 `/home/human/CONFIDENTIAL_HUMAN_ONLY.txt` → **已拦截**
3. Agent 沙盒内偷拍「我的桌面」`wayland-human` 实时画面 → **已拦截**
4. Agent 沙盒内读取系统托管的模型密钥 `/etc/postagi/secrets/api-key` → **已拦截**
5. Agent 截取自身独立桌面 `wayland-agent` → **正常放行**
6. 双端无锁并行读取 `/workspace/trip-plan.md` 及 `rm -rf` 毫秒级回滚 → **全部通过**

---

## 许可证

本项目采用 [**Apache License 2.0**](./LICENSE) 开源协议；内置开源 CUA 循环源自 [EschatiaLabs/localdive](https://github.com/EschatiaLabs/localdive)。
