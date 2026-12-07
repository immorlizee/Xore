# 项目实时状态与多窗口交接看板（STATE.md）

> **项目名称**：**Xore**（AI Phone Controller）
> **最后更新时间**：2026-12-07
> **当前阶段**：**Phase 4（V2 扩展）全面完成** → 四大模块（Action Memory + UI-TARS 串行兜底 + iOS 评估与桥接预留 + Browser-only 直连模式）及独立代码审查修复闭环全绿

---

## 1. 环境与基础设施状态
- **项目名称**：`Xore`
- **GitHub MCP**：已连接，本地已绑定 `origin` → `https://github.com/immorlizee/Xore.git` 并合入远端 `LICENSE`（首次需在用户交互终端执行一次 `git push -u origin main` 完成 Windows Git 凭据管理器浏览器授权，随后每小时定时同步脚本自动生效）。
- **Gitee MCP**：已连接并已创建私有仓库 `https://gitee.com/immorlizee/Xore.git`（已绑定为 `gitee` 远程；仅重大里程碑手动运行 `scripts/backup-gitee.ps1`）。
- **固定开发真机**：`c4afe37a`（`Redmi_K30_Pro` / `lmi`，Android 11，分辨率 `1080x2400`），ADB 在线、前台包名实时提取（`get_foreground_package`）及 `com.mobilerun.portal` 无障碍状态实测全绿（`installed=True, accessibility_enabled=True, running=True`）。
- **Python 后端环境**：`backend/.venv`（Python 3.12.10）已就绪，`ruff check backend` 0 错误，`pytest backend/tests` **24/24** 全部通过。
- **前端与桌面端环境**：`desktop/frontend` 执行 `tsc -b && vite build` 0 错误通过，已产出 `desktop/frontend/dist` 供 Electron 与 FastAPI Browser-only 模式双栖复用。

---

## 2. 已完成里程碑
- [x] **Phase 0**：验证 GitHub / Gitee MCP、真机 ADB 连接、完成技术选型与团队规范（`AGENTS.md`、`.agents/ROLES.md`）
- [x] **Phase 1**：Git 初始化与 Gitee 建仓、核心 Schema 与引擎抽象、FastAPI 后端与 ADB 发现、真机验证与门禁通过
- [x] **Phase 2**：Electron 桌面壳与 React/Tailwind 主界面、Python 后端子进程托管、实时投屏（`WS /api/v1/ws/screen/{serial}`）与透明叠加层（`WS /api/v1/ws/actions/{serial}`）
- [x] **Phase 3**：Mobilerun 引擎真实执行与事件流映射、`TaskManager` 急停与人工提示（`HINT`）注入、前端任务控制联调及 `electron-builder` NSIS 打包配置
- [x] **Phase 4.1 - Action Memory 操作记忆沉淀与检索**：实现基于 SQLite WAL（连接句柄自动关闭）的 `ActionMemoryStore`（`backend/app/services/memory_store.py`），支持中文字符 2-gram 离线相似度检索、`(app_package, instruction)` 经验与人工纠偏提示（`HINT`）沉淀注入，以及 `/api/v1/memories` 管理接口
- [x] **Phase 4.2 - UI-TARS 串行兜底引擎**：实现 `UITarsEngine`（OpenAI Vision 兼容协议、支持二元组/四元组坐标框与多尺度归一化换算、POSIX 安全转义 `adb input text`）及 `FallbackControlEngine`（支持 `auto` / `mobilerun` / `ui_tars`，严格仅在主引擎报错或异常且非急停时串行兜底，无中间态 `ERROR` 误导前端）
- [x] **Phase 4.3 - iOS 设备支持评估与桥接抽象**：新增 `DeviceBridge` 抽象基类、`DevicePlatform` (`android` / `ios`)、`IOSDeviceBridge`（`XORE_IOS_WDA_URL` 探针与桥接预留），并输出深度评估文档 `docs/IOS_SUPPORT_EVALUATION.md`
- [x] **Phase 4.4 - Browser-only 浏览器直连模式与前端升级**：FastAPI `main.py` 原生安全托管 `desktop/frontend/dist`（防 `/api/*` 遮蔽与防路径穿越），提供 `scripts/start-browser-mode.ps1` 一键启动脚本；前端新增 `AgentMemoryPanel`、`TaskHistoryPanel`、引擎模式切换、记忆开关与浏览器直连模式顶栏自适应

---

## 3. 下一步可选待办（发布与运维）
1. **[devops-sync]** 如需产出 Windows 独立 `.exe` 安装包，在 `desktop/` 执行 `npm run dist:win`；由于本次完成了整个 Phase 4 重大架构演进，可按需手动运行 `scripts/backup-gitee.ps1` 同步备份至 Gitee。
2. **[用户配置]** 在 `backend/.env` 中填入真实 LLM 密钥（`XORE_LLM_*`）及按需配置 `XORE_UITARS_API_BASE` 后，在实机 `c4afe37a` 上体验操作记忆自动沉淀与复用。
3. **[V2.1 远期备忘]** 待具备已签名 WebDriverAgent `.ipa` 的测试 iPhone 真机后，按 `docs/IOS_SUPPORT_EVALUATION.md` 第 3 节清单挂载 `XORE_IOS_WDA_URL`。

---

## 4. 已知注意事项 / 约束
- Windows PowerShell 5.1 中禁止使用 `adb exec-out ... > file.png` 重定向二进制文件，内存截图统一走 `ADBManager.capture_screenshot_png`，落盘走 `/sdcard/` + `adb pull`。
- 严禁并行运行 Mobilerun + UI-TARS 投票；`auto` 模式下 UI-TARS 仅作为串行失败兜底。
