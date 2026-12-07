# AGENTS.md — AI Phone Controller 项目总控与多窗口协作规范

> **强制规则**：任何新窗口/新会话在开始开发任务前，**必须先读取本文件**，并同步读取 `.agents/STATE.md`（当前进度与交接状态）以及 `docs/TECH_STACK_AND_DEV_PLAN.md`（技术选型与架构规划），确保跨窗口无缝续接。

---

## 1. 项目概况与硬性约束

- **回复语言**：所有面向用户的回复统一使用**中文**。
- **核心目标**：开发一款 Windows 桌面端软件（独立安装包 + 独立 UI，兼顾浏览器模式），通过电脑连接 AI 识别并操控 Android 手机（iOS 作为 V2 可选扩展）。
- **固定开发真机**：`c4afe37a`（`Redmi_K30_Pro`，product `lmi`，USB 调试已开启）。
- **核心技术栈与已确认演进边界**（详细见 `docs/V2_REMOTE_VIRTUAL_OCR_PLAN.md`，已定稿 **1A / 2B / 3A / 4A**）：
  - **桌面壳与前端**：Electron（Electron Egg）+ React + TypeScript + Tailwind CSS + shadcn/ui + Lucide Icons
  - **投屏与控制通道（1A + 2B）**：双通道并存（统一 `TransportAdapter`）——Android 13+ / 无线锁屏场景采用 **Python 侧实现的 DD-Remote 虚拟屏协议 + 无线 ADB**，低版本或直连场景回退 **Scrcpy**；不引入 Go 二进制依赖；叠加独立透明 Canvas/SVG AI 操作高亮层。
  - **组网配置（3A）**：内置 **Tailscale** 组网参数并**默认开启**（`tailscale.enabled = true`），未登录/未就绪时软降级，不阻塞局域网无线 ADB 与 USB 设备。
  - **核心控制后端与 AI 识别漏斗（4A）**：Python 3.12 + FastAPI（由 Electron 子进程托管，HTTP + WebSocket 通信）；采用三级识别漏斗：**无障碍树 (Mobilerun) → 轻量 OCR 加速层 (RapidOCR-ONNX，支持文字直击与上下文注入) → VLM 视觉兜底 (Mobilerun Vision / UI-TARS)**。
- **UI 设计基准**：参考 `docs/TECH_STACK_AND_DEV_PLAN.md` 第 3 节（浅色现代桌面工具风、顶部双栏、左侧三卡片控制栏、右侧 4 列多机位网格投屏区）。
- **代码同步策略**：
  - **GitHub (`origin`)**：通过 `scripts/sync-github.ps1` 定时自动同步。
  - **Gitee (`gitee`)**：**仅在重大架构/版本变更时**由人工触发 `scripts/backup-gitee.ps1` 备份，禁止自动推送。

---

## 2. 标准 Agents 开发团队编制

详细角色 Prompt、负责目录与交付契约见 `.agents/ROLES.md`。

| 角色 ID           | 角色名称                | 核心职责                                                          | 负责目录 / 范围                          |
| --------------- | ------------------- | ------------------------------------------------------------- | ---------------------------------- |
| `architect`     | 架构与总控 PM            | 任务拆解、前后端接口契约（REST/WS/IPC）、维护 `.agents/STATE.md`               | `AGENTS.md`, `.agents/`, `docs/`   |
| `backend-dev`   | Python 后端与 AI 引擎工程师 | FastAPI 服务、ADB 设备管理、Mobilerun 引擎封装、Portal 保活、动作事件流            | `backend/`                         |
| `frontend-dev`  | Electron 与前端 UI 工程师 | Electron Egg 壳、Python 子进程托管、React/TS 界面、Scrcpy 嵌入与 Canvas 高亮层 | `desktop/`                         |
| `device-qa`     | 真机联调与测试工程师          | 在实机 `c4afe37a` 上验证 ADB/Portal/Scrcpy/AI 操作，编写单元测试与端到端验证       | `backend/tests/`, `desktop/tests/` |
| `code-reviewer` | 代码审查与质量守护           | 审查代码质量、TS 类型契约、Ruff/ESLint 规范、性能与安全防线                         | 全仓库（只读审查）                          |
| `devops-sync`   | 打包发布与同步工程师          | Windows `.exe` 独立安装包构建、环境脚本、GitHub 定时同步与 Gitee 重大备份           | `scripts/`, 构建配置                   |



---

## 3. 标准开发工作流（SOP）

1. **启动对齐**：读取 `AGENTS.md` → `.agents/STATE.md` → 确认当前 Phase 与待办任务。
2. **角色分工**：主控 Agent 按任务性质调度对应角色（或以对应角色规范执行），避免越界修改非负责目录。
3. **契约先行**：前后端联调前，先由 `architect` 确认 `backend/app/schemas/` 与 `desktop/frontend/src/types/` 的字段一致。
4. **验证闭环**：每次功能实现后必须经过 `device-qa`（实机或测试验证）与 `code-reviewer` 检查，确认通过后再标记完成。
5. **交接落盘**：每次会话结束或完成一个里程碑时，**必须更新 `.agents/STATE.md`**（已完成、进行中、下一步、阻塞项），确保下一个窗口打开即可直接继续。

---

## 4. 额度控制、工作模式切换与新开窗口提醒规范

为降低不必要的上下文与 Token 消耗，所有参与开发的 Agent 必须遵守以下策略，并在触发条件出现时**主动提醒用户**：

1. **按需选择工作模式（单 Agent vs 并行子 Agent）**：
   - 简单修改、单模块开发或快速排查：默认使用**单 Agent 直接执行**，不额外派生子 Agent。
   - 遇到可完全解耦的跨模块任务（如同时开发 `backend/` 与 `desktop/`）或大范围代码审查：主动提醒用户**可切换为并行子 Agent 模式**以提升效率。
   - 遇到复杂架构设计或高风险改造：主动提醒用户可使用 `/plan` 或 `/grill-me` 先对齐方案再动代码。
2. **主动提醒新建窗口 / 压缩上下文**：
   - 每当**完成一个完整 Phase 或重要里程碑**并更新 `.agents/STATE.md` 后，主动提醒用户：**「当前阶段已落盘，建议新开一个窗口继续下一阶段，以保持上下文轻量并节省额度。」**
   - 当同一窗口对话轮次过长、或切换至完全不同的子模块开发时，主动提醒用户**新开窗口**或使用 `/compact` 压缩上下文。
3. **严守 V1 范围防线**：
   - 任何涉及 V2 范围（UI-TARS 并行、iOS、Go/Java 动态加载）的延伸实现，默认先提醒用户评估成本，不擅自展开，避免额外额度消耗。

