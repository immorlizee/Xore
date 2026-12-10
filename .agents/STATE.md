# 项目实时状态与多窗口交接看板（STATE.md）

> **项目名称**：**Xore**（AI Phone Controller & Supervisory Social Ops System）
> **最后更新时间**：2026-12-10
> **当前阶段**：**V3 五层监督式社媒自主运维架构规划已定稿立项**（见 `docs/V3_SUPERVISORY_SOCIAL_OPS_PLAN.md`），前置 Phase B 双通道传输已全绿 → 下一步进入 **Phase C（M1 治理底座：第一层账号宪法 + 第五层归属审计账本与人工复位熔断器 + 账号/设备解耦单机错峰排班 + Electron 系统托盘常驻与双模切换工作台）**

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
- [x] **V3 架构立项 - 五层监督式社媒自主运维系统定稿（`docs/V3_SUPERVISORY_SOCIAL_OPS_PLAN.md`）**：
  - 明确三大主力平台（**小红书、抖音、闲鱼**）与双变现引擎（内容涨粉/带货 + 评论区/私信挖线索获客）。
  - 确立 Electron 系统托盘后台常驻 + `SocialAccount ⇄ Device` 解耦拓扑（前期 1 台设备通过 `TimeSlotMutex` 分时错峰运维多平台，后期零迁移升级为多机 1 机 1 号专机专用）。
  - 确立五层监督式闭环架构与重排后的 **Phase C (M1) ~ Phase F (M4)** 四阶段实施路线，并锁定核心开源与工程选型：**账号级文件工作区沙箱（后台禁任意动态 `exec`）**、**LLM Wiki 本地 Markdown 知识库（`facts/` 只读与 `insights/` 分离 + `SQLite FTS5`）**、**`ElizaOS Characterfile`（兼容 `Character Card V2`）人格标准**、**`Mem0` 本地嵌入式记忆中枢**，以及**三通道外部辅助工具桥接层（MCP Client 扩展槽 + 剪映/海报渲染桌面适配器 + 手机工具 App 串联协议）**。

---

## 3. 下一步待办（新版本演进路线）
1. **[Phase C（M1）— 治理底座：账号宪法、工作区沙箱、归属账本、熔断器与托盘常驻]**（当前首要待办）：
   - 后端建立 `SocialAccount` 与 `Device` 解耦模型、账号级文件工作区沙箱（后台禁任意动态代码执行）及单机多平台 `TimeSlotMutex` 错峰排班器；
   - 实现第一层 `AccountConstitution` + `ElizaOS Characterfile` 人格底座、频控配额、夜间静默与随机抖动规则引擎，并预留 `MemoryHub` 与 `ExternalToolingBridge` 接口契约；
   - 实现第五层 `AttributionAuditLedger`（全链路动作归属账本）与 `AccountCircuitBreaker`（连败 2 次/验证码警告/7 日数据跌 >40% 自动熔断，仅限人工确认复位）；
   - Electron 接入系统托盘常驻后台；前端升级工作台骨架（账号矩阵、归属审计表、`[人工审批] ⇄ [受控自动]` 丝滑模式切换开关与熔断复位面板）。
2. **[Phase D（M2）— 只读感知闭环：RapidOCR 加速、多源采集与选题评分闸门]**：
   - 在 `backend/app/engines/ocr_accelerator.py` 集成 RapidOCR-ONNX（4A 三级识别漏斗），支持毫秒级识字、博文总结、评论滚动去重提取与自身作品 7 日指标读取，在真机 `c4afe37a` 完成基准验证；
   - 实现三平台端侧只读采集 + RSS/热榜汇聚、4 维 `ScorerAgent`（`< 7.0` 分否决）与晨间选题放行闸门（工作台 + 飞书/钉钉/Telegram 快捷回复 `1/2/跳过`）。
3. **[Phase E（M3）— 生产与质检车间：LLM Wiki 知识库、Mem0 记忆与独立质检打回]**：
   - 落地 LLM Wiki 本地双链 Markdown 知识库（`facts/` 只读商品事实清单 + `insights/` 演进页 + `SQLite FTS5`）与开源 `Mem0` 本地嵌入式记忆中枢；
   - 实现三平台多版本创作 Agent、外部辅助工具桥接底座（MCP Client 扩展槽 + HTML 小红书卡片渲染器 + 剪映/手机工具 App 串联预留）及独立 `QAGatekeeperAgent` 预检打回机制。
4. **[Phase F（M4）— 受控执行与进化飞轮：分级发布、评论分流与周度复盘]**：
   - 官方 API 优先 / 真机草稿预填与人工一键发布（重试 `≤ 2`）、评论/闲鱼咨询意图三分类路由（标准化轮换回复 vs 投诉售后永久锁人工 vs 外部只读挖线索）及周度人工复盘一键反写闭环。
5. **[运维同步]** 完成本机 GitHub / Gitee 凭据推送确认；重大架构立项或里程碑完成后可按需手动运行 `scripts/backup-gitee.ps1`。

---

## 4. 已知注意事项 / 约束
- Windows PowerShell 5.1 中禁止使用 `adb exec-out ... > file.png` 重定向二进制文件，内存截图统一走 `ADBManager.capture_screenshot_png`，落盘走 `/sdcard/` + `adb pull`。
- 严禁并行运行 Mobilerun + UI-TARS 投票；`auto` 模式下 UI-TARS 仅作为串行失败兜底。
- 严禁绕过 `AccountConstitution`（账号宪法）与 `AttributionAuditLedger`（动作归属账本）执行无归属动作；质疑/投诉/售后类评论永久锁死人工接管；异常熔断触发后必须经人工确认方可复位。
