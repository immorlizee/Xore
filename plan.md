# Xore — Phase D（M2 只读感知闭环）断点续传执行计划（`plan.md`）

> **用途**：专为防额度中断 / 跨窗口无缝续接设计（已完成 Phase C 6/6，当前推进 Phase D）。  
> **执行铁律（必读）**：
> 1. **按序单步推进**：每次仅执行**当前第一个未勾选 `[ ]`** 的原子检查点（Checkpoint）。
> 2. **完成即刻落盘**：每个 Checkpoint 的代码与对应验证命令跑通后，**必须在同一轮第一时间更新本文件（`[ ]` → `[x]` 并填写测试结果）及 `.agents/STATE.md`**，绝不攒到最后才落盘。
> 3. **中断恢复口令**：若因额度耗尽中断，下次新开窗口只需发送：**`继续按 plan.md 执行 Phase D`**，新窗口 Agent 读取 `AGENTS.md` → `.agents/STATE.md` → `plan.md` 后直接从下一个 `[ ]` 检查点继续。

---

## 0. 当前断点进度总览

- **所属阶段**：Phase D（M2 只读感知闭环：RapidOCR-ONNX 读屏加速、三平台只读巡检 + RSS/热榜多源采集、4 维选题评分否决器 `< 7.0` 丢弃、潜客线索入库与晨间选题放行闸门）
- **当前待执行检查点**：`D5`
- **已完成进度**：`4 / 6`

| 检查点 | 模块范围 | 状态 | 独立验收门禁 |
| --- | --- | --- | --- |
| **D1** | 前后端数据契约对齐（扩展 `schemas/social_ops.py` & `types/api.ts`） | `[x]` 已完成（`ruff` + `tsc -b` 全绿） | `ruff check` + `tsc -b` |
| **D2** | `ocr_accelerator.py`（RapidOCR 读屏总结、评论去重、风控检测、7日指标）+ 真机基准测速 | `[x]` 已完成（14/14 单元测试通过，真机测速 ~717ms，CPU 优雅降级就绪） | `pytest test_ocr_accelerator.py` + 真机实测 |
| **D3** | `collector.py` 多源只读采集器 + `scorer.py` 4 维评分否决器（`< 7.0` 丢弃）与潜客线索入库 | `[x]` 已完成（11/11 单元测试通过，SSRF 防护、4D 评分与沙箱入库全绿） | `pytest test_social_collector_scorer.py` |
| **D4** | 飞书/钉钉/Telegram 通知适配器 + 晨间选题放行闸门（`1/2/跳过`）+ `/api/v1/social/*` 路由扩展 | `[x]` 已完成（7/7 接口测试通过，IM 机器人加签、批次推送与快捷拍板全绿） | `pytest test_social_perception_api.py` |
| **D5** | 前端 Phase D API 客户端封装 + `PerceptionAndChannelConfigPanel.tsx`（OCR 测速 & IM/RSS 配置） | `[ ]` 待执行 | `tsc -b` |
| **D6** | `SocialWorkbenchPanel.tsx` 晨间选题放行箱与潜客库激活 + `vite build` + 真机全链路验收 | `[ ]` 待执行 | `ruff` + 全量 `pytest` + `vite build` |

---

## 1. 原子检查点详细实施清单

### [x] Checkpoint D1 — 前后端数据契约先行（Schema & TS Types）
- **目标**：严格遵循 SOP「契约先行」，一次性对齐 Phase D 第二层感知、评分、潜客线索、晨间闸门与 IM 通知契约。
- **产出/修改文件**：
  1. 扩展 `backend/app/schemas/social_ops.py`（Pydantic v2）：
     - 枚举：`SignalSourceType` (`device_screen_readonly` | `rss_feed` | `hot_rank` | `manual_seed`)、`SignalDecisionStatus` (`pending_score` | `vetoed` | `queued_for_gate` | `approved_for_production` | `skipped`)、`LeadIntentType` (`purchase_inquiry` | `pain_point` | `comparison` | `other`)、`NotifierPlatform` (`feishu` | `dingtalk` | `telegram`)。
     - RapidOCR 加速层模型：`OCRTextLine`、`ExtractedCommentItem`、`ScreenPostDigest`（标题、作者、正文摘要、话题标签、赞/藏/评计数、风控/验证码警告标记、提取评论列表、耗时 ms、ONNX Provider）、`OwnMetrics7dSnapshot` & `OwnMetricsEvaluateRequest`（近 7 日平均阅读/互动与基线对比，跌幅 `> 40%` 联动熔断）。
     - 多源采集与 4 维评分：`RssSourceItem`、`PerceptionCollectRequest`、`CandidateSignal`、`ScoreDimensions`（`persona_fit`, `controversy_safety`, `timeliness`, `commercial_relevance` 均 `0~10`）、`TopicScoreCard`（总分 `total_score`、是否一票否决 `hard_vetoed`、否决/推荐理由 `verdict_reason`、建议切入角 `suggested_angles`）、`LeadClue`（只读潜客求购线索）。
     - 晨间选题闸门与 IM 通知：`MorningGateItem`、`MorningGateBatch`、`MorningGateDecisionRequest`（支持结构化序号或原始回复文本 `"1"`, `"2"`, `"1,2"`, `"跳过"`）、`NotifierChannelConfig` / `NotifierConfigPayload`（密钥脱敏输出）、`NotifierSendResult`。
  2. 扩展 `desktop/frontend/src/types/api.ts`：1:1 补齐上述 TypeScript 接口。
