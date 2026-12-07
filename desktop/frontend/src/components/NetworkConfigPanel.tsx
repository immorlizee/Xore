import { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  ExternalLink,
  KeyRound,
  Link2,
  Network,
  Radio,
  RefreshCw,
  Save,
  Smartphone,
  Unplug,
  Wifi,
} from "lucide-react";
import type {
  DiscoveredWirelessEndpoint,
  TailscaleAuthMode,
  TailscaleConfig,
  TailscaleStatus,
} from "../types/api";
import {
  connectWirelessDevice,
  disconnectWirelessDevice,
  discoverWirelessDevices,
  enableDeviceTcpip,
  fetchTailscaleConfig,
  fetchTailscaleStatus,
  pairWirelessDevice,
  updateTailscaleConfig,
} from "../lib/api";

interface NetworkConfigPanelProps {
  backendUrl: string;
  onDevicesChanged: () => void;
}

const DEFAULT_TS_CONFIG: TailscaleConfig = {
  enabled: true,
  prefer_lan_direct: true,
  adb_over_tailscale: true,
  auth_mode: "system_cli",
  default_adb_port: 5555,
  cli_path: null,
};

function sourceLabel(source: DiscoveredWirelessEndpoint["source"]): string {
  switch (source) {
    case "mdns_connect":
      return "局域网 mDNS 直连";
    case "mdns_pairing":
      return "局域网 mDNS 配对";
    case "tailscale_peer":
      return "Tailscale 节点";
    case "usb_wlan":
      return "USB 转无线";
  }
}

