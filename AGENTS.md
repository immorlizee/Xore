# AGENTS.md — AI Phone Controller 项目总控与多窗口协作规范

> **强制规则**：任何新窗口/新会话在开始开发任务前，**必须先读取本文件**，并同步读取 `.agents/STATE.md`（当前进度与交接状态）、`docs/TECH_STACK_AND_DEV_PLAN.md`（基础技术选型）以及 `docs/V3_SUPERVISORY_SOCIAL_OPS_PLAN.md`（五层监督式社媒自主运维架构与 Phase C~F 演进规范），确保跨窗口无缝续接。

---

## 1. 项目概况与硬性约束

- **回复语言**：所有面向用户的回复统一使用**中文**。
- **核心目标**：开发一款支持系统托盘后台常驻的 Windows 桌面端软件（独立安装包 + 独立 UI，兼顾浏览器模式），通过电脑连接 AI 识别并操控 Android 手机，构建面向**小红书、抖音、闲鱼**的**「人在策略与闸门处决策，AI 在执行与监控处干活」五层监督式社媒自主运维系统**（覆盖「内容发帖涨粉/带货」与「评论区/私信挖线索获客」双闭环；支持前期 1 机多平台错峰运维、后期多机专机专用平滑演进；iOS 作为远期可选扩展）。
- **固定开发真机**：`c4afe37a`（`Redmi_K30_Pro`，product `lmi`，USB 调试已开启）。
- **核心技术栈与已确认演进边界**（详细见 `docs/V2_REMOTE_VIRTUAL_OCR_PLAN.md`，已定稿 **1A / 2B / 3A / 4A**）：
  - **桌面壳与前端**：Electron（Electron Egg）+ React + TypeScript + Tailwind CSS + shadcn/ui + Lucide Icons
  - **投屏与控制通道（1A + 2B）**：双通道并存（统一 `TransportAdapter`）——Android 13+ / 无线锁屏场景采用 **Python 侧实现的 DD-Remote 虚拟屏协议 + 无线 ADB**，低版本或直连场景回退 **Scrcpy**；不引入 Go 二进制依赖；叠加独立透明 Canvas/SVG AI 操作高亮层。
  - **组网配置（3A）**：内置 **Tailscale** 组网参数并**默认开启**（`tailscale.enabled = true`），未登录/未就绪时软降级，不阻塞局域网无线 ADB 与 USB 设备。
  - **核心控制后端与 AI 识别漏斗（4A）**：Python 3.12 + FastAPI（由 Electron 子进程托管，HTTP + WebSocket 通信）；采用三级识别漏斗：**无障碍树 (Mobilerun) → 轻量 OCR 加速层 (RapidOCR-ONNX，支持文字直击、内容总结/评论提取与上下文注入) → VLM 视觉兜底 (Mobilerun Vision / UI-TARS)**。
- **社媒自主运维五层监督与风控铁律**（详细见 `docs/V3_SUPERVISORY_SOCIAL_OPS_PLAN.md`）：
  1. **账号与设备解耦**：所有策略、知识库、配额、日志均挂载于 `SocialAccount`；前期支持单机 `TimeSlotMutex` 多平台错峰排班，后期无缝切换为多机 1 机 1 号专机专用；桌面端支持最小化至系统托盘按随机时间窗唤醒执行。
  2. **宪法与质检前置**：第一层采用开源 **`ElizaOS Characterfile`（兼容 `Character Card V2`）+ 账号宪法**（人设调性、绝对禁忌、商业红线、频控与夜间静默）强制注入所有下游 Agent 且对 Agent 只读；第二层选题须经 4 维评分（`< 7/10` 否决）与晨间人工决策闸门（工作台 + 飞书/钉钉/Telegram）；第三层采用 **LLM Wiki 本地双链 Markdown 知识库（`facts/` 只读事实与 `insights/` 洞察分离 + `SQLite FTS5`）** 及开源 **`Mem0`（本地嵌入式模式）** 记忆中枢，并通过独立质检 Agent 预检。
  3. **文件沙箱、禁后台动态 `exec` 与外部工具桥接**：每个账号读写严格限制在独立工作区沙箱内，无人值守后台默认**禁止任意动态代码执行（防间接提示词注入）**；预留三通道外部辅助工具桥接层（标准 `MCP Client` 扩展槽 + 剪映/海报渲染等桌面适配器 + 手机工具 App 串联协议）。
  4. **分级执行与硬锁红线**：官方 API 优先，无 API 平台放弃 Web 伪造登录硬发，默认走「AI 准备/草稿 → 人工审批」；提供颗粒度到任务类型的 `[人工审批] ⇄ [受控自动]` 丝滑切换开关（发布失败重试 `≤ 2`）；**质疑/投诉/售后承诺类评论永久锁死人工接管**，默认禁止全自动跨账号蹭评引流。
  5. **全链路归属与人工熔断复位**：每一条动作必须记录完整归属链（设备 → 账号 → 任务 → Agent → 规则 → 置信度 → 审批状态）；触发异常熔断（连败 2 次、验证码/平台警告、7 日数据跌 `> 40%`）后**必须由人工确认复位**，严禁自动重启。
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
3. **严守架构范围与合规防线**：
   - 任何涉及未立项高成本范围（UI-TARS 并行投票、iOS、Go/Java 动态加载）的延伸实现，默认先提醒用户评估成本，不擅自展开。
   - 严禁实现任何绕过 `AccountConstitution`（账号宪法）、越出账号文件工作区沙箱、后台无人值守执行任意未审批动态代码、脱离 `AttributionAuditLedger`（无归属野动作）、硬闯验证码/平台风控或对投诉售后自动回复的逻辑。

