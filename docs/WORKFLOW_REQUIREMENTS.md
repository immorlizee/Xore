# Xore Workflow 分支需求与架构设计规范（WORKFLOW_REQUIREMENTS.md）

> **分支名称**：`workflow`  
> **基线分支**：`main`（Commit: `f008771`）  
> **最后更新**：2026-12-12  
> **分支生命周期与隔离纪律**：本分支专注于**「Xore 自主工作流引擎与可视化编排（Visual Workflow & Automation Orchestrator）」**的深度架构重构。在合并回 `main` 前，本分支完全独立管理需求、架构与研发进度，不推进主分支其他非相关功能。

---

## 1. 核心架构与技术选型定稿

### 1.1 核心引擎：LangGraph (主) + 自研扩展补全 (辅)
- **底层图引擎**：采用开源成熟的 **`langgraph`**（纯 Python 轻量库，天然支持 StateGraph 有向循环图、条件边 Conditional Edges、状态通道与基于 Checkpoint 的中断挂起 `interrupt`）；
- **自研扩展层（补全 LangGraph 不满足的部分）**：
  1. **FastAPI 动态路由热挂载器 (`DynamicApiRouter`)**：将编排好的 Graph 动态包装为标准 FastAPI HTTP 路由（统一命名空间 `/api/v1/flow/{api_name}`），支持动态注册、更新与卸载，无需重启后端；
  2. **模板变量插槽解析器 (`ExpressionEvaluator`)**：支持 `{{ $json.param }}` 与 `{{ $node["id"].output }}` 跨节点表达式求值；
  3. **Xore 统一业务契约适配**：将现有真机操作（ADB）、OCR、相册推流、账号沙箱、归属审计账本（AttributionAuditLedger）无缝封装为可复用的图节点；
  4. **可插拔存储适配器 (`StorageAdapter`)**：支持本地 JSON/SQLite 持久化并预留云端/远程接口。

### 1.2 前端工作台三合一与开放组件系统
- **编排层（高级模式/画布）**：基于 **`@xyflow/react` (React Flow)** 实现类似 n8n 的可视化节点拖拽、连线、参数配置面板与一键发布为 API 路由；
- **执行层（动态操作台 / Action Deck）**：
  - **分区组管理（Section / Group）**：允许用户在界面动态添加、重命名、拖拽排序不同业务分区（如：【小红书矩阵运营】、【闲鱼自动化】、【真机硬件维护】）；
  - **开放前端组件系统（Open Widget System）**：
    1. **`ActionButton`（功能按钮）**：
       - **预设参数与静默执行**：创建时已预设固定参数或引用局部/全局参数（如 `{{ global.account_id }}`）；默认**静默一键执行**，直接调用 API 并展示结果；
       - **人工交互拦截（可选）**：仅在显式配置为“需要人工输入参数、上传图片或文件”时，点击才弹出表单弹窗；
       - **参数流转与结果回写（State Chaining）**：执行成功后，可配置将返回结果（如 `res.image_url` 或 `res.draft_id`）自动反写更新到局部或全局参数中，供后续任务链式复用；
    2. **`VariableInput`（动态输入/配置框）**：动态绑定并修改流程局部或全局变量；
    3. **`MetricCard`（数据指标卡片）**：展示 API 轮询或推送的状态、线索总数、配额剩余；
    4. **`InfoBanner`（图文/文字引导标签）**：业务操作规范、人设说明与流程提示；
    5. **`ParamStateViewer`（当前页面参数监控看板）**：实时可视化展示当前作用域内的全部局部/全局参数键值状态，便于调试与上下文把控；
    6. **`ResultDisplayWidget`（按钮执行结果可视化组件）**：专用于绑定特定按钮，当按钮触发后以格式化 JSON、Markdown、生成卡片预览或运行日志形式常驻展示最新执行结果。
- **参数弹窗**：集成 **`react-jsonschema-form` (RJSF)**，根据自定义 API 定义的 JSON Schema 动态生成表单框体，零手写表单组件。
- **前后端严格解耦**：前端仅负责组件配置、页面布局、调用 API 与呈现结果，不越界侵入后端逻辑。

---

## 2. 算子库规划（包含新增核心节点）

1. **官方解耦核心算子**：
   - `device.adb_action`：真机点击、滑动、输入、截图
   - `device.push_gallery`：3:4 图文卡片推入相册并广播通知媒体库刷新
   - `device.launch_app`：指定 Package 启动并拉起前台
   - `perception.rapidocr`：RapidOCR 读屏与关键字坐标识别
   - `ai.generate_draft`：多角度文案起草与 3:4 卡片排版
   - `ai.qa_gatekeeper`：广告法、平台违禁词与事实清单独立审查
   - `intent.router`：评论与私信意图三分类
   - `control.condition` / `control.delay`：条件分支与等待
