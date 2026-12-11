const { app, Menu, Notification, Tray, nativeImage } = require("electron");
const http = require("node:http");
const zlib = require("node:zlib");

function crc32(buf) {
  let c = 0xffffffff;
  for (let i = 0; i < buf.length; i += 1) {
    c ^= buf[i];
    for (let k = 0; k < 8; k += 1) {
      c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    }
  }
  return (c ^ 0xffffffff) >>> 0;
}

function pngChunk(type, data) {
  const typeBuf = Buffer.from(type, "ascii");
  const lenBuf = Buffer.alloc(4);
  lenBuf.writeUInt32BE(data.length, 0);
  const crcBuf = Buffer.alloc(4);
  crcBuf.writeUInt32BE(crc32(Buffer.concat([typeBuf, data])), 0);
  return Buffer.concat([lenBuf, typeBuf, data, crcBuf]);
}

/**
 * Generates an in-memory 16x16 RGBA PNG tray icon without external binary dependencies.
 */
function buildTrayIconImage(hasAlert = false, paused = false) {
  const width = 16;
  const height = 16;
  const rawRows = [];

  const baseColor = paused ? [100, 116, 139, 255] : [14, 165, 233, 255]; // slate-500 or sky-500
  const alertColor = [239, 68, 68, 255]; // red-500
  const white = [255, 255, 255, 255];

  for (let y = 0; y < height; y += 1) {
    const row = Buffer.alloc(1 + width * 4);
    row[0] = 0; // filter: None
    for (let x = 0; x < width; x += 1) {
      let rgba = [0, 0, 0, 0];
      const inBody = x >= 2 && x <= 13 && y >= 2 && y <= 13;
      if (inBody) {
        rgba = baseColor;
        // Draw crisp white 'X' mark inside
        if (x >= 5 && x <= 10 && y >= 5 && y <= 10 && (x === y || x + y === 15)) {
          rgba = white;
        }
      }
      // Draw top-right red alert dot if circuit breaker tripped
      if (hasAlert) {
        const dx = x - 12.5;
        const dy = y - 3.5;
        if (dx * dx + dy * dy <= 7.5) {
          rgba = alertColor;
        }
      }
      const offset = 1 + x * 4;
      row[offset] = rgba[0];
      row[offset + 1] = rgba[1];
      row[offset + 2] = rgba[2];
      row[offset + 3] = rgba[3];
    }
    rawRows.push(row);
  }

  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(width, 0);
  ihdr.writeUInt32BE(height, 4);
  ihdr[8] = 8; // bit depth
  ihdr[9] = 6; // RGBA
  ihdr[10] = 0;
  ihdr[11] = 0;
  ihdr[12] = 0;

  const compressed = zlib.deflateSync(Buffer.concat(rawRows));
  const signature = Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]);
  const pngBuffer = Buffer.concat([
    signature,
    pngChunk("IHDR", ihdr),
    pngChunk("IDAT", compressed),
    pngChunk("IEND", Buffer.alloc(0)),
  ]);
  return nativeImage.createFromBuffer(pngBuffer);
}

function postLocalBackend(baseUrl, apiPath) {
  return new Promise((resolve) => {
    try {
      const target = new URL(apiPath, baseUrl);
      const req = http.request(
        {
          hostname: target.hostname,
          port: target.port,
          path: target.pathname,
          method: "POST",
          timeout: 3000,
        },
        (res) => {
          res.resume();
          resolve(res.statusCode === 200);
        },
      );
      req.on("error", () => resolve(false));
      req.end();
    } catch {
      resolve(false);
    }
  });
}

class TrayManager {
  constructor({ getMainWindow, getBackendBaseUrl, onShowWindow, onRequestQuit }) {
    this.getMainWindow = getMainWindow;
    this.getBackendBaseUrl = getBackendBaseUrl;
    this.onShowWindow = onShowWindow;
    this.onRequestQuit = onRequestQuit;

    this.tray = null;
    this.closeToTray = true;
    this.schedulerPaused = false;
    this.alertCount = 0;
    this.notifiedMinimizeOnce = false;
  }

  init() {
    if (this.tray) return;
    this.tray = new Tray(buildTrayIconImage(false, false));
    this.tray.on("click", () => this.onShowWindow());
    this.tray.on("double-click", () => this.onShowWindow());
    this.refreshMenu();
  }

