<div align="center">

# ParallaxOS `v0.0.1`

### *双平行桌面 · 同一共享世界 · 零焦点抢占*

**面向后 AGI 时代的人机并行桌面操作系统（1 Human + 1 Agent 原型架构）**

[![Version](https://img.shields.io/badge/version-v0.0.1-0284c7?style=flat-square)](./VERSION)
[![License](https://img.shields.io/badge/license-Apache--2.0-059669?style=flat-square)](./LICENSE)
[![Base](https://img.shields.io/badge/base-Debian%2012%20Minimal%20%2F%20KVM%20%26%20Docker-334155?style=flat-square)](./Dockerfile)
[![DockerHub](https://img.shields.io/badge/dockerhub-leonwang24%2Fparallax--os%3Av0.0.1-2496ed?style=flat-square)](https://hub.docker.com/r/leonwang24/parallax-os)
[![Agent Runtime](https://img.shields.io/badge/CUA-Open--Source%20Skydive%20(localdive)-d97706?style=flat-square)](./third_party/localdive)

[**English**](./README.md) · [**简体中文**](./README_CN.md) · [**完整实机演示视频（含全片配乐 MP4）**](./assets/demo/parallaxos_v0.0.1_demo.mp4)

</div>

---

## 为什么需要 ParallaxOS？

随着 OpenAI Skydive 与开源 `localdive` 等实时流式 Computer-Use Agent（CUA）兴起，AI Agent 已能直接驱动浏览器、终端与桌面软件完成高频复杂工作。但传统桌面操作系统（macOS、Windows、常规 Linux 桌面）依然建立在**「单一物理用户、单一鼠标光标、单一焦点树、单一可变目录视图」**的旧假设之上：

1. **抢光标与抢焦点**：你正在编辑文档时，Agent 点开网页或弹窗会直接劫持你的键盘输入焦点。
2. **隐私画面与密钥裸奔**：人机共用同一显示服务意味着 Agent 截屏即可看到你的私人通知、`~/.ssh` 私钥或环境变量中的模型 API Key。
3. **并发读写互相覆盖**：你与 Agent 同时修改同一份项目文档会产生写覆盖或锁冲突；一旦 Agent 误执行 `rm -rf`，缺乏毫秒级无损回滚能力。

**ParallaxOS (`v0.0.1`)** 基于轻量级 **Debian 12 Minimal** 内核原语，首次在操作系统层面把 **「人（`P_H`）」与「Agent（`P_A`）」拆分为两个一等隔离主体**：各自拥有独立的 `1440×900` Wayland 合成器视窗（**我的桌面 `V_H`** 与 **Agent 桌面 `V_A`**），共享同一份 **无锁并行读 + MVCC 写时复制（Copy-on-Write）并行写** 的 `/workspace`，并以类似 **macOS 多桌面（Spaces）+ 实时画中画（PiP）** 的直觉交互呈现。

---

## 日常办公全流程实机演示（`v0.0.1`）

> **58.6 秒 `1440×900` 30fps 完整实录视频（含全片无缝配乐）**：[`assets/demo/parallaxos_v0.0.1_demo.mp4`](./assets/demo/parallaxos_v0.0.1_demo.mp4)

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

```mermaid
flowchart TB
    subgraph Shell["macOS 风格 ParallaxOS 桌面外壳 (:8080)"]
        Menu["毛玻璃顶栏 · 分段空间切换器 [我的桌面 | Agent 桌面]"]
        Swipe["200vw 60fps 硬件加速横向滑屏 + 30fps 右下角实时画中画"]
        SyncUI["MVCC 三方差异对比 · 一键合入 / <1ms 秒级撤回面板"]
    end

    subgraph Arbiter["ParallaxOS 控制面与协议级视窗仲裁器"]
        RFBGate["RFB 3.8 协议层输入门禁 (DETACHED / PEEK / TAKEOVER)"]
        CredProxy["OS 托管凭据代理 (/internal/llm/v1/messages · 物理屏蔽原始密钥)"]
    end

    subgraph HumanRealm["人类主体域 (P_H · UID 1001)"]
        VH["独立 Headless Sway 合成器 V_H (wayland-human · 1440x900) + wayvnc :5901"]
        HSecrets["私人主目录 /home/human (.ssh 私钥与私人机密文档)"]
    end

    subgraph AgentRealm["Agent 主体域 (P_A · UID 1002 · bubblewrap PID/IPC/Mount 内核沙盒)"]
        VA["独立 Headless Sway 合成器 V_A (wayland-agent · 1440x900) + wayvnc :5902"]
        Skydive["开源 Skydive 运行时 (localdive 视觉 CUA + CoW 工作区终端)"]
    end

    subgraph CoW["PostAGI-CoWFS (双挂载点 FUSE3 MVCC 文件系统 :18081)"]
        Base["不可变基线快照 Base(E_k)"]
        DH["人类分支视图: Base(E_k) + Δ_H (P_H /workspace)"]
        DA["Agent 分支视图: Base(E_k) + Δ_A (P_A /workspace)"]
    end

    Swipe <-->|"全读写 WebSocket"| VH
    Swipe <-->|"受仲裁 WebSocket"| RFBGate
    RFBGate <-->|"PEEK 只读丢包 / TAKEOVER 原子接管"| VA
    Skydive -->|"grim 截屏 + RFB Seat_A 租约输入"| VA
    Skydive -->|"无密钥本地回环"| CredProxy
    VH --> DH
    Skydive --> DA
    Base --- DH
    Base --- DA
```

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
  -e PARALLAX_LLM_MODEL="MiniMax-M2.7" \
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
