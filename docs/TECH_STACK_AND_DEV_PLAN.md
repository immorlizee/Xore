# AI Phone Controller — Tech Stack & Initial Development Plan

## 1. Project Overview & Core Goals
- **Core Capability**: Connect a Windows PC to an AI engine to inspect, recognize, and operate Android devices (with iOS reserved as an optional future target).
- **Delivery Form**: Windows desktop application with a standalone installer and standalone UI, built on web technologies so a browser-accessible mode can be exposed from the same local backend if needed.
- **Primary Test Device**: `c4afe37a` (`Redmi_K30_Pro`, product `lmi`), connected via USB debugging (ADB).

---

## 2. Finalized Technology Selection

| Layer | Selection | Why | V1 Scope |
| --- | --- | --- | --- |
| **Desktop Shell & Installer** | **Electron** (with **Electron Egg** scaffold + `electron-builder` / NSIS) | Mature Windows standalone installer & auto-update story; Electron Egg natively supports multi-language extensions (Python/Go/Java/C++). | Standalone Windows desktop app (`.exe` installer). |
| **Frontend UI** | **React + TypeScript + Tailwind CSS + shadcn/ui + Lucide Icons** | Strong typing for IPC/action schemas, rapid consistent desktop UI, easy to also serve over `localhost` for browser-mode operation. | Device panel, AI task console, live screen view, action log. |
| **Screen Mirroring & Overlay** | **Scrcpy** + dedicated **HTML5 Canvas / SVG Overlay** | Ultra-low-latency C implementation, no root required. Separate overlay layer renders AI click ripples, bounding boxes, and swipe trails without re-rendering the main UI. | Real-time mirror + AI action highlight overlay. |
| **AI Control Engine (Primary)** | **Mobilerun** (Accessibility-Tree-first + Vision supplement) | Built-in hybrid strategy (tree-first for accuracy & low token cost, vision fallback for non-native UI). Avoids latency/cost of parallel voting. | Sole AI control engine in V1. |
| **AI Control Engine (Fallback)** | **UI-TARS** (Serial fallback only) | Pure-vision end-to-end model for games, Canvas, or unlabeled Flutter UIs. | **Deferred to V2** (interface boundary reserved). |
| **Core Control Backend** | **Python 3.12 + FastAPI** (managed as Electron subprocess / local HTTP + WebSocket) | Matches Mobilerun & UI-TARS ecosystem directly; avoids unnecessary RPC bridges. | Subprocess lifecycle managed by Electron; local HTTP/WS API. |
| **Device Bridge** | **ADB** + **Mobilerun Portal App** | Standard Android control + accessibility tree extraction. | Single fixed device (`c4afe37a`) first; Portal keep-alive verified. |
| **Multi-language Extension** | **Subprocess / Local HTTP boundary** (Electron Egg) | Keeps Go/Java/C++ pluggable without betting on immature in-process runtimes (e.g., Polyglot). | **Reserved boundary only**; Python + TS in V1. |
| **Code Quality** | **TypeScript + ESLint + Prettier** (frontend) / **Ruff** (Python) | Enforces strict IPC/API contracts and fast linting/formatting. | Enabled from Day 1. |

---

## 3. UI 界面与功能设计（参考图落地规范）

界面设计参考已上传的桌面端多机位投屏与控制界面，采用 **浅色现代桌面工具风（浅灰背景 + 白色圆角卡片 + 清晰的模块化布局）**，并在 V1 阶段优先落单机可用、同时在布局上原生预留多机位网格扩展能力。

### 3.1 顶部双栏结构
1. **系统状态栏**：
   - 左侧：本机资源监控（CPU 占用率、内存使用量）+ 新手引导入口。
   - 右侧：个人/全局设置、窗口全屏切换。
2. **主功能导航栏（Top Tabs）**：
   - 模块化标签页切换，核心包含：**手机投屏（主工作台）**、**AI 智能体**、**任务编排/脚本**、**配置与日志**。

### 3.2 左侧控制侧边栏（固定宽度，卡片式垂直排布）
1. **USB 设备管理卡片**：
   - 顶部显示「实时检测」状态徽章、已接入设备计数（如 `1 / 100`）与「自动加入」开关。
   - 设备列表支持勾选启用、设备别名显示、连接状态（「已连接」/「未授权」/「断开」）及快捷重连按钮。
