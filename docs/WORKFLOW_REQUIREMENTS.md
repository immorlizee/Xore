# Xore Workflow 分支需求与架构设计规范（WORKFLOW_REQUIREMENTS.md）

> **分支名称**：`workflow`  
> **基线分支**：`main`（Commit: `f008771`，已完成 V3 五层监督式社媒自主运维系统 Phase 0~F 全流程及 RapidOCR GPU 加速、本地 LLM Wiki 外部桥接）  
> **创建时间**：2026-12-12  
> **分支生命周期与隔离纪律**：本分支专注于**「Xore 自主工作流引擎与可视化编排（Visual Workflow & Automation Orchestrator）」**的深度研发。**在合并回 `main` 前，本分支完全独立管理需求、架构与研发进度，不推进主分支其他非相关功能**，确保功能聚焦、风险隔离与文档清晰。

---

## 1. 分支立项背景与核心目标

### 1.1 现状与痛点
在 `main` 分支中，系统已经具备完善的五层治理底座（账号宪法、沙箱、归属账本、熔断器）、三级感知漏斗（无障碍树 + RapidOCR + VLM）、内容生产与质检车间（LLM Wiki + Mem0 + 卡片渲染 + 质检 Agent）以及分级执行闭环（受控发布 + 意图路由 + 周度复盘）。

然而，当前各功能模块（如：选题初筛 → 生成卡片 → 推送相册 → 打开真机发布 → 监控评论）多以独立 API 或单一任务形式存在，缺乏**「灵活连贯的跨步骤自动化流水线（Pipeline/DAG）」**调度能力：
- 运维逻辑被分散硬编码在调度器中，难以直观定义自定义业务流；
- 缺乏基于条件分支（If-Else）、循环检测（Loop-Until）、超时告警与断点续跑机制；
- 运营人员无法直观查看“当前流水线执行到了哪一步、每一步的输入输出与截图证据”。

### 1.2 `workflow` 分支核心目标
构建轻量、可扩展、强容错的 **Xore Workflow 自动化编排系统**：
1. **工作流 DSL 与 DAG 引擎**：定义标准 JSON/YAML 工作流协议，支持串行、并行、分支条件判断、等待/延迟与异常跳转；
2. **丰富的标准步骤算子库（Step Operators）**：
   - **真机操控算子**：点击、滑动、输入文本、快速截图、推流至系统相册、拉起特定 App 页面；
   - **AI 与感知算子**：RapidOCR 读屏与关键字定位、选题多维评分、多角度文案起草、3:4 图文卡片渲染、内容质检核验、评论意图分类；
   - **控制与逻辑算子**：条件比较（数值/包含/正则）、循环重试、等待时间窗口、断点人工介入闸门（等待人工在前端或飞书点击确认）；
   - **协同与通知算子**：飞书 / 钉钉 / Telegram 消息卡片推送、写入 `AttributionAuditLedger` 归属账本、触发熔断器；
3. **前端工作流监控与编排中心（升级 `workflow` 选项卡）**：
   - 现有的「排班与归属审计」面板升级为全功能工作流管理中心；
   - 提供内置模板库（一键启用/克隆典型业务流）、实时执行状态追踪（步进可视化、每步耗时、输入输出与执行快照）；
   - 支持手动一键触发、定时触发与外部 Webhook 触发。

---

## 2. 典型业务工作流模板定义（Scenarios）

