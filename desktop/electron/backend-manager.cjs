const { spawn } = require("node:child_process");
const fs = require("node:fs");
const path = require("node:path");

class BackendManager {
  constructor(options = {}) {
    this.host = options.host || "127.0.0.1";
    this.port = options.port || 8765;
    this.onLog = options.onLog || (() => {});
    this.proc = null;
  }

  get baseUrl() {
    return `http://${this.host}:${this.port}`;
  }

  resolvePythonExecutable(backendDir) {
    const venvWin = path.join(backendDir, ".venv", "Scripts", "python.exe");
    if (fs.existsSync(venvWin)) {
      return venvWin;
    }
    const venvPosix = path.join(backendDir, ".venv", "bin", "python");
    if (fs.existsSync(venvPosix)) {
      return venvPosix;
    }
    return "python";
  }

  start() {
    if (this.proc) {
      return;
    }
    const backendDir = path.resolve(__dirname, "..", "..", "backend");
    const pythonExe = this.resolvePythonExecutable(backendDir);
    const args = [
      "-m",
      "uvicorn",
      "app.main:app",
      "--host",
      this.host,
      "--port",
      String(this.port),
    ];

    this.onLog(`[backend] Starting: ${pythonExe} ${args.join(" ")}`);
    this.proc = spawn(pythonExe, args, {
      cwd: backendDir,
      windowsHide: true,
      env: {
        ...process.env,
        PYTHONUNBUFFERED: "1",
      },
    });

    this.proc.stdout.on("data", (chunk) => {
      const text = chunk.toString("utf8").trim();
      if (text) this.onLog(`[backend] ${text}`);
    });

    this.proc.stderr.on("data", (chunk) => {
      const text = chunk.toString("utf8").trim();
      if (text) this.onLog(`[backend] ${text}`);
    });

    this.proc.on("exit", (code, signal) => {
      this.onLog(`[backend] Exited (code=${code}, signal=${signal})`);
      this.proc = null;
    });

    this.proc.on("error", (err) => {
      this.onLog(`[backend] Failed to start: ${err.message}`);
      this.proc = null;
    });
  }

  stop() {
    if (!this.proc) {
      return;
    }
    const pid = this.proc.pid;
    this.proc = null;
    if (!pid) return;

    if (process.platform === "win32") {
      spawn("taskkill", ["/pid", String(pid), "/T", "/F"], { windowsHide: true });
    } else {
      try {
        process.kill(pid, "SIGTERM");
      } catch {
        // ignore
      }
    }
  }
}

module.exports = { BackendManager };
