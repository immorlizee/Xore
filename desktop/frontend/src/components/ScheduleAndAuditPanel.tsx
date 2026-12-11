import { useCallback, useEffect, useState } from "react";
import {
  Clock,
  FileSearch,
  History,
  Pause,
  Play,
  Plus,
  RefreshCw,
  Trash2,
} from "lucide-react";
import type {
  AuditLogEntry,
  DeviceInfo,
  SchedulerStatus,
  SocialAccount,
  TimeSlotRule,
} from "../types/api";
import {
  checkSchedulerSlot,
  fetchAuditLogs,
  fetchSchedulerStatus,
  fetchSocialAccounts,
  pauseScheduler,
  resumeScheduler,
  updateSchedulerSlots,
} from "../lib/api";
import { TaskHistoryPanel } from "./TaskHistoryPanel";

interface ScheduleAndAuditPanelProps {
  backendUrl: string;
  devices: DeviceInfo[];
  onRerunInstruction: (instruction: string) => void;
  onSchedulerChanged?: () => void;
}

export function ScheduleAndAuditPanel({
  backendUrl,
  devices,
  onRerunInstruction,
  onSchedulerChanged,
}: ScheduleAndAuditPanelProps) {
  const [subView, setSubView] = useState<"audit_schedule" | "task_history">("audit_schedule");
  const [accounts, setAccounts] = useState<SocialAccount[]>([]);
  const [scheduler, setScheduler] = useState<SchedulerStatus | null>(null);
  const [logs, setLogs] = useState<AuditLogEntry[]>([]);
  const [filterAccount, setFilterAccount] = useState<string>("");
  const [filterDevice, setFilterDevice] = useState<string>("");
  const [loading, setLoading] = useState<boolean>(false);
  const [notice, setNotice] = useState<{ ok: boolean; text: string } | null>(null);

  // New slot inputs
  const [slotAccount, setSlotAccount] = useState<string>("");
  const [slotDevice, setSlotDevice] = useState<string>("c4afe37a");
  const [slotStart, setSlotStart] = useState<string>("09:00");
  const [slotEnd, setSlotEnd] = useState<string>("11:00");
  const [slotCooldown, setSlotCooldown] = useState<number>(20);
  const [probeTime, setProbeTime] = useState<string>("09:30");

  const loadAll = useCallback(async () => {
    setLoading(true);
    try {
      const [accList, sched, auditList] = await Promise.all([
        fetchSocialAccounts(backendUrl),
        fetchSchedulerStatus(backendUrl),
        fetchAuditLogs(backendUrl, {
          account_id: filterAccount || undefined,
          device_serial: filterDevice || undefined,
          limit: 100,
        }),
      ]);
      setAccounts(accList);
      setScheduler(sched);
      setLogs(auditList);
      setSlotAccount((prev) => prev || accList[0]?.account_id || "");
    } catch (err) {
      setNotice({
        ok: false,
        text: err instanceof Error ? err.message : "加载排班与审计日志失败",
      });
    } finally {
      setLoading(false);
    }
  }, [backendUrl, filterAccount, filterDevice]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const handleTogglePause = async () => {
    if (!scheduler) return;
    setNotice(null);
    try {
      const next = scheduler.paused
        ? await resumeScheduler(backendUrl)
        : await pauseScheduler(backendUrl);
      setScheduler(next);
      setNotice({
        ok: true,
        text: next.paused ? "已暂停全局后台排班调度" : "已恢复全局后台排班调度",
      });
      onSchedulerChanged?.();
    } catch (err) {
      setNotice({
        ok: false,
        text: err instanceof Error ? err.message : "切换排班状态失败",
      });
    }
  };

  const handleAddSlot = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!scheduler || !slotAccount || !slotDevice.trim()) return;
    setNotice(null);
    const nextSlot: TimeSlotRule = {
      slot_id: `slot_${Date.now()}`,
      account_id: slotAccount,
      device_serial: slotDevice.trim(),
      start_time: slotStart,
      end_time: slotEnd,
      cooldown_minutes: slotCooldown,
      enabled: true,
    };
    try {
      const updated = await updateSchedulerSlots(backendUrl, [
        ...scheduler.slots,
        nextSlot,
      ]);
      setScheduler(updated);
      setNotice({
        ok: true,
        text: `已添加错峰排班：${slotAccount} @ ${slotDevice} (${slotStart}~${slotEnd})`,
      });
    } catch (err) {
      setNotice({
        ok: false,
        text: err instanceof Error ? err.message : "保存错峰时间片失败",
      });
    }
  };

  const handleRemoveSlot = async (slotId: string) => {
    if (!scheduler) return;
    setNotice(null);
    try {
      const updated = await updateSchedulerSlots(
        backendUrl,
        scheduler.slots.filter((s) => s.slot_id !== slotId),
      );
      setScheduler(updated);
    } catch (err) {
      setNotice({
        ok: false,
        text: err instanceof Error ? err.message : "删除时间片失败",
      });
    }
  };

  const handleProbeSlot = async () => {
    if (!slotAccount || !slotDevice.trim()) return;
    setNotice(null);
    try {
      const res = await checkSchedulerSlot(backendUrl, {
        account_id: slotAccount,
        device_serial: slotDevice.trim(),
        now_hhmm: probeTime,
      });
      setNotice({
        ok: res.allowed,
        text: `[${probeTime} 互斥锁试检] ${res.allowed ? "✅ 允许执行" : "⛔ 拦截"}：${res.reason}`,
      });
    } catch (err) {
      setNotice({
        ok: false,
        text: err instanceof Error ? err.message : "试检失败",
      });
    }
  };

  if (subView === "task_history") {
    return (
      <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
        <div className="flex items-center gap-1.5 border-b border-slate-200 bg-white px-4 py-2">
          <button
            type="button"
            onClick={() => setSubView("audit_schedule")}
            className="rounded-lg px-3 py-1 text-xs font-medium text-slate-600 hover:bg-slate-100"
          >
            错峰排班与全链路归属审计
          </button>
          <button
            type="button"
            onClick={() => setSubView("task_history")}
            className="rounded-lg bg-blue-50 px-3 py-1 text-xs font-medium text-blue-700"
          >
            端侧指令历史记录
          </button>
        </div>
        <TaskHistoryPanel backendUrl={backendUrl} onRerunInstruction={onRerunInstruction} />
      </div>
    );
  }

  return (
    <div className="flex-1 space-y-3 overflow-auto p-4">
      {/* Header Switcher */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-white px-4 py-3 shadow-xs">
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setSubView("audit_schedule")}
            className="inline-flex items-center gap-1.5 rounded-lg bg-blue-50 px-3 py-1.5 text-xs font-semibold text-blue-700"
          >
            <FileSearch className="h-3.5 w-3.5" />
            错峰排班与全链路归属审计
          </button>
          <button
            type="button"
            onClick={() => setSubView("task_history")}
            className="inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-100"
          >
            <History className="h-3.5 w-3.5" />
            端侧指令历史记录
          </button>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => void handleTogglePause()}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold ${
              scheduler?.paused
                ? "bg-emerald-600 text-white hover:bg-emerald-700"
                : "bg-amber-100 text-amber-900 hover:bg-amber-200"
            }`}
          >
            {scheduler?.paused ? (
              <>
                <Play className="h-3.5 w-3.5" />
                恢复后台排班
              </>
            ) : (
              <>
                <Pause className="h-3.5 w-3.5" />
                全局暂停排班
              </>
            )}
          </button>
          <button
            type="button"
            onClick={() => void loadAll()}
            disabled={loading}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs text-slate-600 hover:bg-slate-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            刷新
          </button>
        </div>
      </div>

      {notice && (
        <div
          className={`rounded-xl border px-3.5 py-2.5 text-xs ${
            notice.ok
              ? "border-emerald-200 bg-emerald-50 text-emerald-800"
              : "border-rose-200 bg-rose-50 text-rose-800"
          }`}
        >
          {notice.text}
        </div>
      )}

      {/* TimeSlotMutex Staggered Schedule Card */}
      <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="flex items-center gap-1.5 text-xs font-semibold text-slate-900">
              <Clock className="h-3.5 w-3.5 text-blue-600" />
              TimeSlotMutex 单机多平台错峰排班（原生兼容多机并行）
            </h3>
            <p className="text-[11px] text-slate-500">
              同一物理设备上的时间片强制互斥并插入跨 App 冷却期，严禁同时间段频繁跨平台乱跳
            </p>
          </div>
        </div>

        <form
          onSubmit={(e) => void handleAddSlot(e)}
          className="mb-3 grid grid-cols-1 gap-2 sm:grid-cols-7"
        >
          <select
            value={slotAccount}
            onChange={(e) => setSlotAccount(e.target.value)}
            className="rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs"
          >
            <option value="">选择账号...</option>
            {accounts.map((a) => (
              <option key={a.account_id} value={a.account_id}>
                {a.display_name} ({a.platform})
              </option>
            ))}
          </select>
          <input
            type="text"
            placeholder="设备 Serial (如 c4afe37a)"
            value={slotDevice}
            onChange={(e) => setSlotDevice(e.target.value)}
            list="xore-known-devices"
            className="rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs"
          />
          <datalist id="xore-known-devices">
            <option value="c4afe37a" />
            {devices.map((d) => (
              <option key={d.serial} value={d.serial} />
            ))}
          </datalist>
          <input
            type="time"
            value={slotStart}
            onChange={(e) => setSlotStart(e.target.value)}
            className="rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs"
          />
          <input
            type="time"
            value={slotEnd}
            onChange={(e) => setSlotEnd(e.target.value)}
            className="rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs"
          />
          <input
            type="number"
            min={0}
            max={240}
            value={slotCooldown}
            onChange={(e) => setSlotCooldown(Number(e.target.value))}
            title="跨平台切换冷却分钟数"
            placeholder="冷却(分)"
            className="rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs"
          />
          <button
            type="submit"
            disabled={!slotAccount}
            className="inline-flex items-center justify-center gap-1 rounded-lg bg-blue-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-blue-700 disabled:opacity-40"
          >
            <Plus className="h-3.5 w-3.5" />
            添加时间片
          </button>
          <div className="flex items-center gap-1">
            <input
              type="time"
              value={probeTime}
              onChange={(e) => setProbeTime(e.target.value)}
              className="w-24 rounded-lg border border-slate-200 px-2 py-1.5 text-xs"
            />
            <button
              type="button"
              onClick={() => void handleProbeSlot()}
              disabled={!slotAccount}
              className="rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs text-slate-700 hover:bg-slate-50 disabled:opacity-40"
            >
              试检
            </button>
          </div>
        </form>

        {scheduler && scheduler.slots.length > 0 ? (
          <div className="grid grid-cols-1 gap-2 md:grid-cols-3">
            {scheduler.slots.map((s) => (
              <div
                key={s.slot_id}
                className="flex items-center justify-between rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs"
              >
                <div>
                  <div className="font-semibold text-slate-800">
                    {s.start_time} ~ {s.end_time} · {s.account_id}
                  </div>
                  <div className="text-[11px] text-slate-500">
                    设备：{s.device_serial} · 切换冷却 {s.cooldown_minutes} 分钟
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => void handleRemoveSlot(s.slot_id)}
                  className="rounded p-1 text-slate-400 hover:bg-rose-50 hover:text-rose-600"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            ))}
          </div>
        ) : (
          <div className="text-xs text-slate-400">
            暂未配置固定时间窗规则（未限定时间窗时仍默认启用同设备实时互斥锁与跨平台冷却保护）。
          </div>
        )}
      </div>

      {/* Layer 5 Full-Chain Attribution Audit Ledger */}
      <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-xs font-semibold text-slate-900">
              第五层全链路动作归属审计账本（SQLite AttributionAuditLedger）
            </h3>
            <p className="text-[11px] text-slate-500">
              每一条动作强制记录：设备 → 账号 → 任务 → Agent → 宪法版本/规则 → 审批人，5 分钟内精准溯源
            </p>
          </div>
          <div className="flex items-center gap-2">
            <select
              value={filterAccount}
              onChange={(e) => setFilterAccount(e.target.value)}
              className="rounded-lg border border-slate-200 px-2.5 py-1 text-xs"
            >
              <option value="">全部账号</option>
              {accounts.map((a) => (
                <option key={a.account_id} value={a.account_id}>
                  {a.display_name} ({a.account_id})
                </option>
              ))}
            </select>
            <input
              type="text"
              placeholder="按设备 Serial 过滤..."
              value={filterDevice}
              onChange={(e) => setFilterDevice(e.target.value)}
              className="w-40 rounded-lg border border-slate-200 px-2.5 py-1 text-xs"
            />
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-left text-xs">
            <thead>
              <tr className="border-b border-slate-200 bg-slate-50 text-[11px] font-semibold text-slate-600">
                <th className="px-2.5 py-2">时间</th>
                <th className="px-2.5 py-2">设备 Serial</th>
                <th className="px-2.5 py-2">账号 / 平台</th>
                <th className="px-2.5 py-2">任务分类</th>
                <th className="px-2.5 py-2">执行 Agent</th>
                <th className="px-2.5 py-2">宪法 & 规则</th>
                <th className="px-2.5 py-2">输入 / 输出摘要</th>
                <th className="px-2.5 py-2">审批与状态</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {logs.length === 0 ? (
                <tr>
                  <td colSpan={8} className="px-3 py-6 text-center text-slate-400">
                    暂无审计日志记录
                  </td>
                </tr>
              ) : (
                logs.map((log) => (
                  <tr key={log.audit_id} className="hover:bg-slate-50/70">
                    <td className="whitespace-nowrap px-2.5 py-2 text-[11px] text-slate-500">
                      {new Date(log.timestamp).toLocaleString()}
                    </td>
                    <td className="whitespace-nowrap px-2.5 py-2 font-mono text-[11px] text-slate-700">
                      {log.device_serial}
                    </td>
                    <td className="whitespace-nowrap px-2.5 py-2">
                      <span className="font-medium text-slate-900">{log.account_id}</span>
                      <span className="ml-1 text-[10px] text-slate-500">({log.platform})</span>
                    </td>
                    <td className="whitespace-nowrap px-2.5 py-2 text-[11px]">
                      {log.task_category}
                    </td>
                    <td className="whitespace-nowrap px-2.5 py-2 text-[11px] font-medium text-blue-700">
                      {log.agent_name}
                    </td>
                    <td className="whitespace-nowrap px-2.5 py-2 text-[11px] text-slate-600">
                      v{log.constitution_version} · {log.rule_triggered}
                    </td>
                    <td className="max-w-xs px-2.5 py-2 text-[11px] text-slate-600">
                      <div className="truncate" title={log.input_summary}>
                        入：{log.input_summary || "—"}
                      </div>
                      <div className="truncate text-slate-500" title={log.output_summary}>
                        出：{log.output_summary || "—"}
                      </div>
                    </td>
                    <td className="whitespace-nowrap px-2.5 py-2 text-[11px]">
                      <span
                        className={`rounded-full px-2 py-0.5 text-[10px] font-medium ${
                          log.status.includes("tripped")
                            ? "bg-rose-100 text-rose-700"
                            : log.status.includes("reset")
                              ? "bg-emerald-100 text-emerald-800"
                              : "bg-slate-100 text-slate-700"
                        }`}
                      >
                        {log.status}
                      </span>
                      {log.approved_by && (
                        <div className="mt-0.5 text-[10px] text-slate-500">
                          审批人: {log.approved_by}
                        </div>
                      )}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