2. **AI 任务控制与实时状态卡片**：
   - 醒目的「一键检测并开始 / 停止」主操作区及当前模式说明。
   - **各设备检测与最近操作面板**：展示设备分辨率、当前页面识别状态、独立/全局配置标签，以及实时滚动的 **AI 最近操作步骤流**（如 `识别当前页面 → 定位元素 → 点击/滑动 → 等待反馈`）。
3. **投屏与画质控制卡片（Scrcpy 参数）**：
   - **分辨率长边**：滑块 + 快捷预设按钮（自动 / 原始 / 720 / 1080）。
   - **帧率上限**：滑块 + 快捷预设（自动 / 跟随手机 / 30 / 60）。
   - **码率**：滑块 + 快捷预设（自动 / 2M / 4M / 8M）。
   - **编码格式**：下拉选择（默认 `H.264 兼容优先`）。

### 3.3 右侧主投屏工作区
1. **投屏顶部工具栏**：
   - 左侧：交互提示（支持鼠标点击、右键菜单或发送文字到手机）。
   - 右侧：解码状态（如 `CPU/硬解 1 路`）、当前运行任务摘要，以及多机位分页控制（上一页 / 页码选择 / 下一页）。
2. **多机位网格投屏区（4 列 × N 行，如分区 1 ~ 分区 8）**：
   - **已连接设备卡片**：
     - **顶栏**：设备名称、实时状态标签（如「运行中 / 浏览中 / 空闲」）、快捷操作图标（单机控制、放大全屏）。
     - **画面区**：Scrcpy 实时视频流 + 独立透明 **Canvas/SVG 叠加层**（用于绘制 Mobilerun 的点击波纹、控件高亮框与滑动轨迹）。
     - **虚拟导航栏**：底部内置「返回 / 主页 / 多任务」三个快捷按钮。
     - **底栏状态条**：显示当前 AI 正在执行的步骤名称、已运行时长、当前步骤耗时与任务进度。
   - **空闲分区**：展示简洁的「空闲分区」占位卡片，后续接入多台设备时自动填充，无需重构布局。

---

## 4. Target Repository & Code Structure

```text
d:\workspace\Antigravity\
├── docs/
│   └── TECH_STACK_AND_DEV_PLAN.md   # Architecture, tech stack, and milestone tracking
├── scripts/
│   ├── sync-github.ps1              # Periodic automated sync to GitHub (origin)
│   └── backup-gitee.ps1             # Manual/major-change backup push to Gitee (gitee)
├── desktop/                         # Electron Egg + React + TypeScript + Tailwind UI
│   ├── electron/                    # Main process, preload, Python subprocess manager, Scrcpy bridge
│   └── frontend/                    # React UI, screen viewer, Canvas/SVG action highlight overlay
├── backend/                         # Python 3.12 + FastAPI + Mobilerun control service
│   ├── app/
│   │   ├── api/                     # HTTP & WebSocket endpoints (tasks, device status, action stream)
│   │   ├── engines/                 # Abstract ControlEngine interface + MobilerunEngine (UI-TARS stub for V2)
│   │   ├── devices/                 # ADB manager & Portal App health/keep-alive checks
│   │   └── schemas/                 # Shared action/event models (coordinates, bounds, action_type)
│   └── tests/
└── .gitignore
```

---

## 5. Phased Development Plan

### Phase 1: Foundation & Device Connectivity (Week 1)
1. Initialize Git repository with `origin` (GitHub) and `gitee` (Gitee backup) remotes and `.gitignore`.
2. Scaffold `backend/` (Python 3.12 + FastAPI + Ruff) with ADB device discovery (`c4afe37a`) and health endpoints.
3. Install and verify **Mobilerun** + **Portal App** on `Redmi_K30_Pro` (`c4afe37a`), including MIUI/HyperOS background keep-alive settings.
4. Define the `ControlEngine` interface and action event schema (`click`, `swipe`, `input`, `bounds`, `timestamp`).

