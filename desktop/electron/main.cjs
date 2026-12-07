const { app, BrowserWindow, ipcMain } = require("electron");
const os = require("node:os");
const path = require("node:path");
const { BackendManager } = require("./backend-manager.cjs");

let mainWindow = null;
let backendManager = null;
let lastCpuInfo = null;

const gotTheLock = app.requestSingleInstanceLock();
if (!gotTheLock) {
  app.quit();
} else {
  app.on("second-instance", () => {
    if (mainWindow) {
      if (mainWindow.isMinimized()) mainWindow.restore();
      mainWindow.show();
      mainWindow.focus();
    }
  });
}

function sampleCpuPercent() {
  const cpus = os.cpus();
  let idle = 0;
  let total = 0;
  for (const cpu of cpus) {
    for (const type of Object.keys(cpu.times)) {
      total += cpu.times[type];
    }
    idle += cpu.times.idle;
  }
  if (!lastCpuInfo) {
    lastCpuInfo = { idle, total };
    return 0;
  }
  const idleDiff = idle - lastCpuInfo.idle;
  const totalDiff = total - lastCpuInfo.total;
  lastCpuInfo = { idle, total };
  if (totalDiff <= 0) return 0;
  return Math.max(0, Math.min(100, Math.round(((totalDiff - idleDiff) / totalDiff) * 100)));
}

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1440,
    height: 900,
    minWidth: 1180,
    minHeight: 720,
    show: true,
    center: true,
    backgroundColor: "#F3F5F9",
    title: "Xore — AI Phone Controller",
    webPreferences: {
      preload: path.join(__dirname, "preload.cjs"),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });

  mainWindow.setMenuBarVisibility(false);
  mainWindow.show();
  mainWindow.focus();

  mainWindow.webContents.on("did-fail-load", (_event, code, desc, url) => {
    console.error(`[electron] Failed to load ${url}: ${code} ${desc}`);
    if (mainWindow && !mainWindow.isVisible()) {
      mainWindow.show();
    }
  });

  const devServerUrl = process.env.VITE_DEV_SERVER_URL;
  if (devServerUrl) {
    mainWindow.loadURL(devServerUrl);
  } else {
    mainWindow.loadFile(path.join(__dirname, "..", "frontend", "dist", "index.html"));
  }

  mainWindow.on("closed", () => {
    mainWindow = null;
  });
}

app.whenReady().then(() => {
  backendManager = new BackendManager({
    host: "127.0.0.1",
    port: 8765,
    onLog: (line) => {
      if (mainWindow && !mainWindow.isDestroyed()) {
        mainWindow.webContents.send("xore:backend-log", line);
      }
    },
  });
  backendManager.start();

  ipcMain.handle("xore:get-backend-url", () => backendManager.baseUrl);
  ipcMain.handle("xore:get-system-metrics", () => {
    const totalMem = os.totalmem();
    const freeMem = os.freemem();
    const usedMem = totalMem - freeMem;
    return {
      cpuPercent: sampleCpuPercent(),
      memoryUsedGb: Number((usedMem / 1024 ** 3).toFixed(1)),
      memoryTotalGb: Number((totalMem / 1024 ** 3).toFixed(1)),
    };
  });
  ipcMain.handle("xore:toggle-fullscreen", () => {
    if (!mainWindow) return false;
    const next = !mainWindow.isFullScreen();
    mainWindow.setFullScreen(next);
    return next;
  });

  createWindow();

  app.on("activate", () => {
    if (BrowserWindow.getAllWindows().length === 0) {
      createWindow();
    }
  });
});

app.on("before-quit", () => {
  if (backendManager) {
    backendManager.stop();
  }
});

app.on("window-all-closed", () => {
  if (process.platform !== "darwin") {
    app.quit();
  }
});
