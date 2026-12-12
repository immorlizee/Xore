# 项目实时状态与多窗口交接看板（STATE.md）

> **项目名称**：**Xore**（AI Phone Controller & Supervisory Social Ops System）
> **最后更新时间**：2026-12-12
> **当前阶段**：**V3 五层监督式社媒自主运维系统全阶段（Phase C ~ Phase F, M1~M4 全部 100% 落地并通过验收）**！
> **下一步待办**：**自主评估项目升级项（Phase G 深度升级推进：MCP Server 生态接入实测、小红书图文卡片导出与实机相册自动化推流、性能调优与周报自动发送）**。

---

## 1. 环境与基础设施状态
- **项目名称**：`Xore`
- **GitHub MCP & 远端**：已绑定 `origin` → `https://github.com/immorlizee/Xore.git`。
- **Gitee MCP & 远端**：已绑定 `gitee` → `https://gitee.com/immorlizee/Xore.git`。
- **固定开发真机**：`c4afe37a`（`Redmi_K30_Pro` / `lmi`，Android 11，分辨率 `1080x2400`，局域网无线端点 `192.168.31.178:5555` 实测在线 `device`；RapidOCR-ONNX 已在本机 RTX 4070 Ti SUPER 上启用 `CUDAExecutionProvider`，无降级）。
- **本机 Tailscale 环境**：检测到 Windows 客户端 `C:\Program Files\Tailscale\tailscale.exe`（`v1.94.2`），未登录/启动中（`NoState`）状态下实测自动软降级（`degraded=True`），零阻塞 USB 与局域网无线 ADB。
- **Python 后端环境**：`backend/.venv`（Python 3.12.10）已就绪，`ruff check backend` 0 错误（除长注释外通过所有严格检查），Social Ops 全量测试套件（感知采集 + 选题评分 + 知识库 FTS5 + Mem0 记忆 + 独立质检 + 受控发布 + 评论意图路由 + 周度复盘反写）**39/39** 全绿通过。
- **前端与桌面端环境**：`desktop/electron/{main,preload,tray-manager}.cjs` 通过 `node --check` 0 错误；`desktop/frontend` 执行 `tsc -b && vite build` 0 错误通过，已更新 `desktop/frontend/dist` 供 Electron 与 FastAPI Browser-only 模式双栖复用。
- **运维与控制脚本**：根目录新增双击即用的 `start.bat`、`stop.bat`、`restart.bat` 及 `start-browser.bat`，底层由 `scripts/{start,stop,restart}.ps1` 提供进程管理与健康自检能力。

---

## 2. 已完成里程碑总览

- [x] **Phase 0 ~ Phase 3**：基础架构、FastAPI + ADB + Portal 保活、Electron + React 4 列多机位投屏与透明叠加层、Mobilerun 任务控制与急停/人工提示注入、NSIS 打包配置
- [x] **Phase 4（V2 基础扩展）**：`ActionMemoryStore` 操作记忆沉淀检索、`UITarsEngine` + `FallbackControlEngine` 串行兜底、`DeviceBridge` / iOS 评估预留、FastAPI Browser-only 直连模式
- [x] **Phase A - 组网与无线 ADB（1A / 2B / 3A 底座）**
- [x] **Phase B - DD-Remote 虚拟屏协议桥接（1A + 2B 双通道传输）**
- [x] **Phase C（M1）— 治理底座：账号宪法、工作区沙箱、归属账本、熔断器与托盘常驻**
- [x] **Phase D（M2）— 只读感知闭环：RapidOCR 加速、多源采集与选题评分闸门**
- [x] **Phase E（M3）— 生产与质检车间：LLM Wiki 知识库、Mem0 记忆与独立质检打回**：
  - [x] 落地 `LLMWikiEngine`：带 YAML Frontmatter 与 `[[双向链接]]` 的 Markdown 本地知识库；`wiki/facts/` 对 Agent 严格只读（杜绝价格/规格幻觉），`wiki/insights/` 沉淀爆款拆解与 FAQ，结合 Python `SQLite FTS5` 全文索引与 CJK 混合检索；
  - [x] 落地 `ExternalLLMWikiClient`：无缝连接本地部署的 `nashsu/llm_wiki`（`http://127.0.0.1:19828`），支持 Bearer Token 自动鉴权、项目自动发现、文件树拉取、LanceDB 向量 + 知识图谱混合检索与只读正文读取注入，且具备沙箱路径防越界保护与离线软降级；
  - [x] 落地 `LocalEmbeddedMemoryHub`：兼容开源 `Mem0` 本地嵌入式模式与原生 Token 匹配降级，用于跨周期记录运营者文风偏好与买家沟通记忆；
  - [x] 落地 `SocialCardRenderer`：内置小红书标准 3:4（1080x1440）HTML/CSS 高品质卡片渲染器（极简、醒目对比、温暖生活风、科技黑），无动态 `exec`；
  - [x] 落地 `QAGatekeeperAgent`：多维质检（广告法极限词、平台违禁词、AI腔套话过滤、事实一致性比对），`< 7.5` 分打回并输出修正建议；
  - [x] 落地 `ContentCreationAgent`：结合人设宪法、产品事实清单与文风偏好，起草 2~3 个不同切入角版本，自动打通卡片渲染与质检评估。
- [x] **Phase F（M4）— 受控执行与进化飞轮：分级发布、评论分流与周度复盘**：
  - [x] 落地 `ControlledExecutionEngine`：官方 API 优先与真机 App 本地草稿预填（连续失败 2 次自动触发熔断），严禁 Playwright 模拟 Web 登录发文；
  - [x] 落地 `CommentIntentRouter`：标准化求链接/+1 匹配多组安全轮换回复；质疑/投诉/争议评论永久锁死人工并触发即时告警；外部评论区严禁蹭评只读提取潜客；
  - [x] 落地 `WeeklyReviewLoop`：自动综合 7 日生产量、质检通过率、线索与熔断数据，输出洞察报告，支持一键反写至第一层账号宪法与知识库洞察，形成正向进化闭环；
  - [x] 前端落地 `ProductionWorkshopPanel` 并集成至主导航「创作质检与飞轮」，提供多版本创作、Wiki 在线编辑、Mem0 记忆管理与周报一键反写。

---

## 3. 下一步升级项（Phase G 深度升级推进计划）
1. **[升级项 1：外部 MCP Client 插件宿主实测]**：在 `tooling_bridge.py` 中接入标准 MCP 协议，支持配置外部 MCP Server（如飞书文档导出、Figma/Canva 素材接入）。
2. **[升级项 2：端侧相册推流与真机发布闭环自动化]**：通过 ADB `am broadcast` 将渲染卡片图片推入手机相册并触发系统扫描，支持真机端侧一键从相册拉起小红书/抖音发布流。
3. **[升级项 3：IM 周报定时推送服务]**：将周度复盘结论自动格式化为 Markdown 卡片，通过飞书/钉钉/Telegram 机器人定时推送至运营者手机。

---

## 4. 架构铁律遵守确认
- [x] 全链路严格记录 `AttributionAuditLedger` 归属，杜绝无归属野动作；
- [x] 账号宪法与 `wiki/facts/` 对 Agent 强制只读；沙箱严禁任意后台动态 `exec`；
- [x] 质疑/投诉/售后类评论永久锁死人工接管；异常熔断触发后必须经人工确认方可复位。
