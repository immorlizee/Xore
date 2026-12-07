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
});
