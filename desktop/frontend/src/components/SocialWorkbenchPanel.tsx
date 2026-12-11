import { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  Brain,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Download,
  Lock,
  Plus,
  RefreshCw,
  Send,
  ShieldAlert,
  ShieldCheck,
  Smartphone,
  Sparkles,
  Trash2,
  TrendingUp,
  Unlock,
  Users,
} from "lucide-react";
import type {
  ApprovalMode,
  CandidateSignal,
  CircuitBreakerStatus,
  CircuitTripReason,
  DeviceInfo,
  LeadClue,
  MorningGateBatch,
  SocialAccount,
  SocialPlatform,
  TaskCategory,
} from "../types/api";
import {
  collectAndScoreSignals,
  createSocialAccount,
  decideMorningGateBatch,
  deleteSocialAccount,
  evaluateAccount7dMetrics,
  fetchAccountLeads,
  fetchAccountSignals,
  fetchCircuitBreakers,
  fetchMorningGateBatches,
  fetchSocialAccounts,
  pushMorningGateBatch,
  resetCircuitBreaker,
  tripCircuitBreaker,
  updateAccountApprovalModes,
  updateAccountBinding,
} from "../lib/api";
import { AgentMemoryPanel } from "./AgentMemoryPanel";

interface SocialWorkbenchPanelProps {
  backendUrl: string;
  devices: DeviceInfo[];
  onUseInstruction: (instruction: string) => void;
  onGovernanceChanged?: () => void;
}

const PLATFORM_LABELS: Record<SocialPlatform, { name: string; badge: string }> = {
  xiaohongshu: { name: "小红书", badge: "bg-rose-50 text-rose-700 border-rose-200" },
  douyin: { name: "抖音", badge: "bg-slate-900 text-white border-slate-700" },
  xianyu: { name: "闲鱼", badge: "bg-amber-50 text-amber-800 border-amber-200" },
};

const SWITCHABLE_CATEGORIES: Array<{
  key: TaskCategory;
  label: string;
  desc: string;
}> = [
  {
    key: "publish",
    label: "内容发布任务",
    desc: "无官方 API 平台默认预填草稿后人工一键确认发布（重试 ≤ 2）",
  },
  {
    key: "reply_comment",
    label: "标准化低风险回评",
    desc: "自身评论区「求链接 / +1 / 怎么买」匹配多组审核轮换文案池",
  },
  {
    key: "collect_signal",
    label: "多源信号只读巡检",
    desc: "真机无障碍 + RapidOCR 只读采集爆款结构与潜客求购痛点",
  },
  {
    key: "maintenance",
    label: "账号日常曝光/擦亮",
    desc: "闲鱼宝贝合规日常擦亮与随机停留浏览节奏维护",
  },
];

