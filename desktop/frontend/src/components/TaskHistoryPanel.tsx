import { useCallback, useEffect, useState } from "react";
import { Activity, Clock, Layers, Play, RefreshCw } from "lucide-react";
import type { ActionEvent, TaskResponse } from "../types/api";
import { fetchTaskEvents, fetchTasks } from "../lib/api";

interface TaskHistoryPanelProps {
  backendUrl: string;
  onRerunInstruction: (instruction: string) => void;
}

export function TaskHistoryPanel({
  backendUrl,
  onRerunInstruction,
}: TaskHistoryPanelProps) {
  const [tasks, setTasks] = useState<TaskResponse[]>([]);
  const [selectedTaskId, setSelectedTaskId] = useState<string | null>(null);
  const [events, setEvents] = useState<ActionEvent[]>([]);
  const [loading, setLoading] = useState<boolean>(false);

  const loadTasks = useCallback(async () => {
    setLoading(true);
    try {
      const list = await fetchTasks(backendUrl);
      setTasks(list);
      if (list.length > 0 && !selectedTaskId) {
        setSelectedTaskId(list[0].task_id);
      }
    } catch {
      // ignore
    } finally {
      setLoading(false);
    }
  }, [backendUrl, selectedTaskId]);

  useEffect(() => {
    void loadTasks();
  }, [loadTasks]);

  useEffect(() => {
    if (!selectedTaskId) {
      setEvents([]);
      return;
    }
    void fetchTaskEvents(backendUrl, selectedTaskId)
      .then(setEvents)
      .catch(() => setEvents([]));
  }, [backendUrl, selectedTaskId]);

  return (
    <div className="flex min-h-0 flex-1 gap-3 p-4">
      {/* Left: Task Run List */}
      <div className="flex w-96 shrink-0 flex-col rounded-xl border border-slate-200/80 bg-white p-3.5 shadow-xs">
        <div className="mb-3 flex items-center justify-between">
          <div className="flex items-center gap-1.5">
            <Layers className="h-4 w-4 text-blue-600" />
            <h2 className="text-xs font-semibold text-slate-800">近期任务编排记录</h2>
          </div>
          <button
            type="button"
            onClick={() => void loadTasks()}
            className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs text-slate-500 hover:bg-slate-100"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            刷新
          </button>
        </div>

        <div className="flex-1 space-y-2 overflow-y-auto">
          {tasks.length === 0 ? (
            <div className="rounded-lg border border-dashed border-slate-200 py-10 text-center text-xs text-slate-400">
              当前会话暂无历史任务记录
            </div>
          ) : (
            tasks.map((task) => {
              const selected = task.task_id === selectedTaskId;
              return (
                <div
                  key={task.task_id}
                  onClick={() => setSelectedTaskId(task.task_id)}
                  className={`cursor-pointer rounded-lg border p-2.5 text-xs transition ${
                    selected
                      ? "border-blue-400 bg-blue-50/40"
                      : "border-slate-100 hover:bg-slate-50"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="truncate font-medium text-slate-800">
                      {task.instruction}
                    </span>
                    <span
                      className={`shrink-0 rounded-full px-2 py-0.5 text-[10px] font-medium ${
                        task.status === "completed"
                          ? "bg-emerald-50 text-emerald-700"
                          : task.status === "running"
                            ? "bg-blue-50 text-blue-700"
                            : task.status === "failed"
                              ? "bg-rose-50 text-rose-700"
                              : "bg-slate-100 text-slate-600"
                      }`}
                    >
                      {task.status}
                    </span>
                  </div>
                  <div className="mt-1.5 flex items-center justify-between text-[10px] text-slate-400">
                    <span>
                      {task.device_serial} · {task.engine}
                      {task.memory_hits > 0 ? ` · 命中记忆 ${task.memory_hits}` : ""}
                    </span>
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        onRerunInstruction(task.instruction);
                      }}
                      className="inline-flex items-center gap-0.5 rounded bg-blue-50 px-1.5 py-0.5 font-medium text-blue-600 hover:bg-blue-100"
                    >
                      <Play className="h-2.5 w-2.5" /> 复用指令
                    </button>
                  </div>
                </div>
              );
            })
          )}
        </div>
      </div>

      {/* Right: Event Stream Replay */}
      <div className="flex min-w-0 flex-1 flex-col rounded-xl border border-slate-200/80 bg-white p-4 shadow-xs">
        <div className="mb-3 flex items-center justify-between border-b border-slate-100 pb-2.5">
          <div className="flex items-center gap-1.5">
            <Clock className="h-4 w-4 text-blue-600" />
            <h2 className="text-xs font-semibold text-slate-800">
              任务执行步骤轨迹回放 {selectedTaskId ? `(${selectedTaskId})` : ""}
            </h2>
          </div>
          <span className="text-[11px] text-slate-400">共 {events.length} 步事件</span>
        </div>

        <div className="flex-1 space-y-2 overflow-y-auto">
          {events.length === 0 ? (
            <div className="flex h-full items-center justify-center text-xs text-slate-400">
              请在左侧选择一条任务查看详细动作与坐标轨迹
            </div>
          ) : (
            events.map((ev, idx) => (
              <div
                key={`${ev.task_id}-${ev.step}-${idx}`}
                className="flex items-start gap-2.5 rounded-lg border border-slate-100 bg-slate-50/50 px-3 py-2 text-xs"
              >
                <Activity className="mt-0.5 h-3.5 w-3.5 shrink-0 text-blue-500" />
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <span className="rounded bg-slate-200/70 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-slate-700">
                      Step {ev.step} · {ev.action_type}
                    </span>
                    {ev.point && (
                      <span className="font-mono text-[10px] text-blue-600">
                        ({ev.point.x}, {ev.point.y})
                        {ev.end_point ? ` → (${ev.end_point.x}, ${ev.end_point.y})` : ""}
                      </span>
                    )}
                  </div>
                  <p className="mt-1 text-slate-700">{ev.description}</p>
                </div>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
