# 项目实时状态与多窗口交接看板（STATE.md）

> **项目名称**：**Xore**（AI Phone Controller）
> **最后更新时间**：2026-12-07
> **当前阶段**：Phase 1 完成 → 即将进入 **Phase 2（桌面壳与 Scrcpy 实时投屏）**

---

## 1. 环境与基础设施状态
- **项目名称**：`Xore`
- **GitHub MCP**：已连接（注：当前 PAT 无创建仓库权限，需手动在 GitHub 创建空仓库 `Xore` 后执行 `git remote add origin <url> && git push -u origin main`）。
- **Gitee MCP**：已连接并已创建私有仓库 `https://gitee.com/immorlizee/Xore.git`（已绑定为 `gitee` 远程）。
- **固定开发真机**：`c4afe37a`（`Redmi_K30_Pro` / `lmi`，Android 11，分辨率 `1080x2400`），ADB 连接正常，后端实机测试已通过。
- **定时同步任务**：已配置每小时自动执行 `scripts/sync-github.ps1` 同步至 GitHub（绑定 `origin` 后生效；Gitee 仅重大变更手动执行 `scripts/backup-gitee.ps1`）。
- **Python 后端环境**：`backend/.venv`（Python 3.12.10）已就绪，FastAPI / Pydantic / Ruff / Pytest 已安装且校验全绿。

---

## 2. 已完成里程碑
- [x] **Phase 0**：验证 GitHub / Gitee MCP、真机 ADB 连接、完成技术选型与团队规范（`AGENTS.md`、`.agents/ROLES.md`）
- [x] **Phase 1 - Git 初始化与 Gitee 建仓**：创建 `.gitignore`，初始化本地 `main` 分支，创建并绑定 Gitee 仓库 `immorlizee/Xore`
- [x] **Phase 1 - 核心 Schema 与引擎抽象**：定义 `DeviceInfo`、`PortalStatus`、`ScrcpyConfig`、`ActionEvent`、`TaskRequest` 与 `ControlEngine` 接口及 `MobilerunEngine` 骨架
- [x] **Phase 1 - FastAPI 后端与 ADB 发现**：实现 `/api/v1/health`、`/api/v1/devices`、`/api/v1/devices/{serial}`、`/api/v1/devices/{serial}/portal`
- [x] **Phase 1 - 真机验证与代码质量门禁**：`ruff check .` 0 错误，`pytest` 3/3 通过，真机 `c4afe37a` 实测识别成功

---

## 3. 下一步待办（Phase 2 入口 — 新窗口直接从此处开始）
> **顺序说明**：用户确认先进入 **Phase 2** 完成桌面壳与 Scrcpy 投屏稳定后，再在真机 `c4afe37a` 上安装 Mobilerun Portal App 进行端到端真机 AI 测试。

1. **[frontend-dev]** 初始化 `desktop/`（Electron Egg + React + TypeScript + Tailwind CSS + shadcn/ui），按 `docs/TECH_STACK_AND_DEV_PLAN.md` 第 3 节落地浅色现代桌面工具风主界面骨架（顶部双栏 + 左侧三卡片控制栏 + 右侧 4 列多机位网格投屏区）。
2. **[frontend-dev + backend-dev]** Electron 主进程自动拉起/托管 `backend/` Python FastAPI 子进程，并与前端联调设备列表（`/api/v1/devices`）与健康检查（`/api/v1/health`）。
3. **[frontend-dev]** 集成 **Scrcpy** 实时投屏到右侧主投屏区，验证 `c4afe37a` 画面流畅稳定。
4. **[frontend-dev]** 实现独立透明 **Canvas/SVG 叠加层**，订阅后端 WebSocket 动作事件流（`ActionEvent`）渲染点击波纹、控件高亮框与滑动轨迹。
5. **[device-qa]**（待投屏稳定后）在真机 `c4afe37a` 上安装 Mobilerun/DroidRun Portal App 并配置 MIUI 无障碍与后台保活，复测 `/api/v1/devices/c4afe37a/portal`。

---

## 4. 已知注意事项 / 约束
- Windows PowerShell 5.1 中禁止使用 `adb exec-out ... > file.png` 重定向二进制文件，必须先存 `/sdcard/` 再 `adb pull`。
- V1 阶段严禁并行运行 Mobilerun + UI-TARS 投票；仅使用 Mobilerun，UI-TARS 留作 V2 串行兜底。
