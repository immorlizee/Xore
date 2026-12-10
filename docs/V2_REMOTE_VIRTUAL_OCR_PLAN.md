# Xore 新版本架构评估与演进方案（DD-Remote 虚拟屏 + 无线 ADB + Tailscale + 轻量 OCR 加速层）

> **文档状态**：已定稿（用户决策：**1A / 2B / 3A / 4A**）  
> **前置基线**：现有 `main` 分支已完成 Electron + React 4 列网格 UI、Python FastAPI 后端、ActionMemoryStore、Mobilerun + UI-TARS 串行兜底等基础能力。

---

## 1. 新需求核心目标与可行性评估

| 模块 | 核心目标 | 可行性 | 技术评估与建议 |
| --- | --- | --- | --- |
| **DD-Remote 虚拟屏兼容 + 无线 ADB** | 兼容 DD-Remote 的独立虚拟屏幕画面与触控/按键输入，同时接入无线 ADB，实现“脱离 USB 线 + 锁屏后台运行 + AI 操控” | **高（需协议桥接）** | DD-Remote 负责虚拟屏创建、硬编视频流与输入注入；无线 ADB 负责设备生命周期、App 启动到指定 `displayId` 及无障碍树/Shell 能力。两者通过统一 `DeviceTransport` 抽象层协同。 |
| **Tailscale 本地虚拟组网（默认开启）** | 在配置项中内置 Tailscale 组网参数并**默认开启**，使无线 ADB 与虚拟屏在局域网/跨网下均可直连 | **高** | 通过 Tailscale 分配的 `100.x.y.z` 虚拟局域网 IP，无线 ADB（`adb connect 100.x.y.z:5555`）与 DD-Remote 均可免自建服务器直连；同 Wi-Fi 时优先局域网直连。 |
| **轻量快捷 OCR 屏幕解析加速层** | 在 AI 决策前增加轻量 OCR 层，快速提取屏幕文字与坐标，提升操作速度、降低 VLM Token 消耗 | **极高（强烈推荐）** | 推荐使用 **RapidOCR (ONNX Runtime)**：纯 CPU 推理约 50~150ms、无需 GPU/CUDA、打包体积小（~30MB），非常适合 Windows 独立安装包。 |

---

## 2. 目标架构（三级识别漏斗 + 双通道传输）

```text
[Electron + React 多机位 UI]
   │  (画面显示 + AI 操作高亮叠加层 + Tailscale/OCR 配置面板)
   ▼
[Python FastAPI 核心控制层]
   ├── 1. 识别与决策漏斗（效率优先）
   │      Layer 1: 无障碍树 (Portal / uiautomator) ── 精准、零视觉开销
   │      Layer 2: 轻量 OCR 加速层 (RapidOCR-ONNX) ── 毫秒级文字+坐标定位，支持关键词直击/文本化上下文
   │      Layer 3: VLM 视觉兜底 (Mobilerun Vision / UI-TARS) ── 复杂图标、非文字场景
   │
   ├── 2. 统一设备传输层 (DeviceTransport)
   │      ├── 无线/USB ADB 通道 (adb connect over LAN / Tailscale IP)
   │      └── 画面与输入通道 (DD-Remote 虚拟屏协议 / Scrcpy)
   │
   └── 3. 组网配置层 (Tailscale，默认开启)
          ├── enabled: true (默认)
          ├── prefer_lan_direct: true (同局域网优先直连)
          ├── adb_over_tailscale: true (允许通过 Tailscale IP 连接无线 ADB)
          └── auth_mode: "system_cli" | "embedded_tsnet"
```

---

## 3. 与现有项目的冲突点（请决策选择）

以下 4 处与现有 `AGENTS.md` / V1 约束存在直接冲突，**需要你确认后再修改代码与 `AGENTS.md`**：

### 冲突 1：主投屏与输入通道定位（Scrcpy vs DD-Remote）
- **现状**：现有架构以 `Scrcpy` 为主投屏通道，依赖 USB/无线 ADB。
- **冲突**：`DD-Remote` 要求手机系统 **Android 13+**，且使用独立虚拟屏；老旧测试机（< Android 13）无法使用 DD-Remote。
- **请选择**：
  - **方案 1A（推荐）**：**双通道并存**。抽象统一 `TransportAdapter`——Android 13+ / 无线锁屏场景用 DD-Remote 虚拟屏；低版本或直连场景自动回退 Scrcpy。
  - **方案 1B**：全面切换为 DD-Remote 虚拟屏作为唯一通道，放弃 Scrcpy（要求所有设备 ≥ Android 13）。