  getOpenAtLogin() {
    try {
      return Boolean(app.getLoginItemSettings().openAtLogin);
    } catch {
      return false;
    }
  }

  getState() {
    return {
      supported: Boolean(this.tray),
      closeToTray: this.closeToTray,
      openAtLogin: this.getOpenAtLogin(),
      schedulerPaused: this.schedulerPaused,
      alertCount: this.alertCount,
    };
  }

  setCloseToTray(enabled) {
    this.closeToTray = Boolean(enabled);
    this.refreshMenu();
    return this.getState();
  }

  setOpenAtLogin(enabled) {
    try {
      app.setLoginItemSettings({ openAtLogin: Boolean(enabled) });
    } catch (err) {
      console.warn("[tray] Failed to update login item settings:", err);
    }
    this.refreshMenu();
    return this.getState();
  }

  shouldInterceptClose(isQuitting) {
    return Boolean(this.tray && this.closeToTray && !isQuitting);
  }

  interceptClose(event, win) {
    event.preventDefault();
    win.hide();
    if (!this.notifiedMinimizeOnce) {
      this.notifiedMinimizeOnce = true;
      this.pushNotification(
        "Xore 已转入系统托盘后台常驻",
        "AI 排班与熔断守护仍在后台运行。双击右下角托盘图标可随时唤醒工作台。",
      );
    }
  }

  pushNotification(title, body) {
    try {
      if (Notification.isSupported()) {
        const n = new Notification({ title, body });
        n.on("click", () => this.onShowWindow());
        n.show();
      }
    } catch {
      // Ignore notification errors in headless environments
    }
  }

  async toggleSchedulerFromTray() {
    const baseUrl = this.getBackendBaseUrl();
    const nextPaused = !this.schedulerPaused;
    const endpoint = nextPaused
      ? "/api/v1/social/scheduler/pause"
      : "/api/v1/social/scheduler/resume";
    const ok = await postLocalBackend(baseUrl, endpoint);
    if (ok) {
      this.schedulerPaused = nextPaused;
      this.refreshMenu();
    }
  }

  syncAlertState({ schedulerPaused, alertCount, notifyMessage }) {
    const prevAlerts = this.alertCount;
    if (typeof schedulerPaused === "boolean") {
      this.schedulerPaused = schedulerPaused;
    }
    if (typeof alertCount === "number") {
      this.alertCount = Math.max(0, alertCount);
    }
    this.refreshMenu();

    if (notifyMessage && this.alertCount > prevAlerts) {
      this.pushNotification("⚠️ Xore 账号异常熔断告警", notifyMessage);
    }
    return this.getState();
  }

  refreshMenu() {
    if (!this.tray) return;
    const hasAlert = this.alertCount > 0;
    this.tray.setImage(buildTrayIconImage(hasAlert, this.schedulerPaused));

    const statusText = hasAlert
      ? `Xore — ⚠️ ${this.alertCount} 个账号熔断待人工复位`
      : this.schedulerPaused
        ? "Xore — 后台排班已暂停"
        : "Xore — 监督式社媒自主运维守护中";
    this.tray.setToolTip(statusText);

    const menu = Menu.buildFromTemplate([
      {
        label: "打开 Xore 自主工作台",
        click: () => this.onShowWindow(),
      },
      {
        label: hasAlert
          ? `⚠️ 熔断告警：${this.alertCount} 个账号待人工确认复位`
          : "熔断健康度：全部正常",
        click: () => this.onShowWindow(),
      },
      {
        label: this.schedulerPaused
          ? "排班调度：已暂停（点击恢复）"
          : "排班调度：运行中（点击全局暂停）",
        click: () => {
          void this.toggleSchedulerFromTray();
        },
      },
      { type: "separator" },
      {
        label: "关闭主窗口时最小化至系统托盘",
        type: "checkbox",
        checked: this.closeToTray,
        click: (item) => {
          this.setCloseToTray(item.checked);
        },
      },
      {
        label: "开机自动启动后台常驻",
        type: "checkbox",
        checked: this.getOpenAtLogin(),
        click: (item) => {
          this.setOpenAtLogin(item.checked);
        },
      },
      { type: "separator" },
      {
        label: "彻底退出 Xore",
        click: () => this.onRequestQuit(),
      },
    ]);
    this.tray.setContextMenu(menu);
  }

  destroy() {
    if (this.tray) {
      this.tray.destroy();
      this.tray = null;
    }
  }
}

module.exports = { TrayManager };