export function NetworkConfigPanel({
  backendUrl,
  onDevicesChanged,
}: NetworkConfigPanelProps) {
  const [config, setConfig] = useState<TailscaleConfig>(DEFAULT_TS_CONFIG);
  const [status, setStatus] = useState<TailscaleStatus | null>(null);
  const [discovered, setDiscovered] = useState<DiscoveredWirelessEndpoint[]>([]);
  const [loading, setLoading] = useState<boolean>(false);
  const [savingConfig, setSavingConfig] = useState<boolean>(false);
  const [busyAction, setBusyAction] = useState<boolean>(false);

  const [connectAddr, setConnectAddr] = useState<string>("");
  const [pairAddr, setPairAddr] = useState<string>("");
  const [pairCode, setPairCode] = useState<string>("");
  const [feedback, setFeedback] = useState<{ ok: boolean; text: string } | null>(null);

  const loadNetworkState = useCallback(async () => {
    setLoading(true);
    try {
      const [cfg, st, eps] = await Promise.all([
        fetchTailscaleConfig(backendUrl),
        fetchTailscaleStatus(backendUrl),
        discoverWirelessDevices(backendUrl),
      ]);
      setConfig(cfg);
      setStatus(st);
      setDiscovered(eps);
    } catch (err) {
      setFeedback({
        ok: false,
        text: err instanceof Error ? err.message : "加载组网与无线状态失败",
      });
    } finally {
      setLoading(false);
    }
  }, [backendUrl]);

  useEffect(() => {
    void loadNetworkState();
  }, [loadNetworkState]);

  const handleSaveConfig = async () => {
    setSavingConfig(true);
    setFeedback(null);
    try {
      const normalizedCfg: TailscaleConfig = {
        ...config,
        default_adb_port: Math.min(
          65535,
          Math.max(1, Math.trunc(config.default_adb_port || 5555)),
        ),
      };
      const saved = await updateTailscaleConfig(backendUrl, normalizedCfg);
      setConfig(saved);
      const [st, eps] = await Promise.all([
        fetchTailscaleStatus(backendUrl),
        discoverWirelessDevices(backendUrl),
      ]);
      setStatus(st);
      setDiscovered(eps);
      onDevicesChanged();
      setFeedback({ ok: true, text: "已保存 Tailscale 组网配置并刷新节点状态" });
    } catch (err) {
      setFeedback({
        ok: false,
        text: err instanceof Error ? err.message : "保存配置失败",
      });
    } finally {
      setSavingConfig(false);
    }
  };

  const handleConnect = async (targetAddress?: string) => {
    const addr = (targetAddress ?? connectAddr).trim();
    if (!addr) {
      setFeedback({ ok: false, text: "请输入无线 ADB 目标地址（如 192.168.1.50:5555）" });
      return;
    }
    setBusyAction(true);
    setFeedback(null);
    try {
      const res = await connectWirelessDevice(backendUrl, addr);
      setFeedback({ ok: res.success, text: res.message });
      if (res.success && !targetAddress) {
        setConnectAddr("");
      }
      onDevicesChanged();
      void loadNetworkState();
    } catch (err) {
      setFeedback({
        ok: false,
        text: err instanceof Error ? err.message : "无线连接请求失败",
      });
    } finally {
      setBusyAction(false);
    }
  };

  const handlePair = async () => {
    const addr = pairAddr.trim();
    const code = pairCode.trim();
    if (!addr || !code) {
      setFeedback({
        ok: false,
        text: "请完整填写 Android 11+ 无线调试配对 IP:端口 与 6 位配对码",
      });
      return;
    }
    setBusyAction(true);
    setFeedback(null);
    try {
      const res = await pairWirelessDevice(backendUrl, {
        address: addr,
        pairing_code: code,
      });
      setFeedback({ ok: res.success, text: res.message });
      if (res.success) {
        setPairCode("");
        void loadNetworkState();
      }
    } catch (err) {
      setFeedback({
        ok: false,
        text: err instanceof Error ? err.message : "无线配对请求失败",
      });
    } finally {
      setBusyAction(false);
    }
  };

  const handleDisconnectAll = async () => {
    setBusyAction(true);
    setFeedback(null);
    try {
      const res = await disconnectWirelessDevice(backendUrl, null);
      setFeedback({ ok: res.success, text: res.message });
      onDevicesChanged();
      void loadNetworkState();
    } catch (err) {
      setFeedback({
        ok: false,
        text: err instanceof Error ? err.message : "断开无线连接失败",
      });
    } finally {
      setBusyAction(false);
    }
  };

  const handleEnableUsbTcpip = async (usbSerial: string) => {
    setBusyAction(true);
    setFeedback(null);
    try {
      const res = await enableDeviceTcpip(backendUrl, usbSerial, {
        port: config.default_adb_port,
        auto_connect: true,
      });
      setFeedback({ ok: res.success, text: res.message });
      onDevicesChanged();
      void loadNetworkState();
    } catch (err) {
      setFeedback({
        ok: false,
        text: err instanceof Error ? err.message : "USB 转无线 TCP/IP 失败",
      });
    } finally {
      setBusyAction(false);
    }
  };

  return (
    <div className="space-y-3">
      {feedback && (
        <div
          className={`flex items-center justify-between rounded-xl border px-3.5 py-2.5 text-xs ${
            feedback.ok
              ? "border-emerald-200 bg-emerald-50 text-emerald-800"
              : "border-rose-200 bg-rose-50 text-rose-800"
          }`}
        >
          <span>{feedback.text}</span>
          <button
            type="button"
            onClick={() => setFeedback(null)}
            className="ml-3 text-[11px] font-medium underline opacity-75 hover:opacity-100"
          >
            关闭
          </button>
        </div>
      )}

      <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
        {/* Card A: Tailscale Virtual Networking Configuration (Default Enabled + Soft Degrade) */}
        <section className="flex flex-col rounded-xl border border-slate-200/80 bg-white p-4 shadow-xs">
          <div className="mb-3 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Network className="h-4 w-4 text-blue-600" />
              <h2 className="text-sm font-semibold text-slate-800">
                Tailscale 虚拟组网配置
              </h2>
              <span className="rounded-full bg-blue-50 px-2 py-0.5 text-[10px] font-medium text-blue-700">
                默认开启 · 软降级保护
              </span>
            </div>
            <button
              type="button"
              onClick={() => void loadNetworkState()}
              disabled={loading}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 text-xs text-slate-600 hover:bg-slate-50 disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
              刷新状态
            </button>
          </div>

          {/* Live Tailscale Status / Soft-Degradation Banner */}
          {status && (
            <div
              className={`mb-3 rounded-lg border p-3 text-xs ${
                status.ready
                  ? "border-emerald-200 bg-emerald-50/70 text-emerald-900"
                  : status.degraded
                    ? "border-amber-200 bg-amber-50/80 text-amber-900"
                    : "border-slate-200 bg-slate-50 text-slate-700"
              }`}
            >
              <div className="flex items-start gap-2">
                {status.ready ? (
                  <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />
                ) : (
                  <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
                )}
                <div className="min-w-0 flex-1 space-y-1">
                  <div className="flex flex-wrap items-center gap-2 font-medium">
                    <span>
                      节点状态：{status.backend_state}
                      {status.self_hostname ? ` (${status.self_hostname})` : ""}
                    </span>
                    {status.degraded && (
                      <span className="rounded bg-amber-200/70 px-1.5 py-0.5 text-[10px] font-semibold text-amber-900">
                        已软降级 · 不阻塞本地 USB / 局域网
                      </span>
                    )}
                  </div>
                  <p className="text-[11px] leading-relaxed opacity-90">
                    {status.guidance}
                  </p>
                  {status.self_ips.length > 0 && (
                    <div className="font-mono text-[11px]">
                      本机虚拟 IP：{status.self_ips.join(" , ")}
                    </div>
                  )}
                  {status.auth_url && (
                    <a
                      href={status.auth_url}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 font-medium text-blue-700 underline"
                    >
                      打开 Tailscale 登录授权页面
                      <ExternalLink className="h-3 w-3" />
                    </a>
                  )}
                </div>
              </div>
            </div>
          )}

          {/* Configuration Switches */}
          <div className="space-y-2 text-xs">
            <label className="flex items-center justify-between rounded-lg bg-slate-50 px-3 py-2">
              <div>
                <div className="font-medium text-slate-800">启用 Tailscale 虚拟组网</div>
                <div className="text-[11px] text-slate-500">
                  自动检测本机 Tailscale 节点与异地设备，未登录时平滑降级
                </div>
              </div>
              <input
                type="checkbox"
                checked={config.enabled}
                onChange={(e) =>
                  setConfig((prev) => ({ ...prev, enabled: e.target.checked }))
                }
                className="h-4 w-4 accent-blue-600"
              />
            </label>

            <label className="flex items-center justify-between rounded-lg bg-slate-50 px-3 py-2">
              <div>
                <div className="font-medium text-slate-800">同局域网优先直连</div>
                <div className="text-[11px] text-slate-500">
                  当节点处于同一私网网段时，优先推荐局域网直连 IP 以降低延迟
                </div>
              </div>
              <input
                type="checkbox"
                checked={config.prefer_lan_direct}
                onChange={(e) =>
                  setConfig((prev) => ({
                    ...prev,
                    prefer_lan_direct: e.target.checked,
                  }))
                }
                className="h-4 w-4 accent-blue-600"
              />
            </label>

            <label className="flex items-center justify-between rounded-lg bg-slate-50 px-3 py-2">
              <div>
                <div className="font-medium text-slate-800">
                  允许通过 Tailscale IP 连接无线 ADB
                </div>
                <div className="text-[11px] text-slate-500">
                  允许向 100.64.0.0/10 组网虚拟地址发起无线 ADB 连接与投屏操控
                </div>
              </div>
              <input
                type="checkbox"
                checked={config.adb_over_tailscale}
                onChange={(e) =>
                  setConfig((prev) => ({
                    ...prev,
                    adb_over_tailscale: e.target.checked,
                  }))
                }
                className="h-4 w-4 accent-blue-600"
              />
            </label>

            <div className="grid grid-cols-2 gap-2 pt-1">
              <div>
                <label className="mb-1 block text-[11px] font-medium text-slate-600">
                  接入模式
                </label>
                <select
                  value={config.auth_mode}
                  onChange={(e) =>
                    setConfig((prev) => ({
                      ...prev,
                      auth_mode: e.target.value as TailscaleAuthMode,
                    }))
                  }
                  className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-800 focus:border-blue-500 focus:outline-none"
                >
                  <option value="system_cli">系统客户端 (system_cli)</option>
                  <option value="embedded_tsnet">内置 tsnet (预留兼容)</option>
                </select>
              </div>

              <div>
                <label className="mb-1 block text-[11px] font-medium text-slate-600">
                  默认无线 ADB 端口
                </label>
                <input
                  type="number"
                  min={1}
                  max={65535}
                  value={config.default_adb_port}
                  onChange={(e) =>
                    setConfig((prev) => ({
                      ...prev,
                      default_adb_port: Number(e.target.value) || 5555,
                    }))
                  }
                  className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 font-mono text-xs text-slate-800 focus:border-blue-500 focus:outline-none"
                />
              </div>
            </div>
          </div>

          <div className="mt-3 flex items-center justify-between border-t border-slate-100 pt-3">
            <span className="text-[11px] text-slate-400">
              CLI 检测：{status?.cli_installed ? "已安装" : "未安装"}
            </span>
            <button
              type="button"
              disabled={savingConfig}
              onClick={() => void handleSaveConfig()}
              className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-3.5 py-1.5 text-xs font-medium text-white hover:bg-blue-700 disabled:opacity-50"
            >
              <Save className="h-3.5 w-3.5" />
              {savingConfig ? "保存中..." : "保存组网配置"}
            </button>
          </div>

          {/* Peer List */}
          {status && status.peers.length > 0 && (
            <div className="mt-3 border-t border-slate-100 pt-3">
              <div className="mb-2 text-xs font-semibold text-slate-700">
                Tailscale 组网节点 ({status.peers.length})
              </div>
              <div className="max-h-40 space-y-1.5 overflow-y-auto">
                {status.peers.map((peer) => (
                  <div
                    key={`${peer.hostname}-${peer.tailscale_ips[0] ?? ""}`}
                    className="flex items-center justify-between rounded-lg border border-slate-100 bg-slate-50/70 px-2.5 py-1.5 text-xs"
                  >
                    <div className="min-w-0">
                      <div className="flex items-center gap-1.5 font-medium text-slate-800">
                        <span
                          className={`h-2 w-2 rounded-full ${
                            peer.online ? "bg-emerald-500" : "bg-slate-300"
                          }`}
                        />
                        <span className="truncate">{peer.hostname}</span>
                        {peer.os && (
                          <span className="rounded bg-slate-200/70 px-1.5 py-0.5 text-[10px] text-slate-600">
                            {peer.os}
                          </span>
                        )}
                      </div>
                      <div className="truncate font-mono text-[10px] text-slate-500">
                        {peer.tailscale_ips.join(", ") || "无 IP"}
                      </div>
                    </div>
                    {peer.recommended_adb_target && (
                      <button
                        type="button"
                        disabled={busyAction}
                        onClick={() => void handleConnect(peer.recommended_adb_target!)}
                        className="shrink-0 rounded-md bg-blue-50 px-2 py-1 text-[11px] font-medium text-blue-700 hover:bg-blue-100 disabled:opacity-50"
                      >
                        连接 ADB
                      </button>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}
        </section>

        {/* Card B: Wireless ADB Discovery, Pairing & Direct Connection */}
        <section className="flex flex-col rounded-xl border border-slate-200/80 bg-white p-4 shadow-xs">
          <div className="mb-3 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Wifi className="h-4 w-4 text-blue-600" />
              <h2 className="text-sm font-semibold text-slate-800">
                无线 ADB 发现、配对与连接
              </h2>
            </div>
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                disabled={busyAction}
                onClick={() => void handleDisconnectAll()}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 text-xs text-slate-600 hover:bg-rose-50 hover:text-rose-700 disabled:opacity-50"
                title="断开所有无线 ADB 连接（不影响 USB 设备）"
              >
                <Unplug className="h-3.5 w-3.5" />
                断开全部无线
              </button>
              <button
                type="button"
                disabled={loading}
                onClick={() => void loadNetworkState()}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 text-xs text-slate-600 hover:bg-slate-50 disabled:opacity-50"
              >
                <Radio className="h-3.5 w-3.5 text-blue-600" />
                扫描无线设备
              </button>
            </div>
          </div>

          {/* Direct Wireless Connect */}
          <div className="mb-3 rounded-lg bg-slate-50 p-3">
            <div className="mb-1.5 flex items-center gap-1.5 text-xs font-medium text-slate-700">
              <Link2 className="h-3.5 w-3.5 text-blue-600" />
              无线直连（支持局域网 IP 或 Tailscale 100.x.y.z）
            </div>
            <div className="flex gap-2">
              <input
                type="text"
                value={connectAddr}
                onChange={(e) => setConnectAddr(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") void handleConnect();
                }}
                placeholder="例如 192.168.1.50:5555 或 100.88.12.34:5555"
                className="min-w-0 flex-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 font-mono text-xs text-slate-800 placeholder:font-sans placeholder:text-slate-400 focus:border-blue-500 focus:outline-none"
              />
              <button
                type="button"
                disabled={busyAction}
                onClick={() => void handleConnect()}
                className="shrink-0 rounded-lg bg-blue-600 px-3.5 py-1.5 text-xs font-medium text-white hover:bg-blue-700 disabled:opacity-50"
              >
                无线连接
              </button>
            </div>
          </div>

          {/* Android 11+ Pairing */}
          <div className="mb-3 rounded-lg bg-slate-50 p-3">
            <div className="mb-1.5 flex items-center gap-1.5 text-xs font-medium text-slate-700">
              <KeyRound className="h-3.5 w-3.5 text-amber-600" />
              Android 11+ 无线调试配对码配对（开发者选项 → 无线调试 → 使用配对码配对）
            </div>
            <div className="flex flex-wrap gap-2 sm:flex-nowrap">
              <input
                type="text"
                value={pairAddr}
                onChange={(e) => setPairAddr(e.target.value)}
                placeholder="配对 IP:端口 (如 192.168.1.50:39123)"
                className="min-w-0 flex-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 font-mono text-xs text-slate-800 placeholder:font-sans placeholder:text-slate-400 focus:border-blue-500 focus:outline-none"
              />
              <input
                type="text"
                value={pairCode}
                onChange={(e) => setPairCode(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") void handlePair();
                }}
                placeholder="6 位配对码"
                className="w-28 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 font-mono text-xs text-slate-800 placeholder:font-sans placeholder:text-slate-400 focus:border-blue-500 focus:outline-none"
              />
              <button
                type="button"
                disabled={busyAction}
                onClick={() => void handlePair()}
                className="shrink-0 rounded-lg bg-amber-500 px-3 py-1.5 text-xs font-medium text-white hover:bg-amber-600 disabled:opacity-50"
              >
                提交配对
              </button>
            </div>
          </div>

          {/* Discovered Endpoints */}
          <div className="flex-1">
            <div className="mb-2 flex items-center justify-between text-xs font-semibold text-slate-700">
              <span>已发现的可连接无线目标 ({discovered.length})</span>
              <span className="text-[11px] font-normal text-slate-400">
                聚合 mDNS / USB Wi-Fi / Tailscale
              </span>
            </div>

            {discovered.length === 0 ? (
              <div className="rounded-lg border border-dashed border-slate-200 py-6 text-center text-xs text-slate-400">
                暂未扫描到局域网 mDNS 或 USB Wi-Fi 无线目标，可直接上方输入 IP:端口连接
              </div>
            ) : (
              <div className="max-h-52 space-y-1.5 overflow-y-auto">
                {discovered.map((ep) => (
                  <div
                    key={`${ep.source}-${ep.address}`}
                    className="flex items-center justify-between rounded-lg border border-slate-100 bg-slate-50/70 px-3 py-2 text-xs"
                  >
                    <div className="min-w-0 pr-2">
                      <div className="flex items-center gap-1.5">
                        <Smartphone className="h-3.5 w-3.5 shrink-0 text-blue-600" />
                        <span className="truncate font-medium text-slate-800">
                          {ep.name}
                        </span>
                        <span className="shrink-0 rounded bg-blue-50 px-1.5 py-0.5 text-[10px] font-medium text-blue-700">
                          {sourceLabel(ep.source)}
                        </span>
                      </div>
                      <div className="mt-0.5 truncate font-mono text-[10px] text-slate-500">
                        {ep.address}
                        {ep.detail ? ` · ${ep.detail}` : ""}
                      </div>
                    </div>

                    {ep.already_connected ? (
                      <span className="shrink-0 rounded-full bg-emerald-50 px-2 py-0.5 text-[10px] font-medium text-emerald-700">
                        已连接
                      </span>
                    ) : ep.requires_pairing ? (
                      <button
                        type="button"
                        onClick={() => setPairAddr(ep.address)}
                        className="shrink-0 rounded-md bg-amber-50 px-2.5 py-1 text-[11px] font-medium text-amber-700 hover:bg-amber-100"
                      >
                        填入配对
                      </button>
                    ) : ep.source === "usb_wlan" && ep.usb_serial ? (
                      <button
                        type="button"
                        disabled={busyAction}
                        onClick={() => void handleEnableUsbTcpip(ep.usb_serial!)}
                        className="shrink-0 rounded-md bg-blue-600 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-blue-700 disabled:opacity-50"
                      >
                        一键转无线
                      </button>
                    ) : (
                      <button
                        type="button"
                        disabled={busyAction}
                        onClick={() => void handleConnect(ep.address)}
                        className="shrink-0 rounded-md bg-blue-50 px-2.5 py-1 text-[11px] font-medium text-blue-700 hover:bg-blue-100 disabled:opacity-50"
                      >
                        一键连接
                      </button>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        </section>
      </div>
    </div>
  );
}