### 场景 1：小红书/抖音图文全流程受控发布流（`wf_social_publish_pipeline`）
```mermaid
flowchart TD
    T1["[Trigger] 晨间定时或人工触发"] --> S1["[AI] 选题生成与4维评分"]
    S1 --> C1{"评分 >= 7.0 ?"}
    C1 -- 否 --> E1["[Log] 记录否决日志，终止本次"]
    C1 -- 是 --> S2["[AI] 起草多版本文案 + 渲染3:4卡片"]
    S2 --> S3["[QA] 独立质检审查（广告法/违禁词/事实清单）"]
    S3 --> C2{"质检通过 ?"}
    C2 -- 否 --> S4["[AI] 打回根据反馈自动修正 (<=2次)"]
    S4 --> S3
    C2 -- 是 --> G1{{"[Gate] 人工决策闸门（工作台或飞书确认）"}}
    G1 -- 拒绝/超时 --> E2["[Notify] 记录人工跳过"]
    G1 -- 批准放行 --> S5["[Device] ADB推流图片至手机相册 + 刷新媒体库"]
    S5 --> S6["[Device] 启动小红书并进入发布页面预填草稿"]
    S6 --> S7["[Audit] 记录全链路动作归属账本"]
```

### 场景 2：全天候评论与私信线索自动化挖掘与防御流（`wf_comment_patrol_loop`）
```mermaid
flowchart TD
    T2["[Trigger] 时间片轮巡触发 (小红书/闲鱼)"] --> P1["[Device] 切换前台并截屏"]
    P1 --> P2["[OCR] RapidOCR 解析屏幕文本与评论列表"]
    P2 --> P3{"检测到滑块/风控弹窗 ?"}
    P3 -- 是 --> B1["[Safety] 触发熔断器，永久锁死人工接管并推IM报警"]
    P3 -- 否 --> P4["[Intent] 评论意图三分类路由"]
    P4 --> R1["[Case A: 购买咨询/求链接] -> 轮换话术安全回复"]
    P4 --> R2["[Case B: 质疑/投诉/争议] -> 锁死人工接管并标记待办"]
    P4 --> R3["[Case C: 真实痛点] -> 沉淀提取至 wiki/insights/ 知识库"]
```

---

## 3. 架构设计与数据契约（Data Contracts）

### 3.1 工作流数据模型（Workflow Schema）
```typescript
// 工作流定义模型
export interface WorkflowDefinition {
  workflow_id: string;
  name: string;
  description: string;
  category: "content_publishing" | "lead_patrol" | "device_maintenance" | "custom";
  version: string;
  enabled: boolean;
  trigger: WorkflowTriggerConfig;
  steps: WorkflowStepDefinition[];
  variables_schema?: Record<string, WorkflowVariableMeta>;
  created_at: string;
  updated_at: string;
}

// 触发器配置
export interface WorkflowTriggerConfig {
  type: "manual" | "cron" | "event" | "webhook";
  cron_expression?: string;
  event_filter?: {
    platform?: string;
    account_id?: string;
  };
}

// 步骤定义
export interface WorkflowStepDefinition {
  step_id: string;
  name: string;
  operator: string; // 如 "device.push_gallery", "ai.generate_draft", "ocr.read_screen", "control.condition"
  params: Record<string, unknown>;
  timeout_sec?: number;
  retry_count?: number;
  on_failure?: "abort" | "continue" | "jump_to_step";
  jump_target_step_id?: string;
}

// 运行实例记录
export interface WorkflowRunInstance {
  run_id: string;
  workflow_id: string;
  workflow_name: string;
  status: "pending" | "running" | "waiting_human" | "completed" | "failed" | "canceled";
  current_step_index: number;
  total_steps: number;
  context_vars: Record<string, unknown>;
  step_logs: WorkflowStepExecutionLog[];
  started_at: string;
  ended_at?: string;
  error_message?: string;
}
```

