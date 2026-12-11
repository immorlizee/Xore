const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("xore", {
  getBackendUrl: () => ipcRenderer.invoke("xore:get-backend-url"),
  getSystemMetrics: () => ipcRenderer.invoke("xore:get-system-metrics"),
  toggleFullscreen: () => ipcRenderer.invoke("xore:toggle-fullscreen"),
  onBackendLog: (callback) => {
    const listener = (_event, line) => callback(line);
    ipcRenderer.on("xore:backend-log", listener);
    return () => {
      ipcRenderer.removeListener("xore:backend-log", listener);
    };
  },
  getTrayState: () => ipcRenderer.invoke("xore:get-tray-state"),
  setCloseToTray: (enabled) => ipcRenderer.invoke("xore:set-close-to-tray", enabled),
  setOpenAtLogin: (enabled) => ipcRenderer.invoke("xore:set-open-at-login", enabled),
  syncTrayAlertState: (payload) => ipcRenderer.invoke("xore:sync-tray-alert-state", payload),
});
