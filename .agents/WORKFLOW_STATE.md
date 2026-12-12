# Workflow 分支实时状态与多窗口交接看板（WORKFLOW_STATE.md）

> **分支名称**：`workflow`  
> **基线分支**：`main`（Commit: `f008771`）  
> **最后更新**：2026-12-12  
> **隔离纪律**：本分支为独立工作流引擎研发分支，在合并回主分支前**不推进主分支其他功能**。  
> **开发推进铁律**：必须遵守「框架先行 → 提出3个分级方案 → 用户输入通行口令 → 落地业务实现」门禁。

---

## 1. 核心技术选型已拍板
- [x] **底层核心图引擎**：`LangGraph` 为主 + 自研 FastAPI 动态路由挂载、变量表达式求值、存储适配器补全；
- [x] **前端架构**：`React Flow (@xyflow/react)` 画布 + `RJSF` 动态表单 + 开放组件与分区组系统（Action Deck）；
- [x] **新增核心节点**：`http.request`（HTTP请求库）+ `mcp.call_tool`（标准 MCP 客户端工具库）；
- [x] **安全模式与隔离环境**：固化使用项目自身虚拟环境（`backend/.venv` / 嵌入式），独立子进程超时沙箱执行；
- [x] **需求与总规文档**：[`docs/WORKFLOW_REQUIREMENTS.md`](file:///d:/workspace/Antigravity/docs/WORKFLOW_REQUIREMENTS.md) 已更新落盘；
- [x] **团队协作规程**：[`AGENTS.md`](file:///d:/workspace/Antigravity/AGENTS.md) 已更新「框架先行与审核门禁」硬性规范。

---

## 2. 里程碑任务分解（按框架先行推进）

- [ ] **Milestone W1：数据契约、动态路由网关与 LangGraph 图引擎底座**
  - [ ] 【框架输出】定义工作流 DSL、节点契约与接口模型（Pydantic & TS）
  - [ ] 【框架输出】`DynamicApiGateway` 动态路由挂载骨架
  - [ ] 【框架输出】`LangGraphWorkflowRunner` 抽象与存储适配器契约
  - [ ] 【审核门禁】提出 3 个改进方案，等待用户放行口令
  - [ ] 【业务落地】完成代码落地并通过单元测试验证
- [ ] **Milestone W2：标准算子库（解耦核心 + HTTP + MCP + 自定义代码）**
  - [ ] 【框架输出】定义算子基类与输入输出规范
  - [ ] 【框架输出】解耦现有真机控屏、RapidOCR、卡片渲染与质检为图节点
  - [ ] 【框架输出】实现 `http.request` 与 `mcp.call_tool` 节点骨架
  - [ ] 【审核门禁】提出 3 个改进方案，等待用户放行口令
  - [ ] 【业务落地】代码落地并通过各算子单元测试
- [ ] **Milestone W3：前端双层工作台与开放组件系统**
  - [ ] 【框架输出】React Flow 画布结构 + 动态分区组组件体系契约
  - [ ] 【审核门禁】提出 3 个改进方案，等待用户放行口令
  - [ ] 【业务落地】UI 落地与动态 API 绑定联调
- [ ] **Milestone W4：端到端实机验证与合并准入检查**
  - [ ] 真机 `c4afe37a` 端到端流水线实测
  - [ ] 主分支 87 个测试无回归，全量通过
  - [ ] 合并回 `main` 分支
