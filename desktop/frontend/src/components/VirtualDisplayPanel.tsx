import { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  KeyRound,
  Layers,
  Lock,
  Play,
  RefreshCw,
  Save,
  ShieldCheck,
  Smartphone,
} from "lucide-react";
import type {
  DeviceInfo,
  DeviceTransportStatus,
  TransportChannel,
} from "../types/api";
import {
  fetchDeviceTransport,
  launchOnDeviceTransport,
  pairDeviceDDRemote,
  unlockDeviceDDRemote,
  updateDeviceTransportConfig,
} from "../lib/api";

interface VirtualDisplayPanelProps {
  backendUrl: string;
  devices: DeviceInfo[];
  selectedSerial: string | null;
  onSelectSerial: (serial: string) => void;
  onTransportChanged: () => void;
}

function channelLabel(ch: TransportChannel): string {
  switch (ch) {
    case "dd_remote_virtual":
      return "DD-Remote 独立虚拟屏 (2B)";
    case "scrcpy_adb":
      return "Scrcpy / ADB 物理屏";
    case "auto":
      return "自动双通道 (1A)";
  }
}

const STANDALONE_OPTION = "__standalone_dd__";

export function VirtualDisplayPanel({
  backendUrl,
  devices,
  selectedSerial,
  onSelectSerial,
  onTransportChanged,
}: VirtualDisplayPanelProps) {
  const [standaloneMode, setStandaloneMode] = useState<boolean>(
    devices.length === 0,
  );
  const activeSerial = standaloneMode
    ? ""
    : selectedSerial || devices[0]?.serial || "";
  const [status, setStatus] = useState<DeviceTransportStatus | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [busy, setBusy] = useState<boolean>(false);

  const [preferredMode, setPreferredMode] = useState<TransportChannel>("auto");
  const [hostInput, setHostInput] = useState<string>("");
  const [portInput, setPortInput] = useState<number>(47820);
  const [useAdbForward, setUseAdbForward] = useState<boolean>(false);
  const [boundDisplayInput, setBoundDisplayInput] = useState<string>("");

  const [pairCode, setPairCode] = useState<string>("");
  const [expectedSpki, setExpectedSpki] = useState<string>("");
  const [unlockPassword, setUnlockPassword] = useState<string>("");
  const [launchTarget, setLaunchTarget] = useState<string>("com.android.settings");
  const [feedback, setFeedback] = useState<{ ok: boolean; text: string } | null>(
    null,
  );

  const applyStatusToForm = (st: DeviceTransportStatus) => {
    setStatus(st);
    setPreferredMode(st.config.preferred_mode);
    setHostInput(st.config.host ?? "");
    setPortInput(st.config.port || 47820);
    setUseAdbForward(st.config.use_adb_forward);
    setBoundDisplayInput(
      st.config.bound_display_id && st.config.bound_display_id > 0
        ? String(st.config.bound_display_id)
        : "",
    );
  };

  const loadTransport = useCallback(
    async (probe = false) => {
      if (!activeSerial) {
        setStatus(null);
        return;
      }
      setLoading(true);
      try {
        const st = await fetchDeviceTransport(backendUrl, activeSerial, probe);
        applyStatusToForm(st);
      } catch (err) {
        setFeedback({
          ok: false,
          text:
            err instanceof Error ? err.message : "加载虚拟屏传输通道状态失败",
        });
      } finally {
        setLoading(false);
      }
    },
    [activeSerial, backendUrl],
  );

  useEffect(() => {
    void loadTransport(false);
  }, [loadTransport]);

  const resolveTargetSerial = (): string | null => {
    if (!standaloneMode) {
      return activeSerial || null;
    }
    const cleanHost = hostInput.trim();
    if (!cleanHost) return null;
    const cleanPort = Math.min(65535, Math.max(1, Math.trunc(portInput || 47820)));
    return `ddremote:${cleanHost}:${cleanPort}`;
  };

  const handleSaveConfig = async () => {
    const targetSerial = resolveTargetSerial();
    if (!targetSerial) {
      setFeedback({ ok: false, text: "请先填写 DD-Remote 主机 IP 地址" });
      return;
    }
    setBusy(true);
    setFeedback(null);
    try {
      const parsedDisplay = boundDisplayInput.trim()
        ? Number(boundDisplayInput.trim())
        : null;
      const res = await updateDeviceTransportConfig(backendUrl, targetSerial, {
        preferred_mode: standaloneMode ? "dd_remote_virtual" : preferredMode,
        host: hostInput.trim() || null,
        port: Math.min(65535, Math.max(1, Math.trunc(portInput || 47820))),
        use_adb_forward: standaloneMode ? false : useAdbForward,
        bound_display_id:
          parsedDisplay && Number.isFinite(parsedDisplay) && parsedDisplay > 0
            ? Math.trunc(parsedDisplay)
            : null,
      });
      applyStatusToForm(res.status);
      setFeedback({ ok: res.success, text: res.message });
      if (standaloneMode) {
        setStandaloneMode(false);
        onSelectSerial(targetSerial);
      }
      onTransportChanged();
    } catch (err) {
      setFeedback({
        ok: false,
        text: err instanceof Error ? err.message : "保存通道配置失败",
      });
    } finally {
      setBusy(false);
    }
  };

  const handlePair = async () => {
    const targetSerial = resolveTargetSerial();
    if (!targetSerial) {
      setFeedback({
        ok: false,
        text: "独立 DD-Remote 模式请先填写手机的 Tailscale 或局域网 IP 地址",
      });
      return;
    }
    if (!pairCode.trim()) {
      setFeedback({ ok: false, text: "请输入手机 DD-Remote 显示的 6 位配对码" });
      return;
    }
    setBusy(true);
    setFeedback(null);
    try {
      const res = await pairDeviceDDRemote(backendUrl, targetSerial, {
        code: pairCode.trim(),
        host: hostInput.trim() || null,
        port: portInput || 47820,
        use_adb_forward: standaloneMode ? false : useAdbForward,
        expected_spki_sha256: expectedSpki.trim() || null,
      });
      applyStatusToForm(res.status);
      setFeedback({ ok: res.success, text: res.message });
      if (res.success) {
        setPairCode("");
        if (standaloneMode) {
          setStandaloneMode(false);
          onSelectSerial(targetSerial);
        }
        onTransportChanged();
      }
    } catch (err) {
      setFeedback({
        ok: false,
        text: err instanceof Error ? err.message : "DD-Remote 配对失败",
      });
    } finally {
      setBusy(false);
    }
  };

  const handleUnlock = async () => {
    if (!activeSerial) return;
    if (!unlockPassword.trim()) {
      setFeedback({ ok: false, text: "请输入手机设置的 DD-Remote 访问密码" });
      return;
    }
    setBusy(true);
    setFeedback(null);
    try {
      const res = await unlockDeviceDDRemote(backendUrl, activeSerial, {
        password: unlockPassword,
      });
      applyStatusToForm(res.status);
      setFeedback({ ok: res.success, text: res.message });
      if (res.success) {
        setUnlockPassword("");
        onTransportChanged();
      }
    } catch (err) {
      setFeedback({
        ok: false,
        text: err instanceof Error ? err.message : "DD-Remote 解锁失败",
      });
    } finally {
      setBusy(false);
    }
  };

  const handleLaunchOnVirtual = async () => {
    if (!activeSerial || !launchTarget.trim()) return;
    setBusy(true);
    setFeedback(null);
    try {
      const res = await launchOnDeviceTransport(backendUrl, activeSerial, {
        component_or_package: launchTarget.trim(),
      });
      applyStatusToForm(res.status);
      setFeedback({ ok: res.success, text: res.message });
    } catch (err) {
      setFeedback({
        ok: false,
        text: err instanceof Error ? err.message : "启动应用失败",
      });
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="rounded-xl border border-slate-200/80 bg-white p-4 shadow-xs">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Layers className="h-4 w-4 text-violet-600" />
          <h2 className="text-sm font-semibold text-slate-800">
            双通道传输与 DD-Remote 虚拟屏桥接（1A + 2B · 纯 Python 协议层）
          </h2>
          <span className="rounded-full bg-violet-50 px-2 py-0.5 text-[10px] font-medium text-violet-700">
            Android 13+ 锁屏虚拟屏 · 低版本自动回退 Scrcpy
          </span>
        </div>

        <div className="flex items-center gap-2">
          <div className="flex items-center gap-1.5 text-xs">
            <Smartphone className="h-3.5 w-3.5 text-slate-400" />
            <select
              value={standaloneMode ? STANDALONE_OPTION : activeSerial}
              onChange={(e) => {
                if (e.target.value === STANDALONE_OPTION) {
                  setStandaloneMode(true);
                  setUseAdbForward(false);
                  setPreferredMode("dd_remote_virtual");
                  setStatus(null);
                } else {
                  setStandaloneMode(false);
                  onSelectSerial(e.target.value);
                }
              }}
              className="rounded-lg border border-slate-200 bg-slate-50 px-2 py-1 text-xs text-slate-800 focus:border-blue-500 focus:outline-none"
            >
              <option value={STANDALONE_OPTION}>
                + 独立 DD-Remote 直连（无需无线 ADB）
              </option>
              {devices.map((d) => (
                <option key={d.serial} value={d.serial}>
                  {d.alias || d.model || d.serial} ({d.serial})
                </option>
              ))}
            </select>
          </div>

          <button
            type="button"
            disabled={!activeSerial || loading}
            onClick={() => void loadTransport(true)}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 text-xs text-slate-600 hover:bg-slate-50 disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            探测虚拟屏状态
          </button>
        </div>
      </div>

      {feedback && (
        <div
          className={`mb-3 flex items-center justify-between rounded-lg border px-3 py-2 text-xs ${
            feedback.ok
              ? "border-emerald-200 bg-emerald-50 text-emerald-800"
              : "border-rose-200 bg-rose-50 text-rose-800"
          }`}
        >
          <span>{feedback.text}</span>
          <button
            type="button"
            onClick={() => setFeedback(null)}
            className="ml-3 text-[11px] underline opacity-75 hover:opacity-100"
          >
            关闭
          </button>
        </div>
      )}

      {!activeSerial && !standaloneMode ? (
        <div className="rounded-lg border border-dashed border-slate-200 py-6 text-center text-xs text-slate-400">
          请选择设备或切换至「+ 独立 DD-Remote 直连（无需无线 ADB）」直接配对
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
          {/* Left Column: Live Channel Resolution & Transport Mode Config */}
          <div className="space-y-3">
            {status && (
              <div
                className={`rounded-lg border p-3 text-xs ${
                  status.active_channel === "dd_remote_virtual"
                    ? "border-violet-200 bg-violet-50/70 text-violet-950"
                    : status.fallback_active
                      ? "border-amber-200 bg-amber-50/70 text-amber-950"
                      : "border-emerald-200 bg-emerald-50/70 text-emerald-950"
                }`}
              >
                <div className="flex items-start gap-2">
                  {status.active_channel === "dd_remote_virtual" ? (
                    <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-violet-600" />
                  ) : status.fallback_active ? (
                    <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
                  ) : (
                    <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />
                  )}
                  <div className="min-w-0 flex-1 space-y-1">
                    <div className="flex flex-wrap items-center gap-2 font-semibold">
                      <span>当前生效：{channelLabel(status.active_channel)}</span>
                      <span className="rounded bg-white/80 px-1.5 py-0.5 font-mono text-[10px]">
                        displayId={status.active_display_id}
                      </span>
                      {status.active_resolution && (
                        <span className="rounded bg-white/80 px-1.5 py-0.5 font-mono text-[10px]">
                          {status.active_resolution}
                        </span>
                      )}
                    </div>
                    <p className="text-[11px] leading-relaxed opacity-90">
                      {status.detail}
                    </p>
                    <div className="flex flex-wrap gap-x-3 gap-y-1 pt-0.5 font-mono text-[10px] opacity-80">
                      <span>
                        系统: {status.android_13_plus ? "Android 13+" : "Android < 13"}
                        {status.sdk_int ? ` (SDK ${status.sdk_int})` : ""}
                      </span>
                      <span>
                        物理屏: {status.screen_locked ? "已锁屏" : "亮屏"}
                      </span>
                      <span>
                        DD-Remote:{" "}
                        {status.dd_remote_unlocked
                          ? "已解锁就绪"
                          : status.dd_remote_paired
                            ? "已配对待解锁"
                            : status.dd_remote_installed
                              ? "已安装待配对"
                              : "未安装"}
                      </span>
                    </div>
                    {status.spki_sha256 && (
                      <div className="truncate font-mono text-[10px] opacity-80">
                        <ShieldCheck className="mr-1 inline h-3 w-3" />
                        TLS SPKI SHA-256: {status.spki_sha256}
                      </div>
                    )}
                  </div>
                </div>
              </div>
            )}

            <div className="space-y-2.5 rounded-lg bg-slate-50 p-3 text-xs">
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="mb-1 block text-[11px] font-medium text-slate-600">
                    通道选择策略 (1A)
                  </label>
                  <select
                    value={preferredMode}
                    onChange={(e) =>
                      setPreferredMode(e.target.value as TransportChannel)
                    }
                    className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-800 focus:border-blue-500 focus:outline-none"
                  >
                    <option value="auto">自动双通道 (Android 13+ 优先虚拟屏)</option>
                    <option value="dd_remote_virtual">
                      优先 DD-Remote 虚拟屏 (不满足时安全回退)
                    </option>
                    <option value="scrcpy_adb">
                      固定 Scrcpy / ADB 物理屏 (displayId=0)
                    </option>
                  </select>
                </div>

                <div>
                  <label className="mb-1 block text-[11px] font-medium text-slate-600">
                    指定虚拟屏 displayId (可选)
                  </label>
                  <input
                    type="number"
                    min={1}
                    value={boundDisplayInput}
                    onChange={(e) => setBoundDisplayInput(e.target.value)}
                    placeholder="留空自动识别 DD-Remote 虚拟屏"
                    className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 font-mono text-xs text-slate-800 placeholder:font-sans placeholder:text-slate-400 focus:border-blue-500 focus:outline-none"
                  />
                </div>
              </div>

              <div className="grid grid-cols-3 gap-2">
                <div className="col-span-2">
                  <label className="mb-1 block text-[11px] font-medium text-slate-600">
                    DD-Remote 主机地址 (留空自动从无线 ADB 解析)
                  </label>
                  <input
                    type="text"
                    value={hostInput}
                    onChange={(e) => setHostInput(e.target.value)}
                    placeholder="如 192.168.31.178 或 100.x.y.z"
                    className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 font-mono text-xs text-slate-800 placeholder:font-sans placeholder:text-slate-400 focus:border-blue-500 focus:outline-none"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-[11px] font-medium text-slate-600">
                    TLS 端口
                  </label>
                  <input
                    type="number"
                    min={1}
                    max={65535}
                    value={portInput}
                    onChange={(e) => setPortInput(Number(e.target.value) || 47820)}
                    className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 font-mono text-xs text-slate-800 focus:border-blue-500 focus:outline-none"
                  />
                </div>
              </div>

              <label className="flex items-center justify-between rounded-lg bg-white px-2.5 py-1.5">
                <span className="text-[11px] text-slate-700">
                  优先通过 ADB 端口转发直通 `127.0.0.1:47820`（仅 USB 设备建议开启；无线/Tailscale 请关闭直连 IP）
                </span>
                <input
                  type="checkbox"
                  disabled={standaloneMode}
                  checked={standaloneMode ? false : useAdbForward}
                  onChange={(e) => setUseAdbForward(e.target.checked)}
                  className="h-3.5 w-3.5 accent-blue-600 disabled:opacity-40"
                />
              </label>

              <div className="flex items-center justify-between pt-1">
                <span className="text-[11px] text-slate-400">
                  已发现活动虚拟屏：{status?.virtual_displays.length ?? 0} 个
                </span>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void handleSaveConfig()}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-blue-700 disabled:opacity-50"
                >
                  <Save className="h-3.5 w-3.5" />
                  保存通道配置
                </button>
              </div>
            </div>
          </div>

          {/* Right Column: DD-Remote Pairing, Password Unlock & Virtual Display App Launcher */}
          <div className="space-y-3">
            <div className="rounded-lg bg-slate-50 p-3 text-xs">
              <div className="mb-1.5 flex items-center gap-1.5 font-medium text-slate-700">
                <KeyRound className="h-3.5 w-3.5 text-violet-600" />
                步骤 1：DD-Remote 一次性配对码配对（固定 TLS 公钥防中间人）
              </div>
              <div className="space-y-2">
                <div className="flex gap-2">
                  <input
                    type="text"
                    value={pairCode}
                    onChange={(e) => setPairCode(e.target.value)}
                    placeholder="手机 DD-Remote 6 位配对码"
                    className="w-44 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 font-mono text-xs text-slate-800 placeholder:font-sans placeholder:text-slate-400 focus:border-blue-500 focus:outline-none"
                  />
                  <input
                    type="text"
                    value={expectedSpki}
                    onChange={(e) => setExpectedSpki(e.target.value)}
                    placeholder="可选：64 位 SPKI SHA-256 指纹核对"
                    className="min-w-0 flex-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 font-mono text-xs text-slate-800 placeholder:font-sans placeholder:text-slate-400 focus:border-blue-500 focus:outline-none"
                  />
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handlePair()}
                    className="shrink-0 rounded-lg bg-violet-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-violet-700 disabled:opacity-50"
                  >
                    配对
                  </button>
                </div>
              </div>
            </div>

            <div className="rounded-lg bg-slate-50 p-3 text-xs">
              <div className="mb-1.5 flex items-center gap-1.5 font-medium text-slate-700">
                <Lock className="h-3.5 w-3.5 text-blue-600" />
                步骤 2：解锁 DD-Remote 访问密码（获取 `X-DD-Unlock` 会话授权）
              </div>
              <div className="flex gap-2">
                <input
                  type="password"
                  value={unlockPassword}
                  onChange={(e) => setUnlockPassword(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") void handleUnlock();
                  }}
                  placeholder="输入手机端设置的 6~64 位访问密码"
                  className="min-w-0 flex-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-800 placeholder:text-slate-400 focus:border-blue-500 focus:outline-none"
                />
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void handleUnlock()}
                  className="shrink-0 rounded-lg bg-blue-600 px-3.5 py-1.5 text-xs font-medium text-white hover:bg-blue-700 disabled:opacity-50"
                >
                  解锁虚拟屏
                </button>
              </div>
            </div>

            <div className="rounded-lg bg-slate-50 p-3 text-xs">
              <div className="mb-1.5 flex items-center justify-between font-medium text-slate-700">
                <span className="inline-flex items-center gap-1.5">
                  <Play className="h-3.5 w-3.5 text-emerald-600" />
                  投送应用至当前通道屏幕（displayId={status?.active_display_id ?? 0}）
                </span>
              </div>
              <div className="flex gap-2">
                <input
                  type="text"
                  value={launchTarget}
                  onChange={(e) => setLaunchTarget(e.target.value)}
                  placeholder="包名或组件，如 com.android.settings"
                  className="min-w-0 flex-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 font-mono text-xs text-slate-800 placeholder:font-sans placeholder:text-slate-400 focus:border-blue-500 focus:outline-none"
                />
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void handleLaunchOnVirtual()}
                  className="shrink-0 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-emerald-700 disabled:opacity-50"
                >
                  启动应用
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </section>
  );
}