### 冲突 2：DD-Remote 协议的工程集成方式（Go 子进程 vs Python 重写）
- **现状**：`AGENTS.md` 规定 V1 仅使用 Electron + Python，暂不引入 Go。
- **冲突**：`DD-Remote` 控制端核心（`controller/core/`）由 **Go** 编写（内含 WebRTC 与 `tsnet`）。
- **请选择**：
  - **方案 2A（推荐）**：**Go 轻量 Sidecar 子进程**。编译/复用 DD-Remote 的 Go 核心为独立可执行文件，通过本地 WebSocket/HTTP 向 Electron 和 Python 暴露虚拟屏帧与输入注入接口（最稳、免重复造轮子）。
  - **方案 2B**：在 Python 侧自行重写 DD-Remote 客户端协议（无 Go 依赖，但 WebRTC/tsnet 维护成本高、工期拉长）。

### 冲突 3：Tailscale 默认开启时的启动降级策略
- **现状**：此前无组网强依赖，打开软件即可直接扫描 USB 设备。
- **冲突**：若默认开启 Tailscale，用户首次打开软件尚未登录 Tailscale 账号时，可能阻塞设备发现。
- **请选择**：
  - **方案 3A（推荐）**：**默认开启 + 软降级**。配置项 `tailscale.enabled = true`，启动时自动检测 Tailscale 节点；未登录/未就绪时在 UI 提示引导，同时不阻塞局域网无线 ADB 与 USB 设备使用。
  - **方案 3B**：强制要求 Tailscale 就绪后才启用远程设备模块。

### 冲突 4：轻量 OCR 加速层的介入方式
- **现状**：现有引擎为 Mobilerun（无障碍树 + 视觉）+ UI-TARS 串行兜底。
- **请选择**：
  - **方案 4A（推荐）**：**RapidOCR (ONNX) 混合加速**——既支持「按文字目标直接定位点击（跳过 LLM/VLM）」，也支持把 OCR 文字+坐标列表注入 LLM 上下文以替代高耗时 VLM 截图推理。
  - **方案 4B**：仅作为“纯文本坐标提取器”喂给大模型，不自动跳过大模型直接点击（更保守、可控性更高）。

---

## 4. 下一步实施路线（待确认上述 4 项后执行）
1. **解决 GitHub / Gitee 远端同步问题**：完成本机凭据配置，将本地已有 `main` 分支完整推送至 `origin` (GitHub) 与 `gitee` (Gitee)，并验证 `sync-github.ps1` 自动同步正常。
2. **更新 `AGENTS.md` 与 `.agents/STATE.md`**：将确认后的新架构边界写入团队总控规范。
3. **Phase A（组网与无线 ADB）**：在 `backend/` 增加 `TailscaleConfig`（默认开启）与无线 ADB 发现/配对/连接管理，前端增加对应配置项。
4. **Phase B（DD-Remote 虚拟屏协议桥接）**：接入虚拟屏画面流、输入注入与 `displayId` 绑定，兼容现有 Canvas 高亮叠加层。
5. **Phase C（RapidOCR 加速层）**：在 `backend/app/engines/` 新增 `ocr_accelerator.py`，接入识别漏斗并在实机 `c4afe37a` 上做耗时与准确率基准测试。
   > **演进路线重排注记（2026-12-10）**：随 `docs/V3_SUPERVISORY_SOCIAL_OPS_PLAN.md` 正式立项，为贯彻“先立宪法与熔断刹车，再开感知与执行”的监督式闭环原则，新 **Phase C（M1）** 优先交付第一层账号宪法、第五层归属审计熔断器与托盘常驻/单机错峰底座；本项 **RapidOCR 加速层** 已整合入新 **Phase D（M2：第二层只读感知、内容总结/评论提取与选题评分闸门）** 中一并交付。
