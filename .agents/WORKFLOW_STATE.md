# Workflow 分支实时状态与多窗口交接看板（WORKFLOW_STATE.md）

> **分支名称**：`workflow`  
> **基线分支**：`main`（Commit: `f008771`）  
> **最后更新**：2026-12-12  
> **隔离纪律**：本分支为独立工作流引擎研发分支，在合并回主分支前**不推进主分支其他功能**。  
> **开发推进铁律**：必须遵守「框架先行 → 提出3个分级方案 → 用户输入通行口令 → 落地业务实现」门禁。

---

## 1. 核心技术选型与架构规范（100% 已同步定稿）

- [x] **用户通行口令已确认**：收到唯一通行口令 `我已确认完需求无需改进，请立即推进项目落地`，门禁已正式解锁；
- [x] **底层核心图引擎**：`LangGraph` 为主 + 自研 FastAPI 动态路由挂载、变量表达式求值、存储适配器补全；
- [x] **前端架构**：`React Flow (@xyflow/react)` 画布 + `RJSF` 动态表单 + 开放组件与分区组系统（Action Deck）；
- [x] **新增核心通用节点**：`http.request`（HTTP万能请求库）+ `mcp.call_tool`（标准 MCP 客户端工具库）；
- [x] **按钮静默执行与参数反写**：默认静默执行，支持 `output_mapping` 将返回结果反写至局部/全局参数（State Chaining）；
- [x] **新增监控与结果展示组件**：`ParamStateViewer`（参数看板）+ `ResultDisplayWidget`（历史快照下拉回溯与状态徽章）；
- [x] **解耦持久化与并发原子锁**：前端 `FrontendStateBus` 串行队列 + 乐观锁版本号（`revision`），409 Conflict 自动静默合并重试；后端透明 KV 存储（`/api/v1/deck/state`）；
- [x] **双层快照与大文件分片**：热数据层（保留最新20次）+ 冷归档层（按月切片 `.jsonl`）+ 大文件按 `artifacts/YYYY-MM/DD/` 二级目录分片存储（带热快照 pin 保护与 2GB/7天软配额清理）；
- [x] **安全模式与隔离环境**：固化使用项目自身虚拟环境（`backend/.venv` / 嵌入式），独立子进程超时沙箱执行；
- [x] **项目独立环境维护文档**：[`docs/ENVIRONMENT_MAINTENANCE_GUIDE.md`](file:///d:/workspace/Antigravity/docs/ENVIRONMENT_MAINTENANCE_GUIDE.md) 已落盘；
- [x] **需求与总规文档**：[`docs/WORKFLOW_REQUIREMENTS.md`](file:///d:/workspace/Antigravity/docs/WORKFLOW_REQUIREMENTS.md) 完整定稿；
- [x] **团队协作规程**：[`AGENTS.md`](file:///d:/workspace/Antigravity/AGENTS.md) 审核门禁规范已更新。

---

## 2. 里程碑任务分解（按框架先行推进）

- [ ] **Milestone W1：数据契约、动态路由网关、状态中继与 LangGraph 图引擎底座**
  - [ ] 工作流 DSL、节点契约与接口模型（`backend/app/schemas/workflow.py` 与 `types/workflow.ts`）
  - [ ] `DynamicApiGateway` 动态路由挂载器（`/api/v1/flow/{api_name}`，带 AST 表达式求值与 Swagger 即时重载）
  - [ ] `DeckStateRouter` 通用状态中继与乐观锁（`/api/v1/deck/state`）
  - [ ] `LangGraphWorkflowRunner` 封装与本地存储适配器（热数据 20 次 + 冷归档 jsonl + 产物日期分片）
  - [ ] 单元测试验证（全量通过）
- [ ] **Milestone W2：标准算子库（解耦核心 + HTTP + MCP + 自定义代码）**
  - [ ] 解耦现有真机控屏、RapidOCR、卡片渲染与质检为图节点
  - [ ] 实现 `http.request` 与 `mcp.call_tool` 节点
  - [ ] 实现 `code.python_runner` 沙箱运行节点
- [ ] **Milestone W3：前端双层工作台与开放组件系统**
  - [ ] React Flow 高级编排画布（节点拖拽连线）
  - [ ] 分区组管理与开放组件（ActionButton静默执行/反写、ParamStateViewer、ResultDisplayWidget历史下拉）
  - [ ] RJSF 参数弹窗动态生成
- [ ] **Milestone W4：端到端实机联调与合并验收**
  - [ ] 真机 `c4afe37a` 端到端流水线实测
  - [ ] 主分支 87 个测试无回归，全量通过
  - [ ] 合并回 `main` 分支