- **验收命令**：
  - `backend\.venv\Scripts\ruff.exe check backend/app/schemas`
  - `npm --prefix desktop/frontend exec tsc -- -b`

---

### [x] Checkpoint D2 — RapidOCR-ONNX 读屏加速层与真机基准验证
- **目标**：在 `backend/app/engines/ocr_accelerator.py` 交付承接 4A 三级识别漏斗的 RapidOCR 加速层，并在在线真机 `Redmi_K30_Pro` 完成耗时与准确率基准验证。
- **产出/修改文件**：
  1. `backend/app/engines/ocr_accelerator.py`：
     - 复用进程级单例 `OCRService.instance()`，支持输入图像字节或指定 `device_serial` / `serial_or_bytes`（优先取实时视频流帧，回退 `TransportManager` / `ADBManager.capture_screenshot_png`）；
     - `locate_text_targets(lines, keyword)` & `format_ocr_context_for_llm(lines)`：支撑 4A 文字直击与低 Token 坐标上下文注入；
     - `summarize_post_screen(serial_or_bytes, xml_text=None, platform=...)`：融合无障碍树与 RapidOCR，结构化提取标题、正文摘要、`#话题标签`、赞/藏/评互动数字，内置**验证码/滑块/封禁限流弹窗检测器**；
     - `merge_and_deduplicate_comments(raw_batches)`：多屏滚动评论指纹归一化去重，自动标注求购线索（`求链接` / `怎么买` / `+1` / `多少钱`）与真实痛点（`发热` / `续航崩` / `避坑` 等）；
     - `evaluate_own_7d_metrics(...)`：解析自身作品近 7 日指标并计算相较基线的涨跌幅（跌幅 `> 40%` 自动联动熔断）。
  2. 新增单元测试 `backend/tests/test_ocr_accelerator.py`（14/14 全绿）。
  3. 真机 `192.168.31.178:5555` 实机调用基准测速：单帧截图 + RapidOCR-ONNX CPU 端到端解析耗时约 `717.4 ms`，CUDA 缺失时无感自动软降级 `CPUExecutionProvider`。
- **验收通过记录**：
  - `backend\.venv\Scripts\ruff.exe check backend`（0 错误，全绿）
  - `backend\.venv\Scripts\pytest.exe backend/tests/test_ocr_accelerator.py`（14 passed in 1.33s）

---

### [x] Checkpoint D3 — 多源只读信号采集器与 4 维选题评分否决器
- **目标**：装好端侧三平台只读巡检 + 安全 RSS/热榜采集器，以及 `< 7.0` 分硬性否决的 `ScorerAgent` 与只读潜客线索库。
- **产出/修改文件**：
  1. 新建 `backend/app/social_ops/collector.py`（`MultiSourceCollector`）：
     - 采集前强制校验：`AccountCircuitBreaker` 健康度、`TimeSlotMutexScheduler` 时间片与暂停态、`RateLimitAndQuietPolicy` 夜间静默与日采集配额；
     - 端侧只读采集：抓取当前屏幕（及可选 `scroll_pages <= 3` 轻微只读上滑提取评论区，绝不触发点赞/发评），若识别到滑块验证码或平台风控警告立即自动触发 `CAPTCHA_OR_WARNING` 熔断；
     - 外部源采集：内置防 SSRF 安全校验的 RSS 2.0 / Atom XML 解析器与热榜/手动种子汇聚；
     - 所有原始信号与提取的潜客求购线索持久化至账号沙箱 `sources/`，每步写入 `AttributionAuditLedger`。
  2. 新建 `backend/app/social_ops/scorer.py`（`ScorerAgent`）：
     - 注入第一层 `AccountConstitution` 只读约束；
     - 4 维评分（人设匹配度 30%、争议安全性 25%、时效窗口 20%、商业相关性 25%）；命中绝对禁忌、竞品黑名单或高危争议话题触发**反向一票否决**（`total_score <= 3.2`）；
     - `< 7.0` 分直接否决（`vetoed`）并透明记录否决原因，`>= 7.0` 分进入 `queued_for_gate` 并智能生成建议切入角度。
  3. 新建单元测试 `backend/tests/test_social_collector_scorer.py`（11/11 全绿）。
- **验收通过记录**：
  - `backend\.venv\Scripts\ruff.exe check backend`（0 错误，全绿）
  - `backend\.venv\Scripts\pytest.exe backend/tests/test_social_collector_scorer.py`（11 passed in 0.67s）

---

