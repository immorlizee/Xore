import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  Bot,
  Brain,
  ChevronLeft,
  ChevronRight,
  Circle,
  Cpu,
  Globe,
  HelpCircle,
  Layers,
  Maximize,
  MonitorSmartphone,
  Network,
  Play,
  Plus,
  Power,
  RefreshCw,
  Settings,
  ShieldAlert,
  ShieldCheck,
  Sliders,
  Sparkles,
  Square,
  Terminal,
  Unplug,
  Usb,
  Wifi,
} from "lucide-react";
import type {
  ActionEvent,
  DeviceInfo,
  EngineMode,
  HealthResponse,
  SchedulerStatus,
  ScrcpyConfig,
  SystemMetrics,
  TailscaleStatus,
  TransportChannel,
} from "./types/api";
import {
  connectWirelessDevice,
  createTask,
  disconnectWirelessDevice,
  enableDeviceTcpip,
  fetchDevices,
  fetchHealth,
  fetchSchedulerStatus,
  fetchTailscaleStatus,
  resolveBackendUrl,
  sendTaskHint,
  stopDeviceTasks,
  stopTask,
  triggerDemoAction,
  updateDeviceTransportConfig,
} from "./lib/api";
import { DeviceScreenCard } from "./components/DeviceScreenCard";
import { NetworkConfigPanel } from "./components/NetworkConfigPanel";
import { VirtualDisplayPanel } from "./components/VirtualDisplayPanel";
import { SocialWorkbenchPanel } from "./components/SocialWorkbenchPanel";
import { ScheduleAndAuditPanel } from "./components/ScheduleAndAuditPanel";
import { ConstitutionEditorPanel } from "./components/ConstitutionEditorPanel";
import { PerceptionAndChannelConfigPanel } from "./components/PerceptionAndChannelConfigPanel";
import { ProductionWorkshopPanel } from "./components/ProductionWorkshopPanel";
import { fetchSocialAccounts } from "./lib/api";
import type { SocialAccount } from "./types/api";

type NavTab = "mirror" | "agent" | "workshop" | "workflow" | "logs";

const SLOTS_PER_PAGE = 8; // 4 columns x 2 rows