2. **重磅新增两大通用算子**：
   - **`http.request` 节点（通用 HTTP 请求库）**：
     - 类似 n8n HTTP Request 节点，支持配置 URL、Method（GET/POST/PUT/DELETE）、Headers、Query 参数、JSON Body；
     - 支持跨节点引用上游变量（如 `{{ $node["login"].token }}`），输出作为下游节点入参。
   - **`mcp.call_tool` 节点（标准 MCP Client 客户端集成库）**：
     - 基于标准 Model Context Protocol（MCP）客户端协议；
     - 支持配置本地 stdio 或远程 SSE/HTTP MCP Server，允许调用外部工具（如飞书文档导出、Google Drive、Canva 素材等）并将结果交由下游节点。
3. **自定义代码节点（`code.python_runner`）**：
   - 支持在流程中插入自定义 Python 代码；
   - 依赖项目自身固定的隔离环境，在独立子进程沙箱中运行，带强制超时与资源上限。

---

## 3. 四大高价值扩展设计

1. **模板变量插槽表达式语法（Expression Evaluator）**：
   - 支持在节点参数、URL、Body 中直接书写 `{{ $json.field }}`，运行时自动提取上下文。
2. **动态 API 统一命名空间与 Swagger 导出**：
   - 动态路由挂载在 `/api/v1/flow/{api_name}`，自动生成 OpenAPI 文档与 cURL 示例。
3. **单步调试与结果快照（Step-by-Step Test Run & Snapshot）**：
   - 画布中支持单独对某个节点执行单步测试，返回输入/输出数据及执行耗时。
4. **前端操作台布局配置导入导出（Layout Sync）**：
   - 支持将配置好的分区组、按钮与指标卡片导出为 JSON，并在其他客户端一键导入复原。

3. **两大解耦持久化机制**：
   - **通用状态中继 (`/api/v1/deck/state`)**：提供透明的 KV 存储与乐观锁 (`revision`)，前端 StateBus 队列拦截 409 自动静默合并重试，防并发覆盖。
   - **双层快照与滚动归档**：
     - **热数据层 (`hot_snapshots.json`)**：每个流程仅保留最新 20 次执行快照，开机即秒级反显；
     - **冷归档层 (`archive/runs_YYYY_MM.jsonl`)**：超限快照异步非阻塞写入按月切片的 `.jsonl` 归档；
     - **大文件产物防膨胀分片机制 (`artifacts/YYYY-MM/DD/`)**：截图/卡片等超大二进制数据按 `年-月/日` 二级子目录分片隔离存储，严禁单目录文件堆积；同时设置 7 日/2GB 软配额滚动轮转，快照中仅存相对路径引用。
   - **历史回溯展示组件**：`ResultDisplayWidget` 顶部提供带状态徽章（🟢成功/🔴失败/🟡中断）的历史快照下拉切换器。

---

## 4. 固化隔离环境机制与后期维护指南（SOP）

### 4.1 环境定位
项目使用自身的固定隔离环境：
- 开发调试期：`backend/.venv`（Python 3.12 虚拟环境）；
- 最终打包期：内嵌随客户端分发的独立嵌入式 Python 运行时。
- **原则**：绝不依赖系统全局未知的 Python 环境，保证多设备分发运行一致性。

### 4.2 后期维护与修改 SOP
若后期需要为环境添加新的依赖包、升级包或维护环境：
1. **添加新依赖（通过虚拟环境专用 pip）**：
   ```powershell
   & "backend\.venv\Scripts\pip.exe" install <package_name>
   ```
2. **冻结依赖清单（保持项目记录同步）**：
   ```powershell
   & "backend\.venv\Scripts\pip.exe" freeze > backend/requirements.txt
   ```
   并在 `backend/pyproject.toml` 中的 `dependencies` 追加对应版本约束。
3. **隔离修复与重构机制**：
   - 若虚拟环境出现 DLL 冲突或损坏，可通过根目录环境安装脚本重建：
     ```powershell
     powershell -File scripts/setup-onnxruntime.ps1
     ```
   - 打包时由构建脚本自动读取 `backend/requirements.txt` 并归档进嵌入式运行时。

---

## 5. 任务推进纪律：框架先行与审核门禁

根据 `AGENTS.md` 最新规范，为防止 Token 损耗并保证工程高质量：
1. **框架先行，不堆代码**：在确定任务后、落地实现前，严禁直接填充大段具体业务逻辑代码，只输出骨架与接口契约；
2. **审核机构 3 个分级方案**：审核机构必须输出至少 3 个具体改进方案，严格标注：
   - **【强制执行】**：核心安全、接口契约不一致或架构风险；
   - **【优先执行】**：关键效能、复用性与鲁棒性提升；
   - **【建议执行】**：体验优化与扩展预留；
3. **唯一放行通行口令**：必须等待用户明确回复：
   > **`我已确认完需求无需改进，请立即推进项目落地`**
   收到此指令后，方可进入具体的业务代码实现与落地。