### [x] Checkpoint D4 — 晨间选题闸门、飞书/钉钉/Telegram 通知适配器与 REST API
- **目标**：打通「人机协同决策点 #1」：生成每日 Top 2~3 高分选题简报，同步推送工作台与飞书/钉钉/Telegram，并支持 `1 / 2 / 跳过` 确认闭环。
- **产出/修改文件**：
  1. 新建 `backend/app/social_ops/notifiers.py`（`SocialNotifierHub`）：
     - 支持飞书自定义机器人 Webhook（含签名校验）、钉钉自定义机器人 Webhook（含 HMAC-SHA256 timestamp 加签）、Telegram Bot `sendMessage`；
     - 本地持久化配置 `backend/data/social_notifiers.json`（对密钥/Token 自动脱敏），未启用时优雅软降级为本地工作台通知；
     - 格式化生成晨间选题 Top 3 推荐卡片。
  2. 新建 `backend/app/social_ops/morning_gate.py`（`MorningSelectionGate`）：
     - 为指定账号从 `queued_for_gate` 高分信号中按总分排序选取 Top 3 生成 `MorningGateBatch`（编号 `#1`, `#2`, `#3`），并推送通知；
     - `apply_decision(batch_id, req)`：解析 `"1"`, `"2"`, `"1,2"`, `"放行1"`, `"跳过"` 等指令，更新信号状态为 `approved_for_production` 或 `skipped`，全程写入 `AttributionAuditLedger`。
  3. 扩展 `backend/app/api/social_ops.py`：挂载 OCR 状态与测速、RSS 源管理、多源感知采集评分、信号/潜客查询、7日指标体检与熔断联动、晨间批次推送/放行决策、IM 通知配置/连通性测试等 13 个接口。
  4. 新建接口测试 `backend/tests/test_social_perception_api.py`（7/7 全绿）。
- **验收通过记录**：
  - `backend\.venv\Scripts\ruff.exe check backend`（0 错误，全绿）
  - `backend\.venv\Scripts\pytest.exe backend/tests/test_social_perception_api.py`（7 passed in 2.03s）
  - Phase D 全量测试套件（`test_ocr_accelerator.py` + `test_social_collector_scorer.py` + `test_social_perception_api.py`）**32/32 全部通过**。

---

### [x] Checkpoint D5 — 前端感知 API 封装与「OCR 测速 & IM/RSS 配置面板」 (已完成并通过编译验收)
- **目标**：打通前端 Phase D 类型化 API 客户端，并在「配置与日志」页提供 RapidOCR 实机测速、RSS 源与飞书/钉钉/Telegram 通道配置。
- **产出/修改文件**：
  1. 扩展 `desktop/frontend/src/lib/api.ts`：封装 Phase D 全部 14 个强类型 REST 函数。
  2. 新建 `desktop/frontend/src/components/PerceptionAndChannelConfigPanel.tsx`：
     - RapidOCR-ONNX 引擎状态（CPU/CUDA Provider 准确回退识别）与真机一键截屏基准测速展示（耗时 ms、识别行数、博文摘要与置信度）；
     - 飞书 / 钉钉 / Telegram 通知通道开关、加签秘钥/Token 配置与测试发送功能；
     - 外部安全 RSS / 公开热点订阅源列表管理与 CRUD。
- **验收结果**：
  - `desktop/frontend/src/lib/api.ts` 与 `PerceptionAndChannelConfigPanel.tsx` 完成实现并挂载。
  - `npm --prefix desktop/frontend run build` 成功通过，0 错误 0 警告。

---

### [x] Checkpoint D6 — 工作台「晨间高分选题放行箱 + 潜客线索库」升级与全链路验收 (已完成并全量回归)
- **目标**：在 `SocialWorkbenchPanel.tsx` 完整激活第二层只读感知与晨间闸门交互，完成全量回归测试、生产构建与真机闭环验证。
- **产出/修改文件**：
  1. 升级 `desktop/frontend/src/components/SocialWorkbenchPanel.tsx`：
     - 激活「① 晨间高分选题放行箱（人机闸门 #1）」：一键触发「只读读屏 + 多源采集评分」、生成并推送晨间 Top 3 简报、支持按钮一键拍板（`放行 #1` / `放行 #2` / `全部跳过`）及快捷回复输入框（输入 `1` / `2` / `跳过` 回车即放行）；
     - 展示 4 维评分明细与 `< 7.0` 已否决信号折叠抽屉（透明展示否决原因与安全红线）；
     - 新增「只读潜客求购线索库（带 CSV 导出）」与「自身作品近 7 日指标跌幅体检与熔断测试」功能。
  2. 修改 `desktop/frontend/src/App.tsx`：在 `logs` 标签页挂载 `PerceptionAndChannelConfigPanel`。
- **全链路验收结果**：
  - `backend\.venv\Scripts\ruff.exe check backend` 0 警告 0 错误；
  - `backend\.venv\Scripts\pytest.exe backend/tests/test_ocr_accelerator.py backend/tests/test_social_collector_scorer.py backend/tests/test_social_perception_api.py` 32/32 测试全绿通过（耗时 2.17s）；
  - `npm --prefix desktop/frontend run build` 成功生成生产级产物；
  - 真机 `Redmi_K30_Pro` (`192.168.31.178:5555`) OCR 实机测速约 717ms，全链路闭环就绪。