### 3.2 目录与文件规划
在 `workflow` 分支中，代码组织与职责边界如下：
```text
backend/app/
├── workflow/                         # [核心] 工作流引擎专属模块
│   ├── __init__.py
│   ├── engine.py                     # 工作流调度器与状态机
│   ├── context.py                    # 运行上下文栈与变量替换解析
│   ├── operators/                    # 标准算子库
│   │   ├── base.py                   # 算子基类与抽象协议
│   │   ├── device_ops.py             # 真机操作算子 (点击/截图/相册推流/启动App)
│   │   ├── ai_ops.py                 # AI算子 (评分/起草/质检/意图识别)
│   │   ├── perception_ops.py         # 视觉与读屏算子 (RapidOCR/无障碍树)
│   │   ├── control_ops.py            # 条件分支、延迟、循环与人工闸门
│   │   └── notify_ops.py             # 审计日志写入、飞书/钉钉通知与熔断
│   ├── templates.py                  # 内置预置模版定义
│   └── storage.py                    # 工作流定义与执行记录持久化
├── schemas/
│   └── workflow.py                   # Pydantic 数据模式
└── api/
    └── workflow.py                   # 工作流 REST 路由接口

desktop/frontend/src/
├── components/
│   └── workflow/                     # [前端] 工作流专属组件
│       ├── WorkflowListTab.tsx       # 工作流模版与自定义列表
│       ├── WorkflowRunDetailView.tsx # 步进状态、实时日志与截图监视器
│       ├── WorkflowFormModal.tsx     # 工作流编辑与参数弹窗
│       └── WorkflowManualTrigger.tsx # 快捷手动触发器
└── types/
    └── workflow.ts                   # 前端 TypeScript 契约
```

---

## 4. 分阶段研发路线图（Milestones W1 ~ W4）

| 里程碑 | 周期 / 权重 | 核心交付内容 | 验收标准 |
| :--- | :--- | :--- | :--- |
| **Milestone W1** | 核心底座 | • 定义工作流 Pydantic / TS Schema 数据契约<br>• 实现 `WorkflowExecutionEngine` 异步调度与执行栈<br>• 单元测试验证串行执行、变量透传与失败中断 | `pytest backend/tests/test_workflow_engine.py` 100% 通过，支持上下文变量插槽注入 |
| **Milestone W2** | 算子矩阵 | • 接入 `device_ops`（真机相册推流 + App拉起）<br>• 接入 `ai_ops` 与 `perception_ops`（RapidOCR + 选题评分 + 卡片渲染 + 质检）<br>• 接入 `control_ops`（If/Else 分支、循环与等待确认） | 所有算子实现标准输入输出契约，带超时与重试，各算子单元测试全通 |
| **Milestone W3** | 前端工作台 | • 升级 `desktop/frontend/src/components/ScheduleAndAuditPanel.tsx` 或重构为工作流综合面板<br>• 呈现预置模板、一键运行、实时步进高亮与执行快照查看 | 前端 `tsc -b && vite build` 0 错误，面板支持查看流水线每一步耗时与截图 |
| **Milestone W4** | 实机联调与合并验收 | • 在真机 `c4afe37a` 上跑通「相册推流 + 小红书发布草稿流水线」端到端实测<br>• 编写完整回归测试套件<br>• 执行代码审查与质量核验 | 满足合并准入指标，输出分支成果总结报告，准备合并回 `main` |

---

## 5. 合并回主分支准入清单（Merge Gates）

在将 `workflow` 分支合并回 `main` 前，必须严格满足以下准入硬指标：
1. **测试全绿无回归**：主分支原有的 87 个单元测试必须继续 100% 通过，且新增工作流测试必须全部通过；
2. **代码规范严守**：`ruff check backend` 0 错误，前端 `tsc -b && vite build` 0 警告/错误；
3. **架构纪律严守**：
   - 严禁在工作流执行中后台运行未经审批的任意动态代码（`exec`/`eval`）；
   - 工作流涉及的每个社媒操作必须写入 `AttributionAuditLedger` 归属账本；
   - 遇风控特征或违规告警必须立即阻断流水线并联动 `AccountCircuitBreaker` 熔断状态。

---

## 6. 当前状态与交接维护

本分支的实施进度独立记录于 [`.agents/WORKFLOW_STATE.md`](file:///d:/workspace/Antigravity/.agents/WORKFLOW_STATE.md)。
每次开发完毕或会话交接时，同步更新该状态文件。