export default function App() {
  const [activeTab, setActiveTab] = useState<NavTab>("mirror");
  const [backendUrl, setBackendUrl] = useState<string>("http://127.0.0.1:8765");
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [tailscaleStatus, setTailscaleStatus] = useState<TailscaleStatus | null>(null);
  const [schedulerStatus, setSchedulerStatus] = useState<SchedulerStatus | null>(null);
  const [socialAccounts, setSocialAccounts] = useState<SocialAccount[]>([]);
  const [selectedSocialAccountId, setSelectedSocialAccountId] = useState<string | null>(null);
  const [devices, setDevices] = useState<DeviceInfo[]>([]);
  const [selectedSerial, setSelectedSerial] = useState<string | null>(null);
  const [autoJoin, setAutoJoin] = useState<boolean>(true);
  const [isRefreshing, setIsRefreshing] = useState<boolean>(false);
  const [showQuickWireless, setShowQuickWireless] = useState<boolean>(false);
  const [quickWirelessAddr, setQuickWirelessAddr] = useState<string>("");
  const [wirelessBusy, setWirelessBusy] = useState<boolean>(false);
  const [wirelessNotice, setWirelessNotice] = useState<{ ok: boolean; text: string } | null>(null);
  const [aiRunning, setAiRunning] = useState<boolean>(false);
  const [activeTaskId, setActiveTaskId] = useState<string | null>(null);
  const selectedSerialRef = useRef<string | null>(null);
  const activeTaskIdRef = useRef<string | null>(null);
  const startingTaskRef = useRef<boolean>(false);

  useEffect(() => {
    selectedSerialRef.current = selectedSerial;
  }, [selectedSerial]);

  useEffect(() => {
    activeTaskIdRef.current = activeTaskId;
  }, [activeTaskId]);
  const [engineMode, setEngineMode] = useState<EngineMode>("auto");
  const [useMemory, setUseMemory] = useState<boolean>(true);
  const [lastMemoryHits, setLastMemoryHits] = useState<number>(0);
  const [taskInstruction, setTaskInstruction] = useState<string>("打开设置并查看关于手机");
  const [humanHint, setHumanHint] = useState<string>("");
  const [taskError, setTaskError] = useState<string | null>(null);
  const [page, setPage] = useState<number>(1);
  const [actionLogs, setActionLogs] = useState<ActionEvent[]>([]);
  const [backendLogs, setBackendLogs] = useState<string[]>([]);
  const [metrics, setMetrics] = useState<SystemMetrics>({
    cpuPercent: 0,
    memoryUsedGb: 0,
    memoryTotalGb: 0,
  });

  const [scrcpyConfig, setScrcpyConfig] = useState<ScrcpyConfig>({
    max_size: 1080,
    max_fps: 30,
    bit_rate: "4M",
    video_codec: "h264",
  });

  // Resolve backend URL and subscribe to Electron backend logs
  useEffect(() => {
    void resolveBackendUrl().then(setBackendUrl);
    if (window.xore?.onBackendLog) {
      return window.xore.onBackendLog((line) => {
        setBackendLogs((prev) => [line, ...prev].slice(0, 100));
      });
    }
    return undefined;
  }, []);

  // Poll system metrics (Electron IPC)
  useEffect(() => {
    const pollMetrics = async () => {
      if (window.xore?.getSystemMetrics) {
        try {
          setMetrics(await window.xore.getSystemMetrics());
        } catch {
          // ignore
        }
      }
    };
    void pollMetrics();
    const timer = window.setInterval(pollMetrics, 3000);
    return () => window.clearInterval(timer);
  }, []);

  const refreshAll = useCallback(async () => {
    setIsRefreshing(true);
    try {
      const [h, list, ts, sched, accs] = await Promise.all([
        fetchHealth(backendUrl),
        fetchDevices(backendUrl, true),
        fetchTailscaleStatus(backendUrl).catch(() => null),
        fetchSchedulerStatus(backendUrl).catch(() => null),
        fetchSocialAccounts(backendUrl).catch(() => []),
      ]);
      setHealth(h);
      setDevices(list);
      setSocialAccounts(accs);
      setSelectedSocialAccountId((prev) => {
        if (prev && accs.some((a) => a.account_id === prev)) return prev;
        return accs[0]?.account_id ?? null;
      });
      if (ts) setTailscaleStatus(ts);
      if (sched) {
        setSchedulerStatus(sched);
        if (window.xore?.syncTrayAlertState) {
          void window.xore.syncTrayAlertState({
            schedulerPaused: sched.paused,
            alertCount: sched.tripped_accounts,
            notifyMessage:
              sched.tripped_accounts > 0
                ? `检测到 ${sched.tripped_accounts} 个社媒账号触发异常熔断，请前往自主工作台人工确认复位。`
                : undefined,
          });
        }
      }
      setSelectedSerial((prev) => {
        if (prev && list.some((d) => d.serial === prev)) return prev;
        return list[0]?.serial ?? null;
      });
    } catch {
      setHealth(null);
    } finally {
      setIsRefreshing(false);
    }
  }, [backendUrl]);

  useEffect(() => {
    void refreshAll();
    const timer = window.setInterval(() => {
      void refreshAll();
    }, 5000);
    return () => window.clearInterval(timer);
  }, [refreshAll]);

  const handleActionEvent = useCallback((event: ActionEvent) => {
    setActionLogs((prev) => [event, ...prev].slice(0, 30));
    if (event.action_type === "done" || event.action_type === "error") {
      if (
        selectedSerialRef.current &&
        event.device_serial !== selectedSerialRef.current
      ) {
        return;
      }
      if (startingTaskRef.current && !activeTaskIdRef.current) {
        return;
      }
      if (
        activeTaskIdRef.current &&
        event.task_id !== activeTaskIdRef.current
      ) {
        return;
      }
      setAiRunning(false);
      setActiveTaskId(null);
      if (event.action_type === "error") {
        setTaskError(event.description);
      }
    }
  }, []);

  const handleToggleAiTask = async () => {
    if (!selectedSerial) return;
    setTaskError(null);
    if (aiRunning) {
      try {
        if (activeTaskId) {
          await stopTask(backendUrl, activeTaskId);
        } else {
          await stopDeviceTasks(backendUrl, selectedSerial);
        }
      } catch (err) {
        setTaskError(err instanceof Error ? err.message : "停止任务失败");
      } finally {
        setAiRunning(false);
        setActiveTaskId(null);
      }
      return;
    }

    const prompt = taskInstruction.trim();
    if (!prompt) {
      setTaskError("请先输入自然语言任务指令");
      return;
    }

    try {
      startingTaskRef.current = true;
      activeTaskIdRef.current = null;
      setAiRunning(true);
      setLastMemoryHits(0);
      const created = await createTask(backendUrl, {
        device_serial: selectedSerial,
        instruction: prompt,
        engine: engineMode,
        use_memory: useMemory,
      });
      activeTaskIdRef.current = created.task_id;
      setActiveTaskId(created.task_id);
      setLastMemoryHits(created.memory_hits ?? 0);
    } catch (err) {
      setAiRunning(false);
      setActiveTaskId(null);
      setTaskError(err instanceof Error ? err.message : "启动任务失败");
    } finally {
      startingTaskRef.current = false;
    }
  };

  const handleSendHint = async () => {
    if (!activeTaskId) return;
    const text = humanHint.trim();
    if (!text) return;
    setTaskError(null);
    try {
      await sendTaskHint(backendUrl, activeTaskId, text);
      setHumanHint("");
    } catch (err) {
      setTaskError(err instanceof Error ? err.message : "发送人工提示失败");
    }
  };

  const handleQuickWirelessConnect = async () => {
    const addr = quickWirelessAddr.trim();
    if (!addr) return;
    setWirelessBusy(true);
    setWirelessNotice(null);
    try {
      const res = await connectWirelessDevice(backendUrl, addr);
      setWirelessNotice({ ok: res.success, text: res.message });
      if (res.success) {
        setQuickWirelessAddr("");
      }
      await refreshAll();
    } catch (err) {
      setWirelessNotice({
        ok: false,
        text: err instanceof Error ? err.message : "无线连接失败",
      });
    } finally {
      setWirelessBusy(false);
    }
  };

  const handleSwitchDeviceTcpip = async (serial: string, e: React.MouseEvent) => {
    e.stopPropagation();
    setWirelessBusy(true);
    setWirelessNotice(null);
    try {
      const res = await enableDeviceTcpip(backendUrl, serial, {
        port: 5555,
        auto_connect: true,
      });
      setWirelessNotice({ ok: res.success, text: res.message });
      await refreshAll();
    } catch (err) {
      setWirelessNotice({
        ok: false,
        text: err instanceof Error ? err.message : "USB 转无线失败",
      });
    } finally {
      setWirelessBusy(false);
    }
  };

  const handleDisconnectWireless = async (serial: string, e: React.MouseEvent) => {
    e.stopPropagation();
    setWirelessBusy(true);
    setWirelessNotice(null);
    try {
      const res = await disconnectWirelessDevice(backendUrl, serial);
      setWirelessNotice({ ok: res.success, text: res.message });
      await refreshAll();
    } catch (err) {
      setWirelessNotice({
        ok: false,
        text: err instanceof Error ? err.message : "断开无线设备失败",
      });
    } finally {
      setWirelessBusy(false);
    }
  };

  const handleDemoOverlay = async () => {
    if (!selectedSerial) return;
    try {
      await triggerDemoAction(backendUrl, selectedSerial);
    } catch {
      // ignore
    }
  };

  const handleQuickTransportMode = async (mode: TransportChannel) => {
    if (!selectedSerial) return;
    const currentCfg = selectedDevice?.transport?.config;
    try {
      await updateDeviceTransportConfig(backendUrl, selectedSerial, {
        preferred_mode: mode,
        host: currentCfg?.host ?? null,
        port: currentCfg?.port ?? 47820,
        use_adb_forward: currentCfg?.use_adb_forward ?? true,
        bound_display_id: currentCfg?.bound_display_id ?? null,
      });
      await refreshAll();
    } catch (err) {
      setWirelessNotice({
        ok: false,
        text: err instanceof Error ? err.message : "切换传输通道失败",
      });
    }
  };

  const isElectronShell = typeof window !== "undefined" && Boolean(window.xore);

  const handleToggleFullscreen = async () => {
    if (window.xore?.toggleFullscreen) {
      await window.xore.toggleFullscreen();
      return;
    }
    if (document.fullscreenElement) {
      await document.exitFullscreen();
    } else {
      await document.documentElement.requestFullscreen();
    }
  };

  const handleApplyInstructionFromTab = (instruction: string) => {
    setTaskInstruction(instruction);
    setActiveTab("mirror");
  };

  const selectedDevice = useMemo(
    () => devices.find((d) => d.serial === selectedSerial) ?? null,
    [devices, selectedSerial],
  );

  const totalPages = Math.max(1, Math.ceil(Math.max(devices.length, SLOTS_PER_PAGE) / SLOTS_PER_PAGE));
  const pagedSlots = useMemo(() => {
    const start = (page - 1) * SLOTS_PER_PAGE;
    return Array.from({ length: SLOTS_PER_PAGE }, (_, i) => ({
      slotIndex: start + i,
      device: devices[start + i] ?? null,
    }));
  }, [devices, page]);

  return (
    <div className="flex h-screen flex-col overflow-hidden bg-[#F3F5F9] text-slate-800">
      {/* Top Bar 1: System Status Bar */}
      <header className="flex h-10 shrink-0 items-center justify-between border-b border-slate-200/80 bg-white px-4 text-xs">
        <div className="flex items-center gap-4">
          <div className="flex items-center gap-2 font-semibold text-slate-900">
            <span className="flex h-5 w-5 items-center justify-center rounded-md bg-blue-600 text-[11px] font-bold text-white">
              X
            </span>
            <span>Xore</span>
          </div>
          <div className="h-3.5 w-px bg-slate-200" />
          <div className="flex items-center gap-3 text-slate-500">
            {isElectronShell ? (
              <>
                <span className="inline-flex items-center gap-1">
                  <Cpu className="h-3.5 w-3.5 text-slate-400" />
                  CPU {metrics.cpuPercent}%
                </span>
                <span>
                  内存 {metrics.memoryUsedGb} / {metrics.memoryTotalGb || "—"} GB
                </span>
              </>
            ) : (
              <span className="inline-flex items-center gap-1 rounded-full bg-blue-50 px-2 py-0.5 text-[11px] font-medium text-blue-700">
                <Globe className="h-3 w-3" />
                浏览器直连模式
              </span>
            )}
            <span
              className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium ${
                health
                  ? "bg-emerald-50 text-emerald-700"
                  : "bg-rose-50 text-rose-700"
              }`}
            >
              <span
                className={`h-1.5 w-1.5 rounded-full ${
                  health ? "bg-emerald-500" : "bg-rose-500"
                }`}
              />
              {health ? "后端已连接" : "等待后端启动..."}
            </span>
            {tailscaleStatus && (
              <button
                type="button"
                onClick={() => setActiveTab("logs")}
                title={tailscaleStatus.guidance}
                className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium transition ${
                  tailscaleStatus.ready
                    ? "bg-indigo-50 text-indigo-700 hover:bg-indigo-100"
                    : tailscaleStatus.degraded
                      ? "bg-amber-50 text-amber-700 hover:bg-amber-100"
                      : "bg-slate-100 text-slate-600 hover:bg-slate-200"
                }`}
              >
                <Network className="h-3 w-3" />
                {tailscaleStatus.ready
                  ? `Tailscale 已就绪${tailscaleStatus.self_ips[0] ? ` (${tailscaleStatus.self_ips[0]})` : ""}`
                  : tailscaleStatus.degraded
                    ? "Tailscale 软降级"
                    : "Tailscale 已关闭"}
              </button>
            )}
            {schedulerStatus && (
              <button
                type="button"
                onClick={() => setActiveTab("agent")}
                className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium transition ${
                  schedulerStatus.tripped_accounts > 0
                    ? "bg-rose-100 text-rose-700 hover:bg-rose-200"
                    : schedulerStatus.paused
                      ? "bg-amber-50 text-amber-700 hover:bg-amber-100"
                      : "bg-sky-50 text-sky-700 hover:bg-sky-100"
                }`}
              >
                {schedulerStatus.tripped_accounts > 0 ? (
                  <>
                    <ShieldAlert className="h-3 w-3" />
                    {schedulerStatus.tripped_accounts} 账号熔断待复位
                  </>
                ) : (
                  <>
                    <ShieldCheck className="h-3 w-3" />
                    {schedulerStatus.paused
                      ? "后台排班已暂停"
                      : `社媒守护中 (${schedulerStatus.total_accounts} 号)`}
                  </>
                )}
              </button>
            )}
          </div>
        </div>

        <div className="flex items-center gap-2 text-slate-500">
          <button
            type="button"
            className="inline-flex items-center gap-1 rounded-md px-2 py-1 hover:bg-slate-100 hover:text-slate-800"
          >
            <HelpCircle className="h-3.5 w-3.5" />
            新手引导
          </button>
          <button
            type="button"
            onClick={() => setActiveTab("logs")}
            className="inline-flex items-center gap-1 rounded-md px-2 py-1 hover:bg-slate-100 hover:text-slate-800"
          >
            <Settings className="h-3.5 w-3.5" />
            设置
          </button>
          <button
            type="button"
            onClick={() => void handleToggleFullscreen()}
            title="全屏切换"
            className="rounded-md p-1.5 hover:bg-slate-100 hover:text-slate-800"
          >
            <Maximize className="h-3.5 w-3.5" />
          </button>
        </div>
      </header>

      {/* Top Bar 2: Primary Navigation Tabs */}
      <nav className="flex h-11 shrink-0 items-center gap-1 border-b border-slate-200/80 bg-white px-4">
        {[
          { id: "mirror" as const, label: "手机投屏", icon: MonitorSmartphone },
          { id: "agent" as const, label: "AI 自主工作台", icon: Bot },
          { id: "workshop" as const, label: "创作质检与飞轮", icon: Sparkles },
          { id: "workflow" as const, label: "排班与归属审计", icon: Layers },
          { id: "logs" as const, label: "配置与日志", icon: Terminal },
        ].map((tab) => {
          const Icon = tab.icon;
          const active = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => setActiveTab(tab.id)}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                active
                  ? "bg-blue-50 text-blue-700"
                  : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
              }`}
            >
              <Icon className="h-3.5 w-3.5" />
              {tab.label}
            </button>
          );
        })}
      </nav>

      {/* Main Content */}
      {activeTab === "mirror" ? (
        <div className="flex min-h-0 flex-1 gap-3 p-3">
          {/* Left Sidebar: 3 Modular Cards */}
          <aside className="flex w-80 shrink-0 flex-col gap-3 overflow-y-auto pr-0.5">
            {/* Card 1: USB & Wireless ADB Device Management */}
            <section className="rounded-xl border border-slate-200/80 bg-white p-3.5 shadow-xs">
              <div className="mb-2.5 flex items-center justify-between">
                <div className="flex items-center gap-1.5">
                  <Usb className="h-4 w-4 text-blue-600" />
                  <h2 className="text-xs font-semibold text-slate-800">设备与无线连接</h2>
                  <span className="rounded-full bg-emerald-50 px-1.5 py-0.5 text-[10px] font-medium text-emerald-700">
                    实时检测
                  </span>
                </div>
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    onClick={() => setShowQuickWireless((v) => !v)}
                    className={`inline-flex items-center gap-0.5 rounded px-1.5 py-0.5 text-[10px] font-medium transition ${
                      showQuickWireless
                        ? "bg-blue-600 text-white"
                        : "bg-blue-50 text-blue-700 hover:bg-blue-100"
                    }`}
                    title="无线连接局域网或 Tailscale IP 设备"
                  >
                    <Plus className="h-3 w-3" />
                    无线
                  </button>
                  <span className="text-[11px] font-medium text-slate-500">
                    {devices.length} / 100
                  </span>
                  <button
                    type="button"
                    onClick={() => void refreshAll()}
                    className="rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
                    title="刷新设备"
                  >
                    <RefreshCw
                      className={`h-3.5 w-3.5 ${isRefreshing ? "animate-spin" : ""}`}
                    />
                  </button>
                </div>
              </div>

              {showQuickWireless && (
                <div className="mb-2.5 space-y-1.5 rounded-lg border border-blue-100 bg-blue-50/40 p-2 text-[11px]">
                  <div className="flex gap-1.5">
                    <input
                      type="text"
                      value={quickWirelessAddr}
                      onChange={(e) => setQuickWirelessAddr(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter") void handleQuickWirelessConnect();
                      }}
                      placeholder="IP:端口 (如 192.168.1.50:5555 或 100.x.y.z)"
                      className="min-w-0 flex-1 rounded-md border border-slate-200 bg-white px-2 py-1 font-mono text-[11px] text-slate-800 placeholder:font-sans placeholder:text-slate-400 focus:border-blue-500 focus:outline-none"
                    />
                    <button
                      type="button"
                      disabled={wirelessBusy}
                      onClick={() => void handleQuickWirelessConnect()}
                      className="shrink-0 rounded-md bg-blue-600 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-blue-700 disabled:opacity-50"
                    >
                      连接
                    </button>
                  </div>
                  <div className="flex items-center justify-between text-[10px] text-slate-500">
                    <span>支持局域网无线 ADB 与 Tailscale 虚拟 IP</span>
                    <button
                      type="button"
                      onClick={() => setActiveTab("logs")}
                      className="font-medium text-blue-600 hover:underline"
                    >
                      配对码 / 组网设置 →
                    </button>
                  </div>
                </div>
              )}

              {wirelessNotice && (
                <div
                  className={`mb-2 rounded-lg px-2.5 py-1.5 text-[11px] ${
                    wirelessNotice.ok
                      ? "bg-emerald-50 text-emerald-700"
                      : "bg-rose-50 text-rose-700"
                  }`}
                >
                  {wirelessNotice.text}
                </div>
              )}

              <div className="mb-2.5 flex items-center justify-between rounded-lg bg-slate-50 px-2.5 py-1.5 text-[11px] text-slate-600">
                <span>新接入设备自动加入投屏</span>
                <input
                  type="checkbox"
                  checked={autoJoin}
                  onChange={(e) => setAutoJoin(e.target.checked)}
                  className="h-3.5 w-3.5 accent-blue-600"
                />
              </div>

              <div className="space-y-1.5">
                {devices.length === 0 ? (
                  <div className="rounded-lg border border-dashed border-slate-200 py-4 text-center text-xs text-slate-400">
                    未检测到 USB 或无线 ADB 设备
                  </div>
                ) : (
                  devices.map((dev) => {
                    const connType = dev.connection_type ?? "usb";
                    const isWireless =
                      connType === "lan_wireless" || connType === "tailscale_wireless";
                    return (
                      <div
                        key={dev.serial}
                        onClick={() => setSelectedSerial(dev.serial)}
                        className={`flex cursor-pointer items-center justify-between gap-1.5 rounded-lg border px-2.5 py-2 text-xs transition ${
                          selectedSerial === dev.serial
                            ? "border-blue-400 bg-blue-50/50"
                            : "border-slate-100 hover:bg-slate-50"
                        }`}
                      >
                        <div className="min-w-0 flex-1">
                          <div className="flex items-center gap-1.5">
                            <span className="truncate font-medium text-slate-800">
                              {dev.alias || dev.model || dev.serial}
                            </span>
                            <span
                              className={`shrink-0 rounded px-1 py-0.5 text-[9px] font-medium ${
                                connType === "tailscale_wireless"
                                  ? "bg-indigo-50 text-indigo-700"
                                  : connType === "lan_wireless"
                                    ? "bg-sky-50 text-sky-700"
                                    : "bg-slate-100 text-slate-600"
                              }`}
                            >
                              {connType === "tailscale_wireless"
                                ? "Tailscale"
                                : connType === "lan_wireless"
                                  ? "局域网无线"
                                  : "USB"}
                            </span>
                          </div>
                          <div className="truncate font-mono text-[10px] text-slate-400">
                            {dev.serial} · Android {dev.android_version || "?"}
                            {!isWireless && dev.remote_addr ? ` · Wi-Fi ${dev.remote_addr}` : ""}
                          </div>
                        </div>

                        <div className="flex shrink-0 items-center gap-1">
                          {!isWireless && dev.state === "device" && (
                            <button
                              type="button"
                              disabled={wirelessBusy}
                              onClick={(e) => void handleSwitchDeviceTcpip(dev.serial, e)}
                              title="一键开启无线 TCP/IP (5555) 并自动无线连接"
                              className="rounded p-1 text-slate-400 hover:bg-blue-50 hover:text-blue-600 disabled:opacity-40"
                            >
                              <Wifi className="h-3.5 w-3.5" />
                            </button>
                          )}
                          {isWireless && (
                            <button
                              type="button"
                              disabled={wirelessBusy}
                              onClick={(e) => void handleDisconnectWireless(dev.serial, e)}
                              title="断开此无线 ADB 连接"
                              className="rounded p-1 text-slate-400 hover:bg-rose-50 hover:text-rose-600 disabled:opacity-40"
                            >
                              <Unplug className="h-3.5 w-3.5" />
                            </button>
                          )}
                          <span
                            className={`rounded-full px-2 py-0.5 text-[10px] font-medium ${
                              dev.state === "device"
                                ? "bg-emerald-50 text-emerald-700"
                                : "bg-amber-50 text-amber-700"
                            }`}
                          >
                            {dev.state === "device" ? "已连接" : dev.state}
                          </span>
                        </div>
                      </div>
                    );
                  })
                )}
              </div>
            </section>

            {/* Card 2: AI Task Control & Live Action Stream */}
            <section className="rounded-xl border border-slate-200/80 bg-white p-3.5 shadow-xs">
              <div className="mb-2.5 flex items-center justify-between">
                <div className="flex items-center gap-1.5">
                  <Sparkles className="h-4 w-4 text-blue-600" />
                  <h2 className="text-xs font-semibold text-slate-800">
                    AI 任务控制与实时状态
                  </h2>
                </div>
                <select
                  value={engineMode}
                  disabled={aiRunning}
                  onChange={(e) => setEngineMode(e.target.value as EngineMode)}
                  className="rounded border border-slate-200 bg-slate-50 px-1.5 py-0.5 text-[10px] font-medium text-slate-600 focus:border-blue-400 focus:outline-none"
                  title="选择控制引擎模式（auto 模式仅在 Mobilerun 失败时串行兜底切换 UI-TARS）"
                >
                  <option value="auto">自动兜底 (Mobilerun→UI-TARS)</option>
                  <option value="mobilerun">仅 Mobilerun</option>
                  <option value="ui_tars">仅 UI-TARS (视觉)</option>
                </select>
              </div>

              <div className="mb-2 flex items-center justify-between rounded-lg bg-slate-50 px-2.5 py-1.5 text-[11px] text-slate-600">
                <span className="inline-flex items-center gap-1">
                  <Brain className="h-3.5 w-3.5 text-blue-600" />
                  启用操作记忆检索与沉淀
                  {lastMemoryHits > 0 && (
                    <span className="rounded bg-blue-100 px-1.5 py-0.5 text-[10px] font-semibold text-blue-700">
                      命中 {lastMemoryHits}
                    </span>
                  )}
                </span>
                <input
                  type="checkbox"
                  checked={useMemory}
                  disabled={aiRunning}
                  onChange={(e) => setUseMemory(e.target.checked)}
                  className="h-3.5 w-3.5 accent-blue-600"
                />
              </div>

              <div className="mb-2">
                <input
                  type="text"
                  value={taskInstruction}
                  onChange={(e) => setTaskInstruction(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && !aiRunning && selectedDevice) {
                      void handleToggleAiTask();
                    }
                  }}
                  placeholder="输入自然语言任务，如：打开设置并查看关于手机"
                  disabled={aiRunning}
                  className="w-full rounded-lg border border-slate-200 bg-slate-50/70 px-2.5 py-1.5 text-xs text-slate-800 placeholder:text-slate-400 focus:border-blue-500 focus:bg-white focus:outline-none disabled:opacity-60"
                />
                {taskError && (
                  <p className="mt-1 text-[11px] text-rose-600">{taskError}</p>
                )}
              </div>

              <div className="mb-2.5 flex gap-2">
                <button
                  type="button"
                  disabled={!selectedDevice}
                  onClick={() => void handleToggleAiTask()}
                  className={`flex flex-1 items-center justify-center gap-1.5 rounded-lg px-3 py-2 text-xs font-medium text-white transition disabled:opacity-40 ${
                    aiRunning
                      ? "bg-rose-600 hover:bg-rose-700"
                      : "bg-blue-600 hover:bg-blue-700"
                  }`}
                >
                  {aiRunning ? (
                    <>
                      <Square className="h-3.5 w-3.5" /> 急停任务
                    </>
                  ) : (
                    <>
                      <Play className="h-3.5 w-3.5" /> 一键检测并开始
                    </>
                  )}
                </button>
                <button
                  type="button"
                  disabled={!selectedDevice}
                  onClick={() => void handleDemoOverlay()}
                  title="触发一次示例高亮事件以验证 Canvas/SVG 叠加层"
                  className="rounded-lg border border-slate-200 px-2.5 py-2 text-xs font-medium text-slate-600 hover:bg-slate-50 disabled:opacity-40"
                >
                  测试高亮
                </button>
              </div>

              {aiRunning && activeTaskId && (
                <div className="mb-2.5 flex gap-1.5">
                  <input
                    type="text"
                    value={humanHint}
                    onChange={(e) => setHumanHint(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") {
                        void handleSendHint();
                      }
                    }}
                    placeholder="执行中插入人工提示，如：点右上角跳过..."
                    className="min-w-0 flex-1 rounded-lg border border-amber-200 bg-amber-50/60 px-2.5 py-1.5 text-xs text-slate-800 placeholder:text-slate-400 focus:border-amber-400 focus:bg-white focus:outline-none"
                  />
                  <button
                    type="button"
                    onClick={() => void handleSendHint()}
                    className="shrink-0 rounded-lg bg-amber-500 px-2.5 py-1.5 text-xs font-medium text-white hover:bg-amber-600"
                  >
                    发提示
                  </button>
                </div>
              )}

              <div className="mb-2 rounded-lg bg-slate-50 px-2.5 py-2 text-[11px] text-slate-600">
                <div className="flex justify-between">
                  <span>当前设备</span>
                  <span className="font-medium text-slate-800">
                    {selectedDevice?.model || selectedDevice?.serial || "未选择"}
                  </span>
                </div>
                <div className="mt-1 flex justify-between">
                  <span>分辨率 / Portal</span>
                  <span className="font-mono text-[10px] text-slate-600">
                    {selectedDevice?.resolution || "—"} ·{" "}
                    {selectedDevice?.portal?.installed ? "Portal 就绪" : "待安装"}
                  </span>
                </div>
              </div>

              <div className="max-h-32 space-y-1 overflow-y-auto rounded-lg border border-slate-100 bg-slate-50/50 p-2 text-[11px]">
                {actionLogs.length === 0 ? (
                  <div className="py-2 text-center text-slate-400">
                    暂无 AI 操作步骤流（可点击「测试高亮」验证）
                  </div>
                ) : (
                  actionLogs.map((ev, idx) => (
                    <div
                      key={`${ev.task_id}-${ev.step}-${idx}`}
                      className="flex items-start gap-1.5 text-slate-600"
                    >
                      <Activity className="mt-0.5 h-3 w-3 shrink-0 text-blue-500" />
                      <span className="truncate">
                        [{ev.action_type}] {ev.description}
                      </span>
                    </div>
                  ))
                )}
              </div>
            </section>

            {/* Card 3: Scrcpy Quality Controls */}
            <section className="rounded-xl border border-slate-200/80 bg-white p-3.5 shadow-xs">
              <div className="mb-3 flex items-center gap-1.5">
                <Sliders className="h-4 w-4 text-blue-600" />
                <h2 className="text-xs font-semibold text-slate-800">投屏与画质控制</h2>
              </div>

              <div className="space-y-3 text-[11px]">
                <div className="rounded-lg bg-slate-50 p-2.5">
                  <div className="mb-1.5 flex items-center justify-between text-slate-600">
                    <span>传输通道 (1A 双通道)</span>
                    <button
                      type="button"
                      onClick={() => setActiveTab("logs")}
                      className="text-[10px] font-medium text-blue-600 hover:underline"
                    >
                      虚拟屏配对/解锁 →
                    </button>
                  </div>
                  <div className="grid grid-cols-3 gap-1">
                    {[
                      { label: "自动 (1A)", val: "auto" as const },
                      { label: "虚拟屏", val: "dd_remote_virtual" as const },
                      { label: "Scrcpy", val: "scrcpy_adb" as const },
                    ].map((opt) => {
                      const currentPref =
                        selectedDevice?.transport?.preferred_mode ?? "auto";
                      return (
                        <button
                          key={opt.val}
                          type="button"
                          disabled={!selectedDevice}
                          onClick={() => void handleQuickTransportMode(opt.val)}
                          className={`rounded-md py-1 font-medium transition disabled:opacity-40 ${
                            currentPref === opt.val
                              ? "bg-blue-600 text-white"
                              : "bg-white text-slate-600 hover:bg-slate-200/70"
                          }`}
                        >
                          {opt.label}
                        </button>
                      );
                    })}
                  </div>
                  {selectedDevice?.transport && (
                    <div className="mt-1.5 truncate text-[10px] text-slate-500" title={selectedDevice.transport.detail}>
                      当前生效：
                      {selectedDevice.transport.active_channel === "dd_remote_virtual"
                        ? `DD-Remote 虚拟屏 (#${selectedDevice.transport.active_display_id})`
                        : "Scrcpy/ADB 物理屏 (#0)"}
                      {selectedDevice.transport.fallback_active ? " · 自动回退保护" : ""}
                    </div>
                  )}
                </div>

                <div>
                  <div className="mb-1 flex justify-between text-slate-600">
                    <span>分辨率长边</span>
                    <span className="font-mono text-slate-800">
                      {scrcpyConfig.max_size === 0 ? "自动" : `${scrcpyConfig.max_size}px`}
                    </span>
                  </div>
                  <div className="grid grid-cols-4 gap-1">
                    {[
                      { label: "自动", val: 0 },
                      { label: "720", val: 720 },
                      { label: "1080", val: 1080 },
                      { label: "原始", val: 2400 },
                    ].map((opt) => (
                      <button
                        key={opt.label}
                        type="button"
                        onClick={() =>
                          setScrcpyConfig((c) => ({ ...c, max_size: opt.val }))
                        }
                        className={`rounded-md py-1 font-medium transition ${
                          scrcpyConfig.max_size === opt.val
                            ? "bg-blue-600 text-white"
                            : "bg-slate-100 text-slate-600 hover:bg-slate-200"
                        }`}
                      >
                        {opt.label}
                      </button>
                    ))}
                  </div>
                </div>

                <div>
                  <div className="mb-1 flex justify-between text-slate-600">
                    <span>帧率上限</span>
                    <span className="font-mono text-slate-800">
                      {scrcpyConfig.max_fps === 0 ? "跟随手机" : `${scrcpyConfig.max_fps} FPS`}
                    </span>
                  </div>
                  <div className="grid grid-cols-4 gap-1">
                    {[
                      { label: "自动", val: 0 },
                      { label: "15", val: 15 },
                      { label: "30", val: 30 },
                      { label: "60", val: 60 },
                    ].map((opt) => (
                      <button
                        key={opt.label}
                        type="button"
                        onClick={() =>
                          setScrcpyConfig((c) => ({ ...c, max_fps: opt.val }))
                        }
                        className={`rounded-md py-1 font-medium transition ${
                          scrcpyConfig.max_fps === opt.val
                            ? "bg-blue-600 text-white"
                            : "bg-slate-100 text-slate-600 hover:bg-slate-200"
                        }`}
                      >
                        {opt.label}
                      </button>
                    ))}
                  </div>
                </div>

                <div>
                  <div className="mb-1 flex justify-between text-slate-600">
                    <span>码率 / 编码格式</span>
                    <span className="font-mono text-slate-800">
                      {scrcpyConfig.bit_rate} · {scrcpyConfig.video_codec.toUpperCase()}
                    </span>
                  </div>
                  <div className="grid grid-cols-3 gap-1">
                    {["2M", "4M", "8M"].map((rate) => (
                      <button
                        key={rate}
                        type="button"
                        onClick={() =>
                          setScrcpyConfig((c) => ({ ...c, bit_rate: rate }))
                        }
                        className={`rounded-md py-1 font-medium transition ${
                          scrcpyConfig.bit_rate === rate
                            ? "bg-blue-600 text-white"
                            : "bg-slate-100 text-slate-600 hover:bg-slate-200"
                        }`}
                      >
                        {rate}
                      </button>
                    ))}
                  </div>
                </div>
              </div>
            </section>
          </aside>

          {/* Right Main Workspace: Toolbar + 4-Column Multi-Device Grid */}
          <main className="flex min-w-0 flex-1 flex-col overflow-hidden rounded-xl border border-slate-200/80 bg-white shadow-xs">
            {/* Mirroring Toolbar */}
            <div className="flex items-center justify-between border-b border-slate-100 px-4 py-2.5 text-xs">
              <div className="text-slate-500">
                支持鼠标点击画面直接操控手机，或使用底部虚拟导航键
              </div>
              <div className="flex items-center gap-3">
                <span className="rounded-md bg-slate-100 px-2 py-1 text-[11px] font-medium text-slate-600">
                  实时流 {devices.length} 路
                </span>
                <div className="flex items-center gap-1">
                  <button
                    type="button"
                    disabled={page <= 1}
                    onClick={() => setPage((p) => Math.max(1, p - 1))}
                    className="rounded p-1 text-slate-500 hover:bg-slate-100 disabled:opacity-30"
                  >
                    <ChevronLeft className="h-4 w-4" />
                  </button>
                  <span className="px-1.5 font-mono text-[11px] text-slate-600">
                    {page} / {totalPages}
                  </span>
                  <button
                    type="button"
                    disabled={page >= totalPages}
                    onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                    className="rounded p-1 text-slate-500 hover:bg-slate-100 disabled:opacity-30"
                  >
                    <ChevronRight className="h-4 w-4" />
                  </button>
                </div>
              </div>
            </div>

            {/* 4-Column Multi-Device Grid (Scrollable, Never Compresses Slot Size) */}
            <div className="min-h-0 flex-1 overflow-auto bg-[#F8FAFC] p-3">
              <div className="grid min-w-[1080px] grid-cols-4 items-start gap-3">
                {pagedSlots.map(({ slotIndex, device }) =>
                  device ? (
                    <DeviceScreenCard
                      key={device.serial}
                      slotIndex={slotIndex}
                      device={device}
                      backendUrl={backendUrl}
                      scrcpyConfig={scrcpyConfig}
                      selected={selectedSerial === device.serial}
                      onSelect={setSelectedSerial}
                      onActionEvent={handleActionEvent}
                    />
                  ) : (
                    <div
                      key={`empty-${slotIndex}`}
                      className="flex flex-col overflow-hidden rounded-xl border border-dashed border-slate-200 bg-white/70"
                    >
                      <div className="flex items-center justify-between border-b border-slate-100 px-3 py-2">
                        <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[11px] font-medium text-slate-500">
                          分区 {slotIndex + 1}
                        </span>
                        <span className="text-[10px] text-slate-400">未连接</span>
                      </div>
                      <div className="flex aspect-[9/20] w-full flex-col items-center justify-center text-slate-400">
                        <span className="text-xs">空闲分区</span>
                        <span className="mt-1 text-[11px] text-slate-300">
                          接入 USB 设备后自动填充
                        </span>
                      </div>
                      <div className="grid grid-cols-4 divide-x divide-slate-200/60 border-t border-slate-100 bg-slate-50/50 text-[11px] text-slate-300">
                        <button
                          type="button"
                          disabled
                          title="返回上一步 (Back)"
                          className="flex cursor-not-allowed items-center justify-center gap-1 py-2"
                        >
                          <ChevronLeft className="h-3.5 w-3.5" />
                          <span>返回</span>
                        </button>
                        <button
                          type="button"
                          disabled
                          title="返回主页 (Home)"
                          className="flex cursor-not-allowed items-center justify-center gap-1 py-2"
                        >
                          <Circle className="h-3 w-3" />
                          <span>主页</span>
                        </button>
                        <button
                          type="button"
                          disabled
                          title="打开任务管理 (Recents)"
                          className="flex cursor-not-allowed items-center justify-center gap-1 py-2"
                        >
                          <Square className="h-3 w-3" />
                          <span>多任务</span>
                        </button>
                        <button
                          type="button"
                          disabled
                          title="电源键"
                          className="flex cursor-not-allowed items-center justify-center gap-1 py-2"
                        >
                          <Power className="h-3 w-3" />
                          <span>电源</span>
                        </button>
                      </div>
                    </div>
                  ),
                )}
              </div>
            </div>
          </main>
        </div>
      ) : activeTab === "agent" ? (
        <SocialWorkbenchPanel
          backendUrl={backendUrl}
          devices={devices}
          onUseInstruction={handleApplyInstructionFromTab}
          onGovernanceChanged={() => void refreshAll()}
        />
      ) : activeTab === "workshop" ? (
        <ProductionWorkshopPanel
          baseUrl={backendUrl}
          accounts={socialAccounts}
          selectedAccountId={selectedSocialAccountId}
          onSelectAccount={setSelectedSocialAccountId}
        />
      ) : activeTab === "workflow" ? (
        <ScheduleAndAuditPanel
          backendUrl={backendUrl}
          devices={devices}
          onRerunInstruction={handleApplyInstructionFromTab}
          onSchedulerChanged={() => void refreshAll()}
        />
      ) : (
        <div className="flex-1 space-y-3 overflow-auto p-4">
          <ConstitutionEditorPanel backendUrl={backendUrl} />
          <NetworkConfigPanel
            backendUrl={backendUrl}
            onDevicesChanged={() => void refreshAll()}
          />
          <VirtualDisplayPanel
            backendUrl={backendUrl}
            devices={devices}
            selectedSerial={selectedSerial}
            onSelectSerial={setSelectedSerial}
            onTransportChanged={() => void refreshAll()}
          />
          <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
            <PerceptionAndChannelConfigPanel
              backendUrl={backendUrl}
              devices={devices}
            />
          </div>
          <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
            <h2 className="mb-2 text-sm font-semibold text-slate-800">
              后端子进程与系统日志（{backendUrl}）
            </h2>
            <pre className="max-h-[45vh] overflow-auto rounded-lg bg-slate-950 p-3 font-mono text-xs text-slate-200">
              {backendLogs.length > 0
                ? backendLogs.join("\n")
                : "暂无子进程输出（浏览器直接访问模式请查看运行 uvicorn 的终端输出）。"}
            </pre>
          </div>
        </div>
      )}
    </div>
  );
}