export function SocialWorkbenchPanel({
  backendUrl,
  devices,
  onUseInstruction,
  onGovernanceChanged,
}: SocialWorkbenchPanelProps) {
  const [subView, setSubView] = useState<"governance" | "memory">("governance");
  const [accounts, setAccounts] = useState<SocialAccount[]>([]);
  const [breakers, setBreakers] = useState<Record<string, CircuitBreakerStatus>>({});
  const [selectedAccountId, setSelectedAccountId] = useState<string | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [notice, setNotice] = useState<{ ok: boolean; text: string } | null>(null);

  // Create account form
  const [showCreate, setShowCreate] = useState<boolean>(false);
  const [newPlatform, setNewPlatform] = useState<SocialPlatform>("xiaohongshu");
  const [newDisplayName, setNewDisplayName] = useState<string>("");
  const [newHandle, setNewHandle] = useState<string>("");
  const [newNiche, setNewNiche] = useState<string>("数码好物测评");
  const [newDeviceSerial, setNewDeviceSerial] = useState<string>("");
  const [newExclusive, setNewExclusive] = useState<boolean>(false);

  // Manual circuit breaker reset form
  const [resetOperator, setResetOperator] = useState<string>("");
  const [resetReason, setResetReason] = useState<string>("");
  const [simTripReason, setSimTripReason] = useState<CircuitTripReason>("captcha_or_warning");

  // Phase D: Morning Gate, Perception & Leads states
  const [batches, setBatches] = useState<MorningGateBatch[]>([]);
  const [activeBatch, setActiveBatch] = useState<MorningGateBatch | null>(null);
  const [decisionInput, setDecisionInput] = useState<string>("");
  const [deciding, setDeciding] = useState<boolean>(false);
  const [pushingBatch, setPushingBatch] = useState<boolean>(false);
  const [signals, setSignals] = useState<CandidateSignal[]>([]);
  const [leads, setLeads] = useState<LeadClue[]>([]);
  const [collecting, setCollecting] = useState<boolean>(false);
  const [showVetoedDrawer, setShowVetoedDrawer] = useState<boolean>(false);

  // 7-day metrics evaluation states
  const [evalViews, setEvalViews] = useState<string>("800");
  const [baseViews, setBaseViews] = useState<string>("1000");
  const [evaluating7d, setEvaluating7d] = useState<boolean>(false);
  const [evalResultText, setEvalResultText] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const [accList, brkList] = await Promise.all([
        fetchSocialAccounts(backendUrl),
        fetchCircuitBreakers(backendUrl),
      ]);
      setAccounts(accList);
      const map: Record<string, CircuitBreakerStatus> = {};
      for (const b of brkList) {
        map[b.account_id] = b;
      }
      setBreakers(map);
      setSelectedAccountId((prev) => {
        if (prev && accList.some((a) => a.account_id === prev)) return prev;
        return accList[0]?.account_id ?? null;
      });
    } catch (err) {
      setNotice({
        ok: false,
        text: err instanceof Error ? err.message : "加载治理工作台数据失败",
      });
    } finally {
      setLoading(false);
    }
  }, [backendUrl]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  // Load Phase D data on account change
  const loadPhaseDData = useCallback(
    async (accId: string) => {
      try {
        const [batchList, sigList, leadList] = await Promise.all([
          fetchMorningGateBatches(backendUrl, accId),
          fetchAccountSignals(backendUrl, accId),
          fetchAccountLeads(backendUrl, accId),
        ]);
        setBatches(batchList);
        setActiveBatch(batchList[0] || null);
        setSignals(sigList);
        setLeads(leadList);
      } catch (err) {
        console.error("加载感知与晨间放行数据失败:", err);
      }
    },
    [backendUrl],
  );

  useEffect(() => {
    if (selectedAccountId) {
      void loadPhaseDData(selectedAccountId);
    }
  }, [selectedAccountId, loadPhaseDData]);

  // Phase D handlers
  const handlePushMorningGate = async () => {
    if (!selectedAccountId) return;
    setPushingBatch(true);
    try {
      const newBatch = await pushMorningGateBatch(backendUrl, selectedAccountId, 3);
      setBatches((prev) => [newBatch, ...prev]);
      setActiveBatch(newBatch);
      setNotice({ ok: true, text: `已成功生成并推送晨间选题批次 (${newBatch.batch_id})` });
    } catch (err) {
      setNotice({ ok: false, text: err instanceof Error ? err.message : "推送晨间选题失败" });
    } finally {
      setPushingBatch(false);
    }
  };

  const handleDecideMorningGate = async (reply: string) => {
    if (!activeBatch) return;
    setDeciding(true);
    try {
      const updated = await decideMorningGateBatch(backendUrl, activeBatch.batch_id, {
        reply_text: reply,
        operator_name: "operator",
        source_channel: "workbench",
      });
      setActiveBatch(updated);
      setBatches((prev) => prev.map((b) => (b.batch_id === updated.batch_id ? updated : b)));
      setDecisionInput("");
      setNotice({ ok: true, text: `已确认放行决策: ${updated.status} (序号: ${updated.selected_indices.join(",") || "跳过"})` });
      if (selectedAccountId) {
        void loadPhaseDData(selectedAccountId);
      }
    } catch (err) {
      setNotice({ ok: false, text: err instanceof Error ? err.message : "放行决策失败" });
    } finally {
      setDeciding(false);
    }
  };

  const handleTriggerCollectAndScore = async () => {
    if (!selectedAccountId) return;
    setCollecting(true);
    try {
      const res = await collectAndScoreSignals(backendUrl, selectedAccountId, {
        include_device_screen: true,
        include_rss: true,
        include_builtin_hot_rank: true,
        score_threshold: 7.0,
      });
      setSignals(res.signals);
      setLeads((prev) => [...res.new_leads, ...prev]);
      setNotice({
        ok: true,
        text: `多源采集完成：采集 ${res.collected_count} 条，通过 ${res.passed_count} 条，否决 ${res.vetoed_count} 条，新增潜客线索 ${res.new_leads_count} 条。`,
      });
      if (selectedAccountId) {
        void loadPhaseDData(selectedAccountId);
      }
    } catch (err) {
      setNotice({ ok: false, text: err instanceof Error ? err.message : "多源采集评分失败" });
    } finally {
      setCollecting(false);
    }
  };

  const handleExportLeadsCsv = () => {
    if (leads.length === 0) return;
    const header = "ID,作者,意图类型,关键词,来源博文,评论内容,采集时间\n";
    const rows = leads.map((l) =>
      [
        l.lead_id,
        `"${l.author_handle.replace(/"/g, '""')}"`,
        l.intent,
        `"${l.matched_keywords.join(";")}"`,
        `"${l.source_title.replace(/"/g, '""')}"`,
        `"${l.comment_text.replace(/"/g, '""')}"`,
        l.created_at,
      ].join(","),
    );
    const blob = new Blob(["\uFEFF" + header + rows.join("\n")], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `leads_${selectedAccountId || "export"}_${Date.now()}.csv`;
    link.click();
    URL.revokeObjectURL(url);
  };

  const handleEvaluate7dMetrics = async () => {
    if (!selectedAccountId) return;
    setEvaluating7d(true);
    setEvalResultText(null);
    try {
      const res = await evaluateAccount7dMetrics(backendUrl, selectedAccountId, {
        current_7d_avg_views: parseFloat(evalViews) || 0,
        baseline_7d_avg_views: parseFloat(baseViews) || 1000,
      });
      setEvalResultText(
        `评估完成：阅读跌幅 ${res.views_drop_pct}%，最大跌幅 ${res.max_drop_pct}%。` +
          (res.tripped_circuit_breaker ? " ⚠️ 超过 40% 阈值，已触发熔断！" : " ✓ 指标正常。"),
      );
      void loadData();
    } catch (err) {
      setEvalResultText(`评估失败: ${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setEvaluating7d(false);
    }
  };

  const selectedAccount = accounts.find((a) => a.account_id === selectedAccountId) ?? null;
  const selectedBreaker = selectedAccount ? breakers[selectedAccount.account_id] : null;
  const isTripped = Boolean(
    selectedBreaker &&
      (selectedBreaker.state !== "healthy" || selectedBreaker.requires_manual_reset),
  );

  const handleCreateAccount = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newDisplayName.trim() || !newHandle.trim()) return;
    setNotice(null);
    try {
      const created = await createSocialAccount(backendUrl, {
        platform: newPlatform,
        display_name: newDisplayName.trim(),
        handle: newHandle.trim(),
        niche: newNiche.trim() || "通用赛道",
        device_serial: newDeviceSerial || null,
        exclusive_dedicated: newExclusive,
      });
      setNewDisplayName("");
      setNewHandle("");
      setShowCreate(false);
      setSelectedAccountId(created.account_id);
      setNotice({ ok: true, text: `已创建账号「${created.display_name}」并初始化独立沙箱与宪法 v1` });
      await loadData();
      onGovernanceChanged?.();
    } catch (err) {
      setNotice({
        ok: false,
        text: err instanceof Error ? err.message : "创建账号失败",
      });
    }
  };

  const handleDeleteAccount = async (accountId: string) => {
    setNotice(null);
    try {
      await deleteSocialAccount(backendUrl, accountId);
      setNotice({ ok: true, text: `已移除账号 ${accountId}` });
      await loadData();
      onGovernanceChanged?.();
    } catch (err) {
      setNotice({
        ok: false,
        text: err instanceof Error ? err.message : "删除账号失败",
      });
    }
  };

  const handleBindingChange = async (serial: string, exclusive: boolean) => {
    if (!selectedAccount) return;
    setNotice(null);
    try {
      await updateAccountBinding(backendUrl, selectedAccount.account_id, {
        device_serial: serial || null,
        exclusive_dedicated: exclusive,
      });
      setNotice({
        ok: true,
        text: `已更新设备绑定：${serial || "未绑定"} (${exclusive ? "专机专用独占" : "单机多平台错峰共享"})`,
      });
      await loadData();
      onGovernanceChanged?.();
    } catch (err) {
      setNotice({
        ok: false,
        text: err instanceof Error ? err.message : "更新设备绑定失败",
      });
    }
  };

  const handleToggleApprovalMode = async (category: TaskCategory, current: ApprovalMode) => {
    if (!selectedAccount) return;
    const nextMode: ApprovalMode =
      current === "manual_approval" ? "controlled_auto" : "manual_approval";
    setNotice(null);
    try {
      await updateAccountApprovalModes(backendUrl, selectedAccount.account_id, {
        [category]: nextMode,
      });
      setNotice({
        ok: true,
        text: `已切换「${category}」为 ${nextMode === "manual_approval" ? "[人工审批]" : "[受控自动]"}`,
      });
      await loadData();
      onGovernanceChanged?.();
    } catch (err) {
      setNotice({
        ok: false,
        text: err instanceof Error ? err.message : "模式切换失败",
      });
    }
  };

  const handleSimulateTrip = async () => {
    if (!selectedAccount) return;
    setNotice(null);
    const detailMap: Record<CircuitTripReason, string> = {
      captcha_or_warning: "端侧检测到滑块验证码或平台风控弹窗警告",
      consecutive_failures: "连续 2 次发布/执行动作超时失败",
      metrics_drop_40pct: "自身作品近 7 日平均阅读/互动率下跌 46%",
      manual_emergency: "运营人员手动触发紧急熔断急停",
    };
    try {
      await tripCircuitBreaker(backendUrl, selectedAccount.account_id, {
        reason: simTripReason,
        detail: detailMap[simTripReason],
        metrics_drop_pct: simTripReason === "metrics_drop_40pct" ? 46 : null,
      });
      setNotice({
        ok: false,
        text: `⚠️ 账号「${selectedAccount.display_name}」已触发异常熔断，自动队列已锁定，必须人工确认复位！`,
      });
      await loadData();
      onGovernanceChanged?.();
    } catch (err) {
      setNotice({
        ok: false,
        text: err instanceof Error ? err.message : "触发熔断演练失败",
      });
    }
  };

  const handleManualReset = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedAccount) return;
    setNotice(null);
    try {
      await resetCircuitBreaker(backendUrl, selectedAccount.account_id, {
        operator_name: resetOperator.trim(),
        reason: resetReason.trim(),
      });
      setResetReason("");
      setNotice({
        ok: true,
        text: `已由「${resetOperator.trim()}」完成人工确认复位，审计记录已写入 SQLite 归属账本。`,
      });
      await loadData();
      onGovernanceChanged?.();
    } catch (err) {
      setNotice({
        ok: false,
        text: err instanceof Error ? err.message : "人工复位失败",
      });
    }
  };

  if (subView === "memory") {
    return (
      <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
        <div className="flex items-center justify-between border-b border-slate-200 bg-white px-4 py-2">
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => setSubView("governance")}
              className="rounded-lg px-3 py-1 text-xs font-medium text-slate-600 hover:bg-slate-100"
            >
              五层监督自主工作台
            </button>
            <button
              type="button"
              onClick={() => setSubView("memory")}
              className="rounded-lg bg-blue-50 px-3 py-1 text-xs font-medium text-blue-700"
            >
              UI 操作记忆库 (ActionMemory)
            </button>
          </div>
        </div>
        <AgentMemoryPanel backendUrl={backendUrl} onUseInstruction={onUseInstruction} />
      </div>
    );
  }

  return (
    <div className="flex-1 space-y-3 overflow-auto p-4">
      {/* Sub-navigation & Quick Header */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-white px-4 py-3 shadow-xs">
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setSubView("governance")}
            className="inline-flex items-center gap-1.5 rounded-lg bg-blue-50 px-3 py-1.5 text-xs font-semibold text-blue-700"
          >
            <ShieldCheck className="h-3.5 w-3.5" />
            五层监督自主工作台
          </button>
          <button
            type="button"
            onClick={() => setSubView("memory")}
            className="inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-100"
          >
            <Brain className="h-3.5 w-3.5" />
            UI 操作记忆库
          </button>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setShowCreate((v) => !v)}
            className="inline-flex items-center gap-1 rounded-lg bg-blue-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-blue-700"
          >
            <Plus className="h-3.5 w-3.5" />
            新增社媒账号
          </button>
          <button
            type="button"
            onClick={() => void loadData()}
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

      {/* Create SocialAccount Form */}
      {showCreate && (
        <form
          onSubmit={(e) => void handleCreateAccount(e)}
          className="grid grid-cols-1 gap-3 rounded-xl border border-blue-200 bg-white p-4 shadow-xs md:grid-cols-6"
        >
          <div>
            <label className="mb-1 block text-[11px] font-medium text-slate-600">目标平台</label>
            <select
              value={newPlatform}
              onChange={(e) => setNewPlatform(e.target.value as SocialPlatform)}
              className="w-full rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs"
            >
              <option value="xiaohongshu">小红书 (Xiaohongshu)</option>
              <option value="douyin">抖音 (Douyin)</option>
              <option value="xianyu">闲鱼 (Xianyu)</option>
            </select>
          </div>
          <div>
            <label className="mb-1 block text-[11px] font-medium text-slate-600">账号显示名称</label>
            <input
              type="text"
              required
              placeholder="如：数码实测老张"
              value={newDisplayName}
              onChange={(e) => setNewDisplayName(e.target.value)}
              className="w-full rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs"
            />
          </div>
          <div>
            <label className="mb-1 block text-[11px] font-medium text-slate-600">平台账号 Handle</label>
            <input
              type="text"
              required
              placeholder="如：xhs_tech_01"
              value={newHandle}
              onChange={(e) => setNewHandle(e.target.value)}
              className="w-full rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs"
            />
          </div>
          <div>
            <label className="mb-1 block text-[11px] font-medium text-slate-600">细分赛道</label>
            <input
              type="text"
              value={newNiche}
              onChange={(e) => setNewNiche(e.target.value)}
              className="w-full rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs"
            />
          </div>
          <div>
            <label className="mb-1 block text-[11px] font-medium text-slate-600">
              绑定真机 (支持单机复用)
            </label>
            <select
              value={newDeviceSerial}
              onChange={(e) => setNewDeviceSerial(e.target.value)}
              className="w-full rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs"
            >
              <option value="">暂不绑定设备</option>
              {devices.map((d) => (
                <option key={d.serial} value={d.serial}>
                  {d.model ? `${d.model} (${d.serial})` : d.serial}
                </option>
              ))}
              {!devices.some((d) => d.serial === "c4afe37a") && (
                <option value="c4afe37a">Redmi_K30_Pro (c4afe37a 离线预绑)</option>
              )}
            </select>
          </div>
          <div className="flex items-end gap-2">
            <label className="flex items-center gap-1 text-[11px] text-slate-600">
              <input
                type="checkbox"
                checked={newExclusive}
                onChange={(e) => setNewExclusive(e.target.checked)}
              />
              专机独占
            </label>
            <button
              type="submit"
              className="ml-auto rounded-lg bg-blue-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-blue-700"
            >
              创建
            </button>
          </div>
        </form>
      )}

      {/* Account Matrix Row */}
      <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
        {accounts.length === 0 ? (
          <div className="col-span-3 rounded-xl border border-dashed border-slate-300 bg-white p-6 text-center text-xs text-slate-500">
            当前尚未创建社媒账号。点击右上角「新增社媒账号」即可在单台真机（如{" "}
            <code className="rounded bg-slate-100 px-1 py-0.5">c4afe37a</code>
            ）上建立小红书 / 抖音 / 闲鱼错峰托管矩阵。
          </div>
        ) : (
          accounts.map((acc) => {
            const brk = breakers[acc.account_id];
            const tripped = Boolean(
              brk && (brk.state !== "healthy" || brk.requires_manual_reset),
            );
            const selected = acc.account_id === selectedAccountId;
            const plat = PLATFORM_LABELS[acc.platform];
            return (
              <div
                key={acc.account_id}
                onClick={() => setSelectedAccountId(acc.account_id)}
                className={`cursor-pointer rounded-xl border bg-white p-3.5 transition ${
                  selected
                    ? "border-blue-500 ring-2 ring-blue-100"
                    : "border-slate-200 hover:border-slate-300"
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span
                      className={`rounded border px-1.5 py-0.5 text-[10px] font-semibold ${plat.badge}`}
                    >
                      {plat.name}
                    </span>
                    <span className="text-xs font-semibold text-slate-900">
                      {acc.display_name}
                    </span>
                  </div>
                  <div className="flex items-center gap-1.5">
                    {tripped ? (
                      <span className="inline-flex items-center gap-1 rounded-full bg-rose-100 px-2 py-0.5 text-[10px] font-semibold text-rose-700">
                        <ShieldAlert className="h-3 w-3" />
                        已熔断 ({brk?.state})
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2 py-0.5 text-[10px] font-medium text-emerald-700">
                        <CheckCircle2 className="h-3 w-3" />
                        健康运行
                      </span>
                    )}
                    <button
                      type="button"
                      title="移除账号"
                      onClick={(e) => {
                        e.stopPropagation();
                        void handleDeleteAccount(acc.account_id);
                      }}
                      className="rounded p-1 text-slate-400 hover:bg-rose-50 hover:text-rose-600"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>
                <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-500">
                  <span>
                    @{acc.handle} · {acc.niche} · 宪法 v{acc.constitution_version}
                  </span>
                  <span className="inline-flex items-center gap-1 rounded bg-slate-100 px-1.5 py-0.5 text-[10px] text-slate-700">
                    <Smartphone className="h-3 w-3 text-blue-600" />
                    {acc.binding.device_serial
                      ? `${acc.binding.device_serial} (${acc.binding.exclusive_dedicated ? "专机独占" : "错峰复用"})`
                      : "未绑定真机"}
                  </span>
                </div>
              </div>
            );
          })
        )}
      </div>

      {/* Selected Account Governance Controls */}
      {selectedAccount && (
        <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
          {/* Left: Approval Mode Smooth Switches & Device Decoupling */}
          <div className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-2.5">
              <div>
                <h3 className="text-xs font-semibold text-slate-900">
                  第四层双模丝滑切换（{selectedAccount.display_name}）
                </h3>
                <p className="text-[11px] text-slate-500">
                  颗粒度到任务分类：[人工审批] ⇄ [受控自动] 随时切换
                </p>
              </div>
              <div className="flex items-center gap-1.5 text-[11px]">
                <select
                  value={selectedAccount.binding.device_serial ?? ""}
                  onChange={(e) =>
                    void handleBindingChange(
                      e.target.value,
                      selectedAccount.binding.exclusive_dedicated,
                    )
                  }
                  className="rounded-lg border border-slate-200 px-2 py-1 text-[11px]"
                >
                  <option value="">未绑定物理设备</option>
                  {devices.map((d) => (
                    <option key={d.serial} value={d.serial}>
                      {d.serial} ({d.model || "Android"})
                    </option>
                  ))}
                  {!devices.some((d) => d.serial === "c4afe37a") && (
                    <option value="c4afe37a">c4afe37a (Redmi_K30_Pro)</option>
                  )}
                </select>
                <button
                  type="button"
                  onClick={() =>
                    void handleBindingChange(
                      selectedAccount.binding.device_serial ?? "",
                      !selectedAccount.binding.exclusive_dedicated,
                    )
                  }
                  disabled={!selectedAccount.binding.device_serial}
                  className="rounded-lg border border-slate-200 px-2 py-1 text-[11px] text-slate-700 hover:bg-slate-50 disabled:opacity-40"
                >
                  {selectedAccount.binding.exclusive_dedicated ? "专机专用" : "错峰共享"}
                </button>
              </div>
            </div>

            <div className="space-y-2">
              {SWITCHABLE_CATEGORIES.map((item) => {
                const mode =
                  selectedAccount.approval_modes[item.key] ?? "manual_approval";
                const isAuto = mode === "controlled_auto";
                return (
                  <div
                    key={item.key}
                    className="flex items-center justify-between gap-3 rounded-lg border border-slate-100 bg-slate-50/70 px-3 py-2"
                  >
                    <div>
                      <div className="text-xs font-medium text-slate-800">{item.label}</div>
                      <div className="text-[11px] text-slate-500">{item.desc}</div>
                    </div>
                    <button
                      type="button"
                      onClick={() => void handleToggleApprovalMode(item.key, mode)}
                      className={`shrink-0 rounded-full px-3 py-1 text-[11px] font-semibold transition ${
                        isAuto
                          ? "bg-emerald-600 text-white hover:bg-emerald-700"
                          : "bg-amber-100 text-amber-900 hover:bg-amber-200"
                      }`}
                    >
                      {isAuto ? "⚡ 受控自动" : "👁️ 人工审批"}
                    </button>
                  </div>
                );
              })}

              {/* Hard-locked Red Line Category */}
              <div className="flex items-center justify-between gap-3 rounded-lg border border-rose-200 bg-rose-50/60 px-3 py-2">
                <div>
                  <div className="flex items-center gap-1.5 text-xs font-semibold text-rose-900">
                    <Lock className="h-3.5 w-3.5 text-rose-600" />
                    质疑 / 投诉 / 售后承诺与砍价纠纷
                  </div>
                  <div className="text-[11px] text-rose-700">
                    风控铁律：AI 仅做意图打标与告警推送，永久锁死禁止自动回复
                  </div>
                </div>
                <span className="shrink-0 cursor-not-allowed rounded-full border border-rose-300 bg-white px-3 py-1 text-[11px] font-semibold text-rose-700">
                  🔒 永久人工接管
                </span>
              </div>
            </div>
          </div>

          {/* Right: Layer 5 Circuit Breaker & Manual Reset Panel */}
          <div className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
            <div className="flex items-center justify-between border-b border-slate-100 pb-2.5">
              <div>
                <h3 className="text-xs font-semibold text-slate-900">
                  第五层异常自动熔断与人工确认复位
                </h3>
                <p className="text-[11px] text-slate-500">
                  连败 2 次 / 验证码警告 / 7 日数据跌 &gt; 40% 即刻锁死，严禁后台自动重启
                </p>
              </div>
              <span
                className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${
                  isTripped
                    ? "bg-rose-100 text-rose-700"
                    : "bg-emerald-50 text-emerald-700"
                }`}
              >
                状态：{selectedBreaker?.state ?? "healthy"}
              </span>
            </div>

            {isTripped && selectedBreaker ? (
              <form
                onSubmit={(e) => void handleManualReset(e)}
                className="space-y-2.5 rounded-xl border border-rose-300 bg-rose-50 p-3.5"
              >
                <div className="flex items-start gap-2 text-xs text-rose-900">
                  <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
                  <div>
                    <div className="font-semibold">
                      已触发异常熔断：{selectedBreaker.trip_reason}
                    </div>
                    <div className="mt-0.5 text-[11px] text-rose-800">
                      原因详情：{selectedBreaker.trip_detail}
                    </div>
                  </div>
                </div>
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                  <input
                    type="text"
                    required
                    placeholder="确认操作人姓名（如：张运营）"
                    value={resetOperator}
                    onChange={(e) => setResetOperator(e.target.value)}
                    className="rounded-lg border border-rose-200 bg-white px-2.5 py-1.5 text-xs"
                  />
                  <input
                    type="text"
                    required
                    placeholder="真机排查说明（如：已手动过滑块验证）"
                    value={resetReason}
                    onChange={(e) => setResetReason(e.target.value)}
                    className="rounded-lg border border-rose-200 bg-white px-2.5 py-1.5 text-xs"
                  />
                </div>
                <button
                  type="submit"
                  className="inline-flex items-center gap-1.5 rounded-lg bg-rose-600 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-rose-700"
                >
                  <Unlock className="h-3.5 w-3.5" />
                  人工确认排查完毕并复位熔断器
                </button>
              </form>
            ) : (
              <div className="rounded-xl border border-emerald-200 bg-emerald-50/60 p-3.5 text-xs text-emerald-900">
                <div className="font-medium">当前账号所有风控指标正常</div>
                {selectedBreaker?.last_reset_by && (
                  <div className="mt-1 text-[11px] text-emerald-700">
                    上次人工复位：{selectedBreaker.last_reset_by}（
                    {selectedBreaker.last_reset_reason}）
                  </div>
                )}
              </div>
            )}

            {/* Self-test / Drill Trigger */}
            <div className="rounded-lg border border-slate-100 bg-slate-50 p-3">
              <div className="mb-1.5 text-[11px] font-medium text-slate-700">
                熔断刹车自检演练（验证急停拦截与托盘红点告警）
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <select
                  value={simTripReason}
                  onChange={(e) => setSimTripReason(e.target.value as CircuitTripReason)}
                  className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-xs"
                >
                  <option value="captcha_or_warning">滑块验证码 / 平台风控警告 (全锁死)</option>
                  <option value="consecutive_failures">连续 2 次发布动作失败 (暂停发布)</option>
                  <option value="metrics_drop_40pct">近 7 日阅读互动跌 &gt; 40% (暂停自动互动)</option>
                  <option value="manual_emergency">人工紧急急停 (全锁死)</option>
                </select>
                <button
                  type="button"
                  onClick={() => void handleSimulateTrip()}
                  className="rounded-lg border border-rose-200 bg-white px-3 py-1 text-xs font-medium text-rose-700 hover:bg-rose-50"
                >
                  演练触发熔断
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Three Supervisory Inboxes: Phase D Active Morning Gate, Approved & Alerts */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        {/* Box 1: Morning Gate Top 2~3 Candidate Topics */}
        <div className="rounded-xl border border-indigo-200 bg-white p-4 shadow-xs space-y-3">
          <div className="flex items-center justify-between border-b border-indigo-50 pb-2.5">
            <div className="flex items-center gap-2">
              <span className="flex h-6 w-6 items-center justify-center rounded-lg bg-indigo-600 text-white shadow-xs">
                <Sparkles className="h-3.5 w-3.5" />
              </span>
              <span className="text-xs font-bold text-slate-900">
                ① 晨间高分选题放行箱
              </span>
            </div>
            <span className="rounded-full bg-indigo-50 px-2 py-0.5 text-[10px] font-semibold text-indigo-700">
              人机闸门 #1 · 历史批次: {batches.length}
            </span>
          </div>

          <div className="flex items-center justify-between gap-2">
            <button
              type="button"
              onClick={() => void handleTriggerCollectAndScore()}
              disabled={collecting || !selectedAccountId}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100 disabled:opacity-50"
            >
              <RefreshCw className={`h-3 w-3 ${collecting ? "animate-spin" : ""}`} />
              {collecting ? "巡检评分中..." : "多源巡检"}
            </button>
            <button
              type="button"
              onClick={() => void handlePushMorningGate()}
              disabled={pushingBatch || !selectedAccountId}
              className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-50 shadow-xs"
            >
              <Send className={`h-3 w-3 ${pushingBatch ? "animate-spin" : ""}`} />
              {pushingBatch ? "推送中..." : "生成今日选题"}
            </button>
          </div>

          {activeBatch && activeBatch.items.length > 0 ? (
            <div className="space-y-2.5 text-xs">
              <div className="flex items-center justify-between text-[11px] text-slate-500">
                <span>批次: {activeBatch.batch_id}</span>
                <span
                  className={`font-semibold px-2 py-0.5 rounded text-[10px] ${
                    activeBatch.status === "approved"
                      ? "bg-emerald-100 text-emerald-700"
                      : activeBatch.status === "skipped"
                        ? "bg-slate-200 text-slate-700"
                        : "bg-amber-100 text-amber-800"
                  }`}
                >
                  {activeBatch.status === "approved"
                    ? `已放行 #${activeBatch.selected_indices.join(",")}`
                    : activeBatch.status === "skipped"
                      ? "已全部跳过"
                      : "等待拍板放行"}
                </span>
              </div>

              <div className="space-y-2 max-h-64 overflow-y-auto pr-1">
                {activeBatch.items.map((item) => (
                  <div
                    key={item.option_index}
                    className={`rounded-lg border p-2.5 space-y-1 transition ${
                      item.approved
                        ? "border-emerald-300 bg-emerald-50/70"
                        : "border-slate-200 bg-slate-50/60"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-1">
                      <span className="font-semibold text-slate-900 line-clamp-1">
                        #{item.option_index} {item.title}
                      </span>
                      <span className="shrink-0 bg-indigo-100 text-indigo-700 font-bold px-1.5 py-0.5 rounded text-[10px]">
                        {item.total_score.toFixed(1)}分
                      </span>
                    </div>
                    {item.suggested_angles && item.suggested_angles[0] && (
                      <p className="text-[11px] text-slate-600 line-clamp-2">
                        💡 {item.suggested_angles[0]}
                      </p>
                    )}
                    <div className="flex items-center justify-between pt-1 text-[10px] text-slate-400">
                      <span>{item.source_name}</span>
                      {activeBatch.status === "waiting_human" && (
                        <button
                          type="button"
                          onClick={() => void handleDecideMorningGate(String(item.option_index))}
                          disabled={deciding}
                          className="text-indigo-600 hover:text-indigo-800 font-medium"
                        >
                          放行此条 →
                        </button>
                      )}
                    </div>
                  </div>
                ))}
              </div>

              {activeBatch.status === "waiting_human" && (
                <div className="pt-2 border-t space-y-2">
                  <div className="flex gap-2">
                    <button
                      type="button"
                      onClick={() => void handleDecideMorningGate("1")}
                      disabled={deciding}
                      className="flex-1 py-1 bg-emerald-600 hover:bg-emerald-700 text-white rounded text-xs font-semibold shadow-xs"
                    >
                      放行 #1
                    </button>
                    {activeBatch.items.length >= 2 && (
                      <button
                        type="button"
                        onClick={() => void handleDecideMorningGate("2")}
                        disabled={deciding}
                        className="flex-1 py-1 bg-emerald-600 hover:bg-emerald-700 text-white rounded text-xs font-semibold shadow-xs"
                      >
                        放行 #2
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => void handleDecideMorningGate("跳过")}
                      disabled={deciding}
                      className="px-3 py-1 bg-slate-200 hover:bg-slate-300 text-slate-700 rounded text-xs font-medium"
                    >
                      全部跳过
                    </button>
                  </div>
                  <div className="flex gap-1.5">
                    <input
                      type="text"
                      placeholder="快捷指令 (如: 1,2 或 跳过)"
                      value={decisionInput}
                      onChange={(e) => setDecisionInput(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter" && decisionInput.trim()) {
                          void handleDecideMorningGate(decisionInput.trim());
                        }
                      }}
                      className="flex-1 border rounded px-2 py-1 text-xs outline-none focus:border-indigo-500"
                    />
                    <button
                      type="button"
                      onClick={() => {
                        if (decisionInput.trim()) void handleDecideMorningGate(decisionInput.trim());
                      }}
                      disabled={deciding || !decisionInput.trim()}
                      className="px-2.5 py-1 bg-slate-800 hover:bg-slate-900 text-white rounded text-xs font-medium"
                    >
                      拍板
                    </button>
                  </div>
                </div>
              )}
            </div>
          ) : (
            <div className="rounded-lg border border-dashed border-slate-200 p-4 text-center text-xs text-slate-400">
              暂无已生成的晨间选题。点击上方「多源巡检」或「生成今日选题」开始。
            </div>
          )}

          {/* Vetoed Signals Collapsible Drawer */}
          {signals.some((s) => s.status === "vetoed") && (
            <div className="pt-2 border-t">
              <button
                type="button"
                onClick={() => setShowVetoedDrawer((prev) => !prev)}
                className="flex items-center justify-between w-full text-[11px] text-slate-500 hover:text-slate-700"
              >
                <span>已否决信号清单 (&lt; 7.0 分 · 审查透明)</span>
                {showVetoedDrawer ? <ChevronUp className="h-3 w-3" /> : <ChevronDown className="h-3 w-3" />}
              </button>
              {showVetoedDrawer && (
                <div className="mt-2 space-y-1.5 max-h-40 overflow-y-auto text-[11px]">
                  {signals
                    .filter((s) => s.status === "vetoed")
                    .slice(0, 10)
                    .map((s) => (
                      <div key={s.signal_id} className="p-1.5 rounded bg-slate-50 border text-slate-600">
                        <div className="font-medium line-clamp-1 text-slate-800">{s.title}</div>
                        <div className="text-[10px] text-rose-600 line-clamp-1 mt-0.5">
                          {s.score_card?.verdict_reason || "评分未达标"} (得分: {s.score_card?.total_score ?? "-"})
                        </div>
                      </div>
                    ))}
                </div>
              )}
            </div>
          )}
        </div>

        {/* Box 2: Read-Only Leads Clue Mine & 7-Day Health Check */}
        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs space-y-3">
          <div className="flex items-center justify-between border-b border-slate-100 pb-2.5">
            <div className="flex items-center gap-2">
              <span className="flex h-6 w-6 items-center justify-center rounded-lg bg-emerald-600 text-white shadow-xs">
                <Users className="h-3.5 w-3.5" />
              </span>
              <span className="text-xs font-bold text-slate-900">
                ② 只读潜客求购线索库
              </span>
            </div>
            <button
              type="button"
              onClick={handleExportLeadsCsv}
              disabled={leads.length === 0}
              className="inline-flex items-center gap-1 rounded bg-emerald-50 px-2 py-0.5 text-[10px] font-semibold text-emerald-700 hover:bg-emerald-100 disabled:opacity-40"
            >
              <Download className="h-3 w-3" />
              导出 CSV ({leads.length})
            </button>
          </div>

          <div className="space-y-2 max-h-56 overflow-y-auto pr-1 text-xs">
            {leads.slice(0, 8).map((lead) => (
              <div key={lead.lead_id} className="rounded-lg border border-slate-100 bg-slate-50/70 p-2.5 space-y-1">
                <div className="flex items-center justify-between text-[11px]">
                  <span className="font-semibold text-slate-800 flex items-center gap-1">
                    👤 {lead.author_handle}
                  </span>
                  <span
                    className={`px-1.5 py-0.2 rounded font-mono text-[10px] ${
                      lead.intent === "purchase_inquiry"
                        ? "bg-emerald-100 text-emerald-800"
                        : lead.intent === "pain_point"
                          ? "bg-rose-100 text-rose-800"
                          : "bg-blue-100 text-blue-800"
                    }`}
                  >
                    {lead.intent === "purchase_inquiry"
                      ? "求购意向"
                      : lead.intent === "pain_point"
                        ? "使用痛点"
                        : "对比咨询"}
                  </span>
                </div>
                <p className="text-[11px] text-slate-700">{lead.comment_text}</p>
                <div className="text-[10px] text-slate-400 truncate">来源: {lead.source_title}</div>
              </div>
            ))}
            {leads.length === 0 && (
              <div className="py-6 text-center text-xs text-slate-400">
                暂无提取潜客线索。真机巡检评论区时将自动归类求购与痛点。
              </div>
            )}
          </div>

          {/* 7-Day Metrics Drop Health Check */}
          <div className="pt-2 border-t space-y-2">
            <div className="flex items-center justify-between text-[11px] font-semibold text-slate-700">
              <span className="flex items-center gap-1">
                <TrendingUp className="h-3.5 w-3.5 text-indigo-600" />
                自身作品 7 日指标体检
              </span>
              <span className="text-[10px] text-slate-400">跌幅 &gt; 40% 自动熔断</span>
            </div>
            <div className="grid grid-cols-2 gap-2 text-xs">
              <div>
                <label className="text-[10px] text-slate-500">近 7 日平均阅读</label>
                <input
                  type="number"
                  value={evalViews}
                  onChange={(e) => setEvalViews(e.target.value)}
                  className="w-full border rounded px-2 py-1 text-xs"
                />
              </div>
              <div>
                <label className="text-[10px] text-slate-500">基线 7 日阅读</label>
                <input
                  type="number"
                  value={baseViews}
                  onChange={(e) => setBaseViews(e.target.value)}
                  className="w-full border rounded px-2 py-1 text-xs"
                />
              </div>
            </div>
            <button
              type="button"
              onClick={() => void handleEvaluate7dMetrics()}
              disabled={evaluating7d || !selectedAccountId}
              className="w-full py-1 bg-slate-100 hover:bg-slate-200 text-slate-700 rounded text-xs font-medium"
            >
              {evaluating7d ? "评估中..." : "执行 7 日指标跌幅体检"}
            </button>
            {evalResultText && (
              <p className="text-[10px] text-slate-600 bg-slate-50 p-1.5 rounded">{evalResultText}</p>
            )}
          </div>
        </div>

        {/* Box 3: Permanent Manual Approval Red Line Alert Box */}
        <div className="rounded-xl border border-rose-200 bg-white p-4 shadow-xs space-y-3">
          <div className="flex items-center justify-between border-b border-rose-50 pb-2.5">
            <div className="flex items-center gap-2">
              <span className="flex h-6 w-6 items-center justify-center rounded-lg bg-rose-600 text-white shadow-xs">
                <ShieldAlert className="h-3.5 w-3.5" />
              </span>
              <span className="text-xs font-bold text-rose-900">
                ③ 永久人工接管高优告警箱
              </span>
            </div>
            <span className="rounded-full bg-rose-50 px-2 py-0.5 text-[10px] font-semibold text-rose-700">
              禁止 AI 自回
            </span>
          </div>

          <div className="rounded-lg border border-rose-100 bg-rose-50/50 p-3 space-y-2 text-xs text-rose-900">
            <div className="font-semibold flex items-center gap-1.5">
              <Lock className="h-3.5 w-3.5 text-rose-600" />
              最高风控防御红线
            </div>
            <p className="text-[11px] text-rose-700 leading-relaxed">
              质疑、投诉、闲鱼砍价纠纷、承诺具体到货/退款与真机人机验证弹窗 100% 锁死在此，严禁任何 AI 全自动回复。
            </p>
          </div>

          <div className="p-3 bg-slate-50 rounded-lg border text-xs text-slate-500 space-y-1.5">
            <div className="font-medium text-slate-700">当前红线防御状态：</div>
            <div className="flex items-center gap-1.5 text-emerald-600">
              <CheckCircle2 className="h-3.5 w-3.5" />
              <span>complaint_after_sales 永久硬锁 manual_approval</span>
            </div>
            <div className="flex items-center gap-1.5 text-emerald-600">
              <CheckCircle2 className="h-3.5 w-3.5" />
              <span>无人值守工作区禁止动态 exec / eval</span>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
