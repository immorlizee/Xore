# 项目实时状态与多窗口交接看板（STATE.md）

> **项目名称**：**Xore**（AI Phone Controller）
> **最后更新时间**：2026-12-07
> **当前阶段**：**Phase B（DD-Remote 虚拟屏协议桥接 1A + 2B）已完成** → 统一 `TransportAdapter`（纯 Python 实现 DD-Remote 虚拟屏协议 + 无线 ADB `displayId` 协同，Android 13+ / 无线锁屏启用独立虚拟屏，低版本如 Android 11 `c4afe37a` 自动回退 Scrcpy/ADB 通道，兼容透明 Canvas/SVG 高亮层）与真机验证全绿（下一步：**Phase C — RapidOCR 加速层 4A**）

---

## 1. 环境与基础设施状态
- **项目名称**：`Xore`
- **GitHub MCP**：已连接，本地已绑定 `origin` → `https://github.com/immorlizee/Xore.git` 并合入远端 `LICENSE`（首次需在用户交互终端执行一次 `git push -u origin main` 完成 Windows Git 凭据管理器浏览器授权，随后每小时定时同步脚本自动生效）。
- **Gitee MCP**：已连接并已创建私有仓库 `https://gitee.com/immorlizee/Xore.git`（已绑定为 `gitee` 远程；仅重大里程碑手动运行 `scripts/backup-gitee.ps1`）。
- **固定开发真机**：`c4afe37a`（`Redmi_K30_Pro` / `lmi`，Android 11，分辨率 `1080x2400`，实测局域网 Wi-Fi `192.168.31.178` 自动识别），ADB 在线、前台包名实时提取（`get_foreground_package`）及 `com.mobilerun.portal` 无障碍状态实测全绿（`installed=True, accessibility_enabled=True, running=True`）。
- **本机 Tailscale 环境**：检测到 Windows 客户端 `C:\Program Files\Tailscale\tailscale.exe`（`v1.94.2`），未登录/启动中（`NoState`）状态下实测自动软降级（`degraded=True`），零阻塞 USB 与局域网无线 ADB。
- **Python 后端环境**：`backend/.venv`（Python 3.12.10）已就绪，`ruff check backend` 0 错误，`pytest backend/tests` **36/36** 全部通过。
- **前端与桌面端环境**：`desktop/frontend` 执行 `tsc -b && vite build` 0 错误通过，已更新 `desktop/frontend/dist` 供 Electron 与 FastAPI Browser-only 模式双栖复用。

---

## 2. 已完成里程碑
- [x] **Phase 0 ~ Phase 3**：基础架构、FastAPI + ADB + Portal 保活、Electron + React 4 列多机位投屏与透明叠加层、Mobilerun 任务控制与急停/人工提示注入、NSIS 打包配置
- [x] **Phase 4（V2 基础扩展）**：`ActionMemoryStore` 操作记忆沉淀检索、`UITarsEngine` + `FallbackControlEngine` 串行兜底、`DeviceBridge` / iOS 评估预留、FastAPI Browser-only 直连模式
- [x] **Phase A - 组网与无线 ADB（1A / 2B / 3A 底座）**：
  - 后端新增 `TailscaleConfig`（默认 `enabled=True, prefer_lan_direct=True, adb_over_tailscale=True, auth_mode="system_cli"`，持久化至 `backend/data/network_config.json`）与 `TailscaleManager`（纯 Python 调用系统 CLI、支持同局域网优先直连推荐与未登录/未安装无阻塞软降级）。
  - 扩展 `ADBManager` 支持 `DeviceConnectionType`（`usb` / `lan_wireless` / `tailscale_wireless`）识别、设备 `wlan0` IP 自动探测、mDNS 无线调试服务扫描、Android 11+ 配对码配对（`pair`）、无线直连/断开（`connect`/`disconnect`）及 USB 一键转无线 TCP/IP（`tcpip`），内置防参数注入校验。
  - 新增 REST 接口：`/api/v1/network/tailscale`、`/api/v1/network/tailscale/config`、`/api/v1/devices/wireless/{discover,pair,connect,disconnect}`、`/api/v1/devices/{serial}/tcpip`。
  - 前端新增 `NetworkConfigPanel`（集成于「配置与日志」页）、顶栏 Tailscale 软降级状态胶囊与左侧设备卡片快捷无线连接 / USB 一键转无线按钮。
- [x] **Phase B - DD-Remote 虚拟屏协议桥接（1A + 2B 双通道传输）**：
  - 新增数据契约 `backend/app/schemas/transport.py` 与 `desktop/frontend/src/types/api.ts`（`TransportChannel`、`VirtualDisplayInfo`、`DeviceTransportStatus`、配对/解锁/虚拟屏应用投送请求响应模型，敏感令牌自动脱敏）。
  - 纯 Python 实现 DD-Remote 客户端协议 `backend/app/devices/dd_remote_protocol.py`（零 Go 二进制依赖）：支持自签名 X.509 DER `SubjectPublicKeyInfo` (SPKI) SHA-256 指纹提取与防中间人固定、6 位配对码配对（`POST /api/pair`）、访问密码解锁（`POST /api/unlock` → `X-DD-Unlock`）、虚拟屏状态/画面帧（`GET /api/status`、`GET /api/frame`、`/ws` `0x01` JPEG / `0x02` H.264 帧包解析）及虚拟屏触控/按键/文本/启动指令（`/api/{tap,swipe,key,text,launch}`）。
  - 扩展 `ADBManager` 支持 `get_sdk_int`、`is_screen_locked`、`list_virtual_displays`（解析 `dumpsys display`）、`ensure_port_forward`（免暴露局域网直通 `127.0.0.1:47820`）及带 `-d <displayId>` / `--display <displayId>` 的截图、触控与启动指令。
  - 构建统一 `TransportAdapter`（`DDRemoteVirtualTransport` + `ScrcpyAdbTransport`）与 `TransportManager`，完整接入 `/api/v1/ws/screen/{serial}` 实时流、`UITarsEngine` 视觉推理与新增 REST 接口 `/api/v1/devices/{serial}/transport`、`/transport/config`、`/transport/ddremote/{pair,unlock}`、`/transport/launch`。
  - 前端新增 `VirtualDisplayPanel`（集成于「配置与日志」页）、左侧边栏双通道快捷切换、`DeviceScreenCard` 虚拟屏 `#displayId` / `Scrcpy` 徽章，以及 `ActionOverlay` 动态虚拟屏分辨率对齐；真机 `c4afe37a`（Android 11, SDK 30）实测自动无感回退 `scrcpy_adb` 且画面流与叠加层全绿。

---

## 3. 下一步待办（新版本演进路线）
1. **[Phase C - RapidOCR 加速层（4A）]**：在 `backend/app/engines/` 新增 `ocr_accelerator.py`（RapidOCR-ONNX），接入「无障碍树 → 轻量 OCR 直击/上下文注入 → VLM 视觉兜底」三级识别漏斗，并在真机 `c4afe37a` 上完成耗时与准确率基准验证。
2. **[运维同步]** 完成本机 GitHub / Gitee 凭据推送确认；重大阶段变更后可按需手动运行 `scripts/backup-gitee.ps1`。

---

## 4. 已知注意事项 / 约束
- Windows PowerShell 5.1 中禁止使用 `adb exec-out ... > file.png` 重定向二进制文件，内存截图统一走 `ADBManager.capture_screenshot_png`，落盘走 `/sdcard/` + `adb pull`。
- 严禁并行运行 Mobilerun + UI-TARS 投票；`auto` 模式下 UI-TARS 仅作为串行失败兜底。