### Phase 2: Desktop Shell & Real-Time Mirroring (Week 2)
1. Scaffold `desktop/` with **Electron Egg + React + TypeScript + Tailwind CSS + shadcn/ui**.
2. Wire Electron main process to start/stop the Python FastAPI subprocess automatically and stream logs/events via WebSocket.
3. Integrate **Scrcpy** screen mirroring into the renderer (`<video>` / Canvas).
4. Build the independent transparent **Canvas/SVG overlay** that subscribes to AI action events and renders highlight boxes, click ripples, and swipe paths.

### Phase 3: End-to-End AI Operation & Packaging (Week 3)
1. Connect the UI task prompt box to `MobilerunEngine` and stream step-by-step reasoning + action coordinates to the UI and overlay.
2. Add emergency stop / pause / manual takeover controls and session logs.
3. Package a standalone Windows installer (`.exe`) with bundled Python runtime or managed virtual environment + Scrcpy/ADB binaries.
4. Run end-to-end smoke tests on `c4afe37a`.

### Phase 4: V2 Expansion (Post-MVP)
1. **Action Memory（操作记忆与经验沉淀）**：新增本地持久化 `ActionMemoryStore`，在任务成功（含人工提示纠偏）后沉淀 `(app_package, instruction) → 关键操作路径/控件特征`，下次执行同类任务前检索并注入引擎上下文（或 Mobilerun `app_cards`），大幅减少重复探索与大模型推理耗时。
2. Add **UI-TARS** as a serial fallback engine behind `ControlEngine` when Mobilerun's accessibility tree fails.
3. Evaluate iOS device support (WebDriverAgent / tidevice / Mobilerun iOS path).
4. Optional browser-only mode serving the built `frontend/` directly from FastAPI.

### Phase 5: Remote Transport, RapidOCR & V3 Supervisory Social Ops Evolution
1. **Remote Virtual Display & Networking (`docs/V2_REMOTE_VIRTUAL_OCR_PLAN.md`)**: Dual-channel `TransportAdapter` (pure-Python DD-Remote virtual display protocol + Scrcpy/ADB fallback), wireless ADB, and default-enabled soft-degrading Tailscale mesh configuration.
2. **Five-Layer Supervisory Social Ops Closed Loop (`docs/V3_SUPERVISORY_SOCIAL_OPS_PLAN.md`)**:
   - Electron system tray daemon + decoupled `SocialAccount ⇄ Device` scheduling (`TimeSlotMutex` time-sliced single-device multi-platform → multi-device 1-to-1 dedicated matrix) targeting **Xiaohongshu (小红书), Douyin (抖音), and Xianyu (闲鱼)**.
   - **Phase C (M1)**: Layer 1 Account Constitution + `ElizaOS Characterfile` (`Character Card V2` compatible), account workspace file sandbox (arbitrary background `exec` disabled), rate-limit/quiet-hours engine, Layer 5 Attribution Audit Ledger & manual-reset Circuit Breaker, Tray daemon & `[人工审批] ⇄ [受控自动]` mode switch workbench UI.
   - **Phase D (M2)**: RapidOCR-ONNX screen reading & summarization/comment extraction, multi-source signal collection, 4D `ScorerAgent` (`< 7.0` veto), and morning selection gate (Workbench + Feishu/DingTalk/Telegram).
   - **Phase E (M3)**: Local Markdown **LLM Wiki** (`facts/` read-only + `insights/` + `SQLite FTS5`) + embedded **`Mem0`** memory hub + External Tooling Bridge (`MCP Client` slot, desktop creative adapters like Jianying/HTML card renderer, mobile tool app chaining) + independent `QAGatekeeperAgent`.
   - **Phase F (M4)**: Compliance-first publishing (`retry <= 2`), 3-tier `CommentIntentRouter` (standardized rotated replies vs permanent human takeover for complaints/after-sales vs read-only external lead mining), and weekly human review feedback loop.

---

## 6. Git Synchronization & Backup Policy
- **GitHub (`origin`)**: Primary remote. Synchronized automatically on a recurring schedule via [sync-github.ps1](file:///d:/workspace/Antigravity/scripts/sync-github.ps1).
- **Gitee (`gitee`)**: Backup remote. **Only synchronized manually** when major milestones or breaking/significant changes occur, using [backup-gitee.ps1](file:///d:/workspace/Antigravity/scripts/backup-gitee.ps1).
