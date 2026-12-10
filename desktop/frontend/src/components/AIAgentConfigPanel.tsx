import { useCallback, useEffect, useState } from "react";
import {
  ArrowLeft,
  Bot,
  CheckCircle2,
  Eye,
  KeyRound,
  Plus,
  Save,
  Trash2,
  X,
} from "lucide-react";

export interface AIProfilePublic {
  id: string;
  name: string;
  role: "primary" | "vision_fallback";
  provider: string;
  base_url: string;
  model: string;
  has_api_key: boolean;
  api_key_masked: string;
  enabled: boolean;
}

export interface AIConfigResponse {
  active_primary_id: string;
  active_vision_id: string;
  profiles: AIProfilePublic[];
}

interface AIConfigModalProps {
  open: boolean;
  initialRole?: "all" | "primary" | "vision_fallback";
  backendUrl: string;
  onClose: () => void;
  onUpdated: () => void;
}

export function AIConfigModal({
  open,
  initialRole = "all",
  backendUrl,
  onClose,
  onUpdated,
}: AIConfigModalProps) {
  const [config, setConfig] = useState<AIConfigResponse | null>(null);
  const [view, setView] = useState<"list" | "form">("list");
  const [roleFilter, setRoleFilter] = useState<"all" | "primary" | "vision_fallback">(
    initialRole,
  );
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  // Form fields
  const [isEditingExisting, setIsEditingExisting] = useState(false);
  const [editId, setEditId] = useState("");
  const [editName, setEditName] = useState("");
  const [editRole, setEditRole] = useState<"primary" | "vision_fallback">("primary");
  const [editProvider, setEditProvider] = useState("openai_compatible");
  const [editBaseUrl, setEditBaseUrl] = useState("");
  const [editModel, setEditModel] = useState("");
  const [editApiKey, setEditApiKey] = useState("");

  const loadConfig = useCallback(async () => {
    try {
      const res = await fetch(`${backendUrl}/api/v1/ai/config`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      setConfig((await res.json()) as AIConfigResponse);
    } catch (err) {
      setMessage(`加载配置失败: ${err instanceof Error ? err.message : String(err)}`);
    }
  }, [backendUrl]);

  useEffect(() => {
    if (open) {
      setView("list");
      setRoleFilter(initialRole);
      setMessage(null);
      void loadConfig();
    }
  }, [open, initialRole, loadConfig]);

  if (!open) return null;

  const openEditForm = (p: AIProfilePublic) => {
    setIsEditingExisting(true);
    setEditId(p.id);
    setEditName(p.name);
    setEditRole(p.role);
    setEditProvider(p.provider);
    setEditBaseUrl(p.base_url);
    setEditModel(p.model);
    setEditApiKey("");
    setMessage(null);
    setView("form");
  };

  const openCreateForm = (defaultRole?: "primary" | "vision_fallback") => {
    const suffix = Date.now().toString().slice(-4);
    const targetRole =
      defaultRole ?? (roleFilter === "vision_fallback" ? "vision_fallback" : "primary");
    setIsEditingExisting(false);
    setEditId(`custom-${suffix}`);
    setEditName(
      targetRole === "primary" ? "自定义主推理模型" : "本地自部署视觉模型",
    );
    setEditRole(targetRole);
    setEditProvider(targetRole === "primary" ? "openai_compatible" : "self_hosted");
    setEditBaseUrl(
      targetRole === "primary"
        ? "https://api.deepseek.com/v1"
        : "http://127.0.0.1:8001/v1",
    );
    setEditModel(
      targetRole === "primary" ? "deepseek-chat" : "ByteDance-Seed/UI-TARS-1.5-7B",
    );
    setEditApiKey("");
    setMessage(null);
    setView("form");
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editId.trim() || !editName.trim() || !editBaseUrl.trim() || !editModel.trim()) {
      setMessage("请填写完整的配置 ID、显示名称、Base URL 和模型名称");
      return;
    }
    setSaving(true);
    setMessage(null);
    try {
      const res = await fetch(`${backendUrl}/api/v1/ai/config/profiles`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          id: editId.trim(),
          name: editName.trim(),
          role: editRole,
          provider: editProvider.trim() || "openai_compatible",
          base_url: editBaseUrl.trim(),
          model: editModel.trim(),
          api_key: editApiKey.trim() || null,
          enabled: true,
        }),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      setConfig((await res.json()) as AIConfigResponse);
      setView("list");
      setMessage(`已保存「${editName.trim()}」`);
      onUpdated();
    } catch (err) {
      setMessage(`保存失败: ${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setSaving(false);
    }
  };

  const handleActivate = async (role: "primary" | "vision_fallback", id: string) => {
    try {
      const body =
        role === "primary" ? { active_primary_id: id } : { active_vision_id: id };
      const res = await fetch(`${backendUrl}/api/v1/ai/config/activate`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      setConfig((await res.json()) as AIConfigResponse);
      setMessage(role === "primary" ? "已切换当前主推理 AI" : "已切换当前视觉兜底 AI");
      onUpdated();
    } catch (err) {
      setMessage(`切换失败: ${err instanceof Error ? err.message : String(err)}`);
    }
  };

  const handleDelete = async (id: string) => {
    try {
      const res = await fetch(
        `${backendUrl}/api/v1/ai/config/profiles/${encodeURIComponent(id)}`,
        { method: "DELETE" },
      );
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      setConfig((await res.json()) as AIConfigResponse);
      onUpdated();
    } catch (err) {
      setMessage(`删除失败: ${err instanceof Error ? err.message : String(err)}`);
    }
  };

  const visibleProfiles =
    config?.profiles.filter((p) => roleFilter === "all" || p.role === roleFilter) ?? [];

  return (
    <div
      onClick={onClose}
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4 backdrop-blur-[1px]"
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="flex max-h-[85vh] w-full max-w-xl flex-col overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-xl"
      >
        {/* Modal Header */}
        <div className="flex items-center justify-between border-b border-slate-100 px-5 py-3.5">
          <div className="flex items-center gap-2">
            {view === "form" && (
              <button
                type="button"
                onClick={() => {
                  setView("list");
                  setMessage(null);
                }}
                className="rounded-lg p-1 text-slate-500 hover:bg-slate-100 hover:text-slate-800"
              >
                <ArrowLeft className="h-4 w-4" />
              </button>
            )}
            <h3 className="text-sm font-semibold text-slate-900">
              {view === "list"
                ? "AI 模型配置与切换"
                : isEditingExisting
                  ? "编辑 AI 配置"
                  : "新增 AI 配置"}
            </h3>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Modal Body */}
        <div className="flex-1 overflow-y-auto px-5 py-4">
          {message && (
            <div className="mb-3 rounded-lg border border-blue-200 bg-blue-50 px-3 py-2 text-xs text-blue-800">
              {message}
            </div>
          )}

          {view === "list" ? (
            <div className="space-y-3">
              {/* Filter Tabs + Add Button */}
              <div className="flex items-center justify-between gap-2">
                <div className="inline-flex rounded-lg bg-slate-100 p-0.5 text-xs">
                  {[
                    { id: "all" as const, label: "全部" },
                    { id: "primary" as const, label: "主推理 AI" },
                    { id: "vision_fallback" as const, label: "视觉兜底 AI" },
                  ].map((t) => (
                    <button
                      key={t.id}
                      type="button"
                      onClick={() => setRoleFilter(t.id)}
                      className={`rounded-md px-2.5 py-1 font-medium transition ${
                        roleFilter === t.id
                          ? "bg-white text-slate-900 shadow-2xs"
                          : "text-slate-600 hover:text-slate-900"
                      }`}
                    >
                      {t.label}
                    </button>
                  ))}
                </div>

                <button
                  type="button"
                  onClick={() => openCreateForm()}
                  className="inline-flex items-center gap-1 rounded-lg bg-blue-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-blue-700"
                >
                  <Plus className="h-3.5 w-3.5" />
                  新增配置
                </button>
              </div>

              {/* Profiles List */}
              <div className="space-y-2.5">
                {visibleProfiles.map((p) => {
                  const isActive =
                    p.role === "primary"
                      ? config?.active_primary_id === p.id
                      : config?.active_vision_id === p.id;
                  return (
                    <div
                      key={p.id}
                      className={`rounded-xl border p-3.5 transition ${
                        isActive
                          ? "border-blue-300 bg-blue-50/30"
                          : "border-slate-200 hover:border-slate-300"
                      }`}
                    >
                      <div className="flex items-start justify-between gap-3">
                        <div className="min-w-0">
                          <div className="flex flex-wrap items-center gap-1.5">
                            {p.role === "primary" ? (
                              <Bot className="h-3.5 w-3.5 text-blue-600" />
                            ) : (
                              <Eye className="h-3.5 w-3.5 text-indigo-600" />
                            )}
                            <span className="text-xs font-semibold text-slate-900">
                              {p.name}
                            </span>
                            <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] text-slate-600">
                              {p.model}
                            </span>
                          </div>
                          <div className="mt-1 truncate font-mono text-[11px] text-slate-500">
                            {p.base_url}
                          </div>
                          <div className="mt-1 flex items-center gap-1 text-[11px] text-slate-500">
                            <KeyRound className="h-3 w-3" />
                            <span>
                              {p.has_api_key ? p.api_key_masked : "未配置 API Key"}
                            </span>
                          </div>
                        </div>

                        <div className="flex shrink-0 items-center gap-1.5">
                          <button
                            type="button"
                            disabled={isActive}
                            onClick={() => void handleActivate(p.role, p.id)}
                            className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-[11px] font-medium ${
                              isActive
                                ? "bg-emerald-50 text-emerald-700"
                                : "border border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
                            }`}
                          >
                            {isActive && <CheckCircle2 className="h-3 w-3" />}
                            {isActive ? "当前生效" : "点击启用"}
                          </button>
                          <button
                            type="button"
                            onClick={() => openEditForm(p)}
                            className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-[11px] text-slate-600 hover:bg-slate-50"
                          >
                            编辑
                          </button>
                          <button
                            type="button"
                            onClick={() => void handleDelete(p.id)}
                            title="删除"
                            className="rounded-lg p-1 text-slate-400 hover:bg-rose-50 hover:text-rose-600"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          ) : (
            <form onSubmit={(e) => void handleSave(e)} className="space-y-3 text-xs">
              {/* Quick Templates */}
              <div>
                <span className="mb-1.5 block text-[11px] text-slate-500">
                  快速填入预设模板：
                </span>
                <div className="flex flex-wrap gap-1.5">
                  <button
                    type="button"
                    onClick={() => {
                      if (!isEditingExisting) setEditId(`local-${Date.now().toString().slice(-4)}`);
                      setEditName("本地自部署 AI (vLLM / Ollama)");
                      setEditProvider("self_hosted");
                      setEditBaseUrl("http://127.0.0.1:8001/v1");
                      setEditModel("ByteDance-Seed/UI-TARS-1.5-7B");
                      setEditApiKey("EMPTY");
                    }}
                    className="rounded-md bg-slate-100 px-2.5 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-200"
                  >
                    本地自部署 (vLLM / Ollama)
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      if (!isEditingExisting) setEditId(`deepseek-${Date.now().toString().slice(-4)}`);
                      setEditName("DeepSeek 官方");
                      setEditRole("primary");
                      setEditProvider("deepseek");
                      setEditBaseUrl("https://api.deepseek.com/v1");
                      setEditModel("deepseek-chat");
                    }}
                    className="rounded-md bg-blue-50 px-2.5 py-1 text-[11px] font-medium text-blue-700 hover:bg-blue-100"
                  >
                    DeepSeek 主推理
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      if (!isEditingExisting) setEditId(`ark-${Date.now().toString().slice(-4)}`);
                      setEditName("火山方舟视觉兜底");
                      setEditRole("vision_fallback");
                      setEditProvider("volcengine_ark");
                      setEditBaseUrl("https://ark.cn-beijing.volces.com/api/v3");
                      setEditModel("doubao-seed-2-1-lite-260915");
                    }}
                    className="rounded-md bg-indigo-50 px-2.5 py-1 text-[11px] font-medium text-indigo-700 hover:bg-indigo-100"
                  >
                    火山方舟视觉
                  </button>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-2.5">
                <div>
                  <label className="mb-1 block text-slate-600">显示名称</label>
                  <input
                    value={editName}
                    onChange={(e) => setEditName(e.target.value)}
                    placeholder="例如 本地自部署 AI"
                    className="w-full rounded-lg border border-slate-200 px-2.5 py-1.5 focus:border-blue-500 focus:outline-none"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-slate-600">用途角色</label>
                  <select
                    value={editRole}
                    onChange={(e) =>
                      setEditRole(e.target.value as "primary" | "vision_fallback")
                    }
                    className="w-full rounded-lg border border-slate-200 px-2 py-1.5 focus:border-blue-500 focus:outline-none"
                  >
                    <option value="primary">主推理 AI (Mobilerun)</option>
                    <option value="vision_fallback">视觉兜底 AI (UI-TARS)</option>
                  </select>
                </div>
              </div>

              <div>
                <label className="mb-1 block text-slate-600">Base URL（OpenAI 兼容地址）</label>
                <input
                  value={editBaseUrl}
                  onChange={(e) => setEditBaseUrl(e.target.value)}
                  placeholder="http://127.0.0.1:8001/v1"
                  className="w-full rounded-lg border border-slate-200 px-2.5 py-1.5 font-mono focus:border-blue-500 focus:outline-none"
                />
              </div>

              <div className="grid grid-cols-2 gap-2.5">
                <div>
                  <label className="mb-1 block text-slate-600">模型名称 (Model)</label>
                  <input
                    value={editModel}
                    onChange={(e) => setEditModel(e.target.value)}
                    placeholder="deepseek-chat"
                    className="w-full rounded-lg border border-slate-200 px-2.5 py-1.5 font-mono focus:border-blue-500 focus:outline-none"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-slate-600">配置标识 ID</label>
                  <input
                    value={editId}
                    disabled={isEditingExisting}
                    onChange={(e) => setEditId(e.target.value)}
                    className="w-full rounded-lg border border-slate-200 px-2.5 py-1.5 font-mono disabled:bg-slate-50 disabled:text-slate-400 focus:border-blue-500 focus:outline-none"
                  />
                </div>
              </div>

              <div>
                <label className="mb-1 block text-slate-600">
                  API Key {isEditingExisting && "（留空则保留现有密钥不变）"}
                </label>
                <input
                  type="password"
                  value={editApiKey}
                  onChange={(e) => setEditApiKey(e.target.value)}
                  placeholder="sk-... 或本地部署填 EMPTY"
                  className="w-full rounded-lg border border-slate-200 px-2.5 py-1.5 font-mono focus:border-blue-500 focus:outline-none"
                />
              </div>

              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setView("list")}
                  className="rounded-lg border border-slate-200 px-3.5 py-1.5 text-xs text-slate-600 hover:bg-slate-50"
                >
                  取消
                </button>
                <button
                  type="submit"
                  disabled={saving}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-4 py-1.5 text-xs font-medium text-white hover:bg-blue-700 disabled:opacity-50"
                >
                  <Save className="h-3.5 w-3.5" />
                  {saving ? "保存中..." : "保存配置"}
                </button>
              </div>
            </form>
          )}
        </div>
      </div>
    </div>
  );
}
