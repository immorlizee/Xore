import { useCallback, useEffect, useState } from "react";
import {
  Bot,
  Brain,
  CheckCircle2,
  Eye,
  Play,
  RefreshCw,
  Search,
  Settings2,
  Smartphone,
  Sparkles,
  Trash2,
} from "lucide-react";
import type { ActionMemoryEntry, EngineStatusInfo } from "../types/api";
import { clearMemories, deleteMemory, fetchEngines, fetchMemories } from "../lib/api";
import { AIConfigModal } from "./AIAgentConfigPanel";

interface AgentMemoryPanelProps {
  backendUrl: string;
  onUseInstruction: (instruction: string) => void;
}

export function AgentMemoryPanel({
  backendUrl,
  onUseInstruction,
}: AgentMemoryPanelProps) {
  const [engines, setEngines] = useState<EngineStatusInfo[]>([]);
  const [memories, setMemories] = useState<ActionMemoryEntry[]>([]);
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [loading, setLoading] = useState<boolean>(false);
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [modalOpen, setModalOpen] = useState<boolean>(false);
  const [modalRole, setModalRole] = useState<"all" | "primary" | "vision_fallback">("all");

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const [engList, memList] = await Promise.all([
        fetchEngines(backendUrl),
        fetchMemories(backendUrl, searchQuery),
      ]);
      setEngines(engList);
      setMemories(memList);
    } catch {
      // ignore offline backend during initial boot
    } finally {
      setLoading(false);
    }
  }, [backendUrl, searchQuery]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleDelete = async (memoryId: string) => {
    await deleteMemory(backendUrl, memoryId);
    await loadData();
  };

  const handleClearAll = async () => {
    if (memories.length === 0) return;
    await clearMemories(backendUrl);
    await loadData();
  };

  const mobilerunStatus = engines.find((e) => e.engine === "mobilerun");
  const uitarsStatus = engines.find((e) => e.engine === "ui_tars");

  return (
    <div className="flex flex-1 flex-col gap-4 overflow-y-auto p-4">
      {/* Top Engine & Platform Matrix */}
      <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
        <div className="flex flex-col justify-between rounded-xl border border-slate-200/80 bg-white p-4 shadow-xs">
          <div>
            <div className="mb-2 flex items-center justify-between">
              <div className="flex items-center gap-2 font-semibold text-slate-800">
                <Bot className="h-4 w-4 text-blue-600" />
                <span className="text-xs">主引擎：Mobilerun</span>
              </div>
              <span
                className={`rounded-full px-2 py-0.5 text-[10px] font-medium ${
                  mobilerunStatus?.available
                    ? "bg-emerald-50 text-emerald-700"
                    : "bg-amber-50 text-amber-700"
                }`}
              >
                {mobilerunStatus?.available ? "已就绪" : "待配置密钥"}
              </span>
            </div>
            <p className="text-[11px] leading-relaxed text-slate-500">
              无障碍树优先 + 视觉补充，Token 消耗低、定位精准。
            </p>
          </div>
          <div className="mt-3 flex items-center justify-between gap-2">
            <div className="min-w-0 flex-1 truncate rounded bg-slate-50 px-2 py-1 font-mono text-[10px] text-slate-600">
              {mobilerunStatus?.detail || "检测中..."}
            </div>
            <button
              type="button"
              onClick={() => {
                setModalRole("primary");
                setModalOpen(true);
              }}
              className="inline-flex shrink-0 items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-50"
            >
              <Settings2 className="h-3 w-3" />
              配置 / 切换
            </button>
          </div>
        </div>

        <div className="flex flex-col justify-between rounded-xl border border-slate-200/80 bg-white p-4 shadow-xs">
          <div>
            <div className="mb-2 flex items-center justify-between">
              <div className="flex items-center gap-2 font-semibold text-slate-800">
                <Eye className="h-4 w-4 text-indigo-600" />
                <span className="text-xs">串行兜底：UI-TARS</span>
              </div>
              <span
                className={`rounded-full px-2 py-0.5 text-[10px] font-medium ${
                  uitarsStatus?.available
                    ? "bg-emerald-50 text-emerald-700"
                    : "bg-slate-100 text-slate-600"
                }`}
              >
                {uitarsStatus?.available ? "兜底就绪" : "按需配置"}
              </span>
            </div>
            <p className="text-[11px] leading-relaxed text-slate-500">
              仅当主引擎在游戏 / Canvas / 未标记 Flutter 页面失败时串行接管，严禁并行投票。
            </p>
          </div>
          <div className="mt-3 flex items-center justify-between gap-2">
            <div className="min-w-0 flex-1 truncate rounded bg-slate-50 px-2 py-1 font-mono text-[10px] text-slate-600">
              {uitarsStatus?.detail || "未配置视觉兜底端点"}
            </div>
            <button
              type="button"
              onClick={() => {
                setModalRole("vision_fallback");
                setModalOpen(true);
              }}
              className="inline-flex shrink-0 items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-50"
            >
              <Settings2 className="h-3 w-3" />
              配置 / 切换
            </button>
          </div>
        </div>

        <div className="rounded-xl border border-slate-200/80 bg-white p-4 shadow-xs">
          <div className="mb-2 flex items-center justify-between">
            <div className="flex items-center gap-2 font-semibold text-slate-800">
              <Smartphone className="h-4 w-4 text-emerald-600" />
              <span className="text-xs">多平台设备桥接矩阵</span>
            </div>
            <span className="rounded-full bg-blue-50 px-2 py-0.5 text-[10px] font-medium text-blue-700">
              DeviceBridge V2
            </span>
          </div>
          <p className="text-[11px] leading-relaxed text-slate-500">
            Android 真机通过 ADB + Portal 全功能启用；iOS 已预留 WebDriverAgent 桥接层。
          </p>
          <div className="mt-2 flex items-center gap-2 text-[10px]">
            <span className="inline-flex items-center gap-1 rounded bg-emerald-50 px-2 py-0.5 font-medium text-emerald-700">
              <CheckCircle2 className="h-3 w-3" /> Android ADB
            </span>
            <span className="inline-flex items-center gap-1 rounded bg-slate-100 px-2 py-0.5 text-slate-500">
              iOS WDA (预留)
            </span>
          </div>
        </div>
      </div>

      {/* Action Memory Store Section */}
      <section className="flex flex-1 flex-col rounded-xl border border-slate-200/80 bg-white p-4 shadow-xs">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Brain className="h-4 w-4 text-blue-600" />
            <h2 className="text-sm font-semibold text-slate-800">
              Action Memory 操作记忆经验库
            </h2>
            <span className="rounded-full bg-blue-50 px-2 py-0.5 text-[11px] font-medium text-blue-700">
              {memories.length} 条沉淀经验
            </span>
          </div>

          <div className="flex items-center gap-2">
            <div className="relative">
              <Search className="pointer-events-none absolute top-2 left-2.5 h-3.5 w-3.5 text-slate-400" />
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="检索指令、包名或步骤..."
                className="w-56 rounded-lg border border-slate-200 bg-slate-50 py-1.5 pr-2.5 pl-8 text-xs text-slate-800 focus:border-blue-500 focus:bg-white focus:outline-none"
              />
            </div>
            <button
              type="button"
              onClick={() => void loadData()}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs text-slate-600 hover:bg-slate-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
              刷新
            </button>
            <button
              type="button"
              disabled={memories.length === 0}
              onClick={() => void handleClearAll()}
              className="inline-flex items-center gap-1 rounded-lg border border-rose-200 px-2.5 py-1.5 text-xs text-rose-600 hover:bg-rose-50 disabled:opacity-40"
            >
              <Trash2 className="h-3.5 w-3.5" />
              清空记忆
            </button>
          </div>
        </div>

        {memories.length === 0 ? (
          <div className="flex flex-1 flex-col items-center justify-center rounded-xl border border-dashed border-slate-200 bg-slate-50/50 py-12 text-center">
            <Sparkles className="mb-2 h-6 w-6 text-slate-300" />
            <p className="text-xs font-medium text-slate-500">
              尚未沉淀操作记忆条目
            </p>
            <p className="mt-1 max-w-md text-[11px] text-slate-400">
              当手机投屏工作台成功执行自然语言任务（含人工纠偏提示）后，系统会自动按「应用包名 + 指令」归档关键步骤，下次执行同类任务时离线检索注入以加速推理。
            </p>
          </div>
        ) : (
          <div className="space-y-2.5">
            {memories.map((mem) => {
              const isExpanded = expandedId === mem.memory_id;
              return (
                <div
                  key={mem.memory_id}
                  className="rounded-xl border border-slate-200/80 bg-slate-50/40 p-3 transition hover:border-blue-200 hover:bg-white"
                >
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-xs font-semibold text-slate-800">
                          {mem.instruction}
                        </span>
                        <span className="rounded bg-slate-200/70 px-1.5 py-0.5 font-mono text-[10px] text-slate-600">
                          {mem.app_package}
                        </span>
                        <span className="rounded bg-blue-50 px-1.5 py-0.5 text-[10px] font-medium text-blue-700">
                          引擎: {mem.engine_used}
                        </span>
                        <span className="text-[11px] text-slate-500">
                          成功 {mem.success_count} 次 · 命中复用 {mem.hit_count} 次
                        </span>
                      </div>

                      {mem.human_hints.length > 0 && (
                        <div className="mt-1.5 flex flex-wrap gap-1.5">
                          {mem.human_hints.map((hint, idx) => (
                            <span
                              key={`${mem.memory_id}-hint-${idx}`}
                              className="rounded-md border border-amber-200 bg-amber-50 px-2 py-0.5 text-[11px] text-amber-800"
                            >
                              人工纠偏：{hint}
                            </span>
                          ))}
                        </div>
                      )}
                    </div>

                    <div className="flex shrink-0 items-center gap-1.5">
                      <button
                        type="button"
                        onClick={() =>
                          setExpandedId(isExpanded ? null : mem.memory_id)
                        }
                        className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-[11px] text-slate-600 hover:bg-slate-50"
                      >
                        {isExpanded
                          ? "收起步骤"
                          : `查看步骤 (${mem.steps_summary.length})`}
                      </button>
                      <button
                        type="button"
                        onClick={() => onUseInstruction(mem.instruction)}
                        className="inline-flex items-center gap-1 rounded-lg bg-blue-600 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-blue-700"
                      >
                        <Play className="h-3 w-3" />
                        填入主控台
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleDelete(mem.memory_id)}
                        title="删除该条记忆"
                        className="rounded-lg border border-slate-200 bg-white p-1.5 text-slate-400 hover:border-rose-200 hover:text-rose-600"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </div>

                  {isExpanded && (
                    <div className="mt-2.5 space-y-1 rounded-lg border border-slate-200/70 bg-white p-2.5 font-mono text-[11px] text-slate-600">
                      {mem.steps_summary.map((stepLine, idx) => (
                        <div key={`${mem.memory_id}-s-${idx}`}>
                          {idx + 1}. {stepLine}
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </section>

      <AIConfigModal
        open={modalOpen}
        initialRole={modalRole}
        backendUrl={backendUrl}
        onClose={() => setModalOpen(false)}
        onUpdated={() => void loadData()}
      />
    </div>
  );
}
