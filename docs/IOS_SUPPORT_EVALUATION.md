# Windows 环境下 iOS 设备支持可行性评估与演进路线（Phase 4 交付报告）

> **适用项目**：Xore（AI Phone Controller）
> **评估基线**：Windows 10/11 宿主机 + Python 3.12 FastAPI 后端 + Electron / 浏览器前端

---

## 1. 核心结论摘要

在 **Windows 宿主机** 上操控 iOS 真机（尤其是 **iOS 17 及以上版本**）与 Android ADB 存在本质差异：**苹果未开放类似 ADB 的免签名系统级无障碍与输入注入通道**。所有成熟的跨平台自动化方案均依赖在 iOS 真机上运行已签名的 **WebDriverAgent（WDA）** 测试守护进程。

| 评估维度 | Android (`ADB + Portal`) | iOS (`pymobiledevice3 + WDA`) | Windows 落地评级 |
| --- | --- | --- | --- |
| **驱动与发现** | 免驱/标准 USB 调试，单二进制 `adb.exe` | 需安装 Apple Mobile Device Service（iTunes 驱动） | 中等 |
| **iOS 17+ 通信隧道** | 原生支持 | 苹果引入 RemoteXPC / RSD 隧道，需 `pymobiledevice3` 以**管理员权限**建立虚拟网卡隧道 | 高门槛（需 UAC 提权） |
| **控制守护进程安装** | `adb install` 直接安装预编译 Portal APK | WDA `.ipa` **必须使用用户自己的 Apple ID / 开发者证书重签名**（免费个人证书每 7 天过期） | **最高瓶颈** |
| **画面实时投屏** | Scrcpy H.264 硬编码（延迟 35~70ms，30~60fps） | WDA 内置 MJPEG Server `:9100`（延迟 120~250ms，10~20fps）或 AirPlay 镜像接收 | 可用（MJPEG 最稳） |
| **AI 引擎适配度** | Mobilerun 原生支持（Portal 无障碍树） | WDA `/source` XML 树较慢（1~3s/次）；**UI-TARS 纯视觉 + WDA 坐标点击**反而更快 | 推荐视觉优先或混合 |

**架构决策**：
1. **不在 V1/Phase 4 默认依赖中捆绑 `pymobiledevice3` 或 `tidevice`**：避免在纯 Android 用户机器上触发 `tun/tap` 驱动与 OpenSSL 编译依赖问题。
2. **已完成代码级桥接预留**：新增 [base.py](file:///d:/workspace/Antigravity/backend/app/devices/base.py) (`DeviceBridge` 抽象基类)、`DevicePlatform` (`android` / `ios`) 及 [ios.py](file:///d:/workspace/Antigravity/backend/app/devices/ios.py) (`IOSDeviceBridge`)。只要用户在外部启动 WDA 端口转发并配置 `XORE_IOS_WDA_URL=http://127.0.0.1:8100`，即可直接打通截图与点击/滑动链路。

---

## 2. 技术链路深度对比

### 2.1 设备连接与端口转发层（`tidevice` vs `pymobiledevice3`）
- **`tidevice`（阿里开源）**：
  - 优点：纯 Python，无需 macOS，支持启动已签名的 WDA 与 MJPEG 转发。
  - 局限：**仅完整支持至 iOS 16**；iOS 17+ 因苹果重写 CoreDevice / RemoteXPC 协议，必须配合外部隧道。
- **`pymobiledevice3`（Doronz88 开源，当前社区事实标准）**：
  - 优点：完整支持 **iOS 17 / iOS 18** 的 `tunneld`（RemoteXPC QUIC/TCP 隧道）、`usbmux` 端口转发与开发者镜像挂载。
  - Windows 约束：启动 `python -m pymobiledevice3 remote tunneld` 时需要 Windows **Administrator 权限** 创建 Wintun 虚拟网络接口。

### 2.2 WebDriverAgent（WDA）签名与保活痛点
在无 macOS / Xcode 的纯 Windows 环境中，用户获取可用 WDA 有三条路径：
1. **付费 Apple Developer 企业/个人账号（\$99/年）**：使用跨平台签名工具（如 `isign` / 云构建 GitHub Actions Xcode Runner）一次性导出有效期 1 年的签名版 `WebDriverAgentRunner.ipa`，体验最接近生产可用。
2. **免费 Apple ID 侧载（AltServer / Sideloadly）**：Windows 可运行，但免费证书每 **7 天** 过期且最多同时激活 3 个 App ID，适合个人开发者体验，不适合商业多机群控。
3. **Mobilerun iOS Portal 路线**：Mobilerun 生态底层对 iOS 同样依赖 WDA 兼容端点（`IOSPortal`），因此统一的 `XORE_IOS_WDA_URL` 桥接层可同时服务于 Mobilerun 与 `UITarsEngine`。

### 2.3 投屏流方案对比
1. **WDA MJPEG Stream（端口 `9100`，推荐首选）**：
   - WDA 启动后自带 HTTP Multipart JPEG 流，FastAPI 可直接读取帧并复用现有的 `/api/v1/ws/screen/{serial}` WebSocket 推送给前端 `<canvas>` / `<img>`，前端 **零改动** 即可渲染投屏与 AI 点击波纹叠加层。
2. **AirPlay 屏幕镜像接收器（如 `UxPlay` Windows 移植版）**：
   - 帧率可达 60fps，但要求电脑与 iPhone 处于同一局域网、需 Bonjour 服务，且需要手动在手机控制中心点击「屏幕镜像」，自动化闭环不如 USB 转发 MJPEG 稳定。

---

## 3. V2.1 正式接入 iOS 真机时的标准实施清单

当具备测试 iPhone 真机与已签名 WDA `.ipa` 时，按以下 4 步即可激活完整 iOS 支持：

1. **可选依赖组**：在 `backend/pyproject.toml` 增加 `[project.optional-dependencies] ios = ["pymobiledevice3>=4.0.0"]`。
2. **隧道守护管理**：在 Electron 主进程增加按需提权启动 `pymobiledevice3 remote tunneld` 与 `usbmux forward 8100 8100` / `9100 9100`。
3. **聚合设备发现**：在 `routes.py` 的 `/api/v1/devices` 中合并 `adb_manager.list_devices()` 与 `ios_bridge.list_devices()`，前端根据 `device.platform === "ios"` 展示 iOS 徽章。
4. **视觉引擎复用**：为 `UITarsEngine` 注入 `DeviceBridge` 注册表（按 `serial` 路由至 `ADBManager` 或 `IOSDeviceBridge`），无需修改任何 VLM 提示词与坐标换算逻辑即可操控 iPhone。
