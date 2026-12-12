# Workflow 分支实时状态与多窗口交接看板（WORKFLOW_STATE.md）

> **分支名称**：`workflow`  
> **基线分支**：`main`（Commit: `f008771`）  
> **创建时间**：2026-12-12  
> **隔离纪律**：本分支为独立工作流引擎研发分支，在合并回主分支前**不推进主分支其他功能**。

---

## 1. 分支当前阶段
- **当前状态**：**分支已建立，需求文档已立项（Milestone W1 待启动）**
- **当前分支需求文档**：[`docs/WORKFLOW_REQUIREMENTS.md`](file:///d:/workspace/Antigravity/docs/WORKFLOW_REQUIREMENTS.md)
- **待启动任务**：
  - **Milestone W1**：工作流 DSL Schema 契约设计（`backend/app/schemas/workflow.py` 与 `desktop/frontend/src/types/workflow.ts`）与异步执行引擎核心（`WorkflowExecutionEngine`）。

---

## 2. 里程碑完成进度

- [ ] **Milestone W1（DSL 数据契约与执行底座）**
  - [ ] Pydantic 与 TypeScript 工作流数据契约
  - [ ] 上下文变量栈与模板插槽解析器（`WorkflowContext`）
  - [ ] 异步执行引擎与状态机（`WorkflowExecutionEngine`）
  - [ ] 单元测试套件（`test_workflow_engine.py`）
- [ ] **Milestone W2（标准步骤算子库）**
  - [ ] 真机操控算子（相册推流、截图、点击滑动、拉起 App）
  - [ ] AI 与感知算子（RapidOCR 读屏、选题评分、卡片渲染、内容质检、意图分类）
  - [ ] 控制算子（If/Else 分支、循环重试、人工审批等待闸门）
  - [ ] 协同算子（IM 通知推送、归属账本落盘、熔断触发）
- [ ] **Milestone W3（前端工作台与编排看板）**
  - [ ] 升级 `workflow` 导航面板
  - [ ] 模板列表与一键运行
  - [ ] 实时执行状态追踪与步骤耗时/截图回溯
- [ ] **Milestone W4（实机联调与合并验收）**
  - [ ] 实机 `c4afe37a` 跑通端到端图文发布与巡检流
  - [ ] 全量回归测试通过（主分支 87 测试 + 本分支测试）
  - [ ] 合并回 `main` 分支

---

## 3. 合并准入硬性检查项
- [ ] 后端测试 100% 通过（无主分支功能回归）
- [ ] 前端 `tsc -b && vite build` 0 错误
- [ ] 严守五层监督式社媒运维安全红线（沙箱、只读事实、归属账本、异常熔断）
