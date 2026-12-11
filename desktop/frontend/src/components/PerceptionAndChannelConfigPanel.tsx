import { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  Bot,
  CheckCircle2,
  Cpu,
  Eye,
  Globe,
  Plus,
  RefreshCw,
  Rss,
  Save,
  Send,
  Smartphone,
  Trash2,
  Zap,
} from "lucide-react";
import type {
  DeviceInfo,
  NotifierChannelPublicView,
  NotifierChannelUpdate,
  NotifierPlatform,
  NotifierSendResult,
  OCRRuntimeStatus,
  RssSourceItem,
  ScreenPostDigest,
} from "../types/api";
import {
  benchmarkDeviceOcr,
  fetchNotifiersConfig,
  fetchOcrRuntimeStatus,
  fetchRssSources,
  testNotifiersSend,
  updateNotifiersConfig,
  updateRssSources,
} from "../lib/api";

interface PerceptionAndChannelConfigPanelProps {
  backendUrl: string;
  devices: DeviceInfo[];
}

export function PerceptionAndChannelConfigPanel({
  backendUrl,
  devices,
}: PerceptionAndChannelConfigPanelProps) {
  // OCR states
  const [ocrStatus, setOcrStatus] = useState<OCRRuntimeStatus | null>(null);
  const [loadingOcr, setLoadingOcr] = useState(false);
  const [selectedSerial, setSelectedSerial] = useState<string>("");
  const [benchmarking, setBenchmarking] = useState(false);
  const [benchmarkResult, setBenchmarkResult] = useState<ScreenPostDigest | null>(null);
  const [ocrError, setOcrError] = useState<string | null>(null);

  // Notifiers states
  const [notifiers, setNotifiers] = useState<NotifierChannelPublicView[]>([]);
  const [savingNotifiers, setSavingNotifiers] = useState(false);
  const [notifierEdits, setNotifierEdits] = useState<Record<string, {
    enabled: boolean;
    webhookUrl: string;
    secret: string;
    botToken: string;
    chatId: string;
  }>>({});
  const [testSending, setTestSending] = useState(false);
  const [testResults, setTestResults] = useState<NotifierSendResult[] | null>(null);

  // RSS sources states
  const [rssSources, setRssSources] = useState<RssSourceItem[]>([]);
  const [loadingRss, setLoadingRss] = useState(false);
  const [savingRss, setSavingRss] = useState(false);
  const [newRssName, setNewRssName] = useState("");
  const [newRssUrl, setNewRssUrl] = useState("");
  const [newRssTags, setNewRssTags] = useState("");

  const [activeTab, setActiveTab] = useState<"ocr" | "notifiers" | "rss">("ocr");

  // Load OCR status
  const loadOcrStatus = useCallback(async () => {
    setLoadingOcr(true);
    setOcrError(null);
    try {
      const res = await fetchOcrRuntimeStatus(backendUrl);
      setOcrStatus(res);
    } catch (err) {
      setOcrError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoadingOcr(false);
    }
  }, [backendUrl]);

  // Load Notifiers config
  const loadNotifiers = useCallback(async () => {
    try {
      const res = await fetchNotifiersConfig(backendUrl);
      setNotifiers(res.channels);
      const initEdits: typeof notifierEdits = {};
      for (const ch of res.channels) {
        initEdits[ch.platform] = {
          enabled: ch.enabled,
          webhookUrl: "",
          secret: "",
          botToken: "",
          chatId: ch.chat_id || "",
        };
      }
      setNotifierEdits(initEdits);
    } catch (err) {
      console.error("加载通知渠道配置失败:", err);
    }
  }, [backendUrl]);

  // Load RSS sources
  const loadRssSources = useCallback(async () => {
    setLoadingRss(true);
    try {
      const res = await fetchRssSources(backendUrl);
      setRssSources(res);
    } catch (err) {
      console.error("加载 RSS 订阅源失败:", err);
    } finally {
      setLoadingRss(false);
    }
  }, [backendUrl]);

  useEffect(() => {
    void loadOcrStatus();
    void loadNotifiers();
    void loadRssSources();
  }, [loadOcrStatus, loadNotifiers, loadRssSources]);

  // Default serial selection
  useEffect(() => {
    if (!selectedSerial && devices.length > 0) {
      setSelectedSerial(devices[0].serial);
    }
  }, [devices, selectedSerial]);

  // Run OCR benchmark
  const handleRunOcrBenchmark = async () => {
    if (!selectedSerial) return;
    setBenchmarking(true);
    setOcrError(null);
    try {
      const res = await benchmarkDeviceOcr(backendUrl, selectedSerial);
      setBenchmarkResult(res);
    } catch (err) {
      setOcrError(err instanceof Error ? err.message : String(err));
    } finally {
      setBenchmarking(false);
    }
  };

  // Save notifiers config
  const handleSaveNotifiers = async () => {
    setSavingNotifiers(true);
    try {
      const updates: NotifierChannelUpdate[] = (
        ["feishu", "dingtalk", "telegram"] as NotifierPlatform[]
      ).map((platform) => {
        const edit = notifierEdits[platform];
        return {
          platform,
          enabled: edit?.enabled ?? false,
          webhook_url: edit?.webhookUrl ? edit.webhookUrl : undefined,
          secret: edit?.secret ? edit.secret : undefined,
          bot_token: edit?.botToken ? edit.botToken : undefined,
          chat_id: edit?.chatId ? edit.chatId : undefined,
        };
      });
      const res = await updateNotifiersConfig(backendUrl, updates);
      setNotifiers(res.channels);
    } catch (err) {
      console.error("保存通知配置失败:", err);
    } finally {
      setSavingNotifiers(false);
    }
  };

  // Test notifiers send
  const handleTestSend = async (platform?: NotifierPlatform) => {
    setTestSending(true);
    setTestResults(null);
    try {
      const res = await testNotifiersSend(backendUrl, {
        platform: platform || null,
        message: "【Xore 连通性测试】晨间选题放行通知配置测试成功！",
      });
      setTestResults(res);
    } catch (err) {
      console.error("测试发送失败:", err);
    } finally {
      setTestSending(false);
    }
  };

  // Add new RSS
  const handleAddRss = async () => {
    if (!newRssName.trim() || !newRssUrl.trim()) return;
    setSavingRss(true);
    try {
      const tags = newRssTags
        .split(/[，,、\s]+/)
        .map((t) => t.trim())
        .filter(Boolean);
      const newSource: RssSourceItem = {
        source_id: `rss_${Date.now()}`,
        name: newRssName.trim(),
        url: newRssUrl.trim(),
        niche_tags: tags,
        enabled: true,
      };
      const updated = await updateRssSources(backendUrl, [...rssSources, newSource]);
      setRssSources(updated);
      setNewRssName("");
      setNewRssUrl("");
      setNewRssTags("");
    } catch (err) {
      console.error("添加 RSS 订阅源失败:", err);
    } finally {
      setSavingRss(false);
    }
  };

  // Delete RSS
  const handleDeleteRss = async (sourceId: string) => {
    setSavingRss(true);
    try {
      const updated = await updateRssSources(
        backendUrl,
        rssSources.filter((s) => s.source_id !== sourceId),
      );
      setRssSources(updated);
    } catch (err) {
      console.error("删除 RSS 订阅源失败:", err);
    } finally {
      setSavingRss(false);
    }
  };

  return (
    <div className="space-y-6">
      {/* Top Header & Sub-Tabs */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 border-b pb-4">
        <div>
          <h2 className="text-xl font-bold flex items-center gap-2">
            <Eye className="w-5 h-5 text-indigo-600" />
            只读感知与通知通道配置 (Phase D)
          </h2>
          <p className="text-sm text-gray-500 mt-1">
            RapidOCR 读屏加速、飞书/钉钉/TG 晨间选题推送与安全 RSS 订阅源管理
          </p>
        </div>
        <div className="flex gap-2 bg-gray-100 p-1 rounded-lg self-start sm:self-auto">
          <button
            onClick={() => setActiveTab("ocr")}
            className={`px-3 py-1.5 text-xs font-medium rounded-md transition-colors ${
              activeTab === "ocr" ? "bg-white shadow text-indigo-600" : "text-gray-600 hover:text-gray-900"
            }`}
          >
            <Cpu className="w-3.5 h-3.5 inline-block mr-1" />
            RapidOCR 测速
          </button>
          <button
            onClick={() => setActiveTab("notifiers")}
            className={`px-3 py-1.5 text-xs font-medium rounded-md transition-colors ${
              activeTab === "notifiers"
                ? "bg-white shadow text-indigo-600"
                : "text-gray-600 hover:text-gray-900"
            }`}
          >
            <Bot className="w-3.5 h-3.5 inline-block mr-1" />
            IM 机器人通知
          </button>
          <button
            onClick={() => setActiveTab("rss")}
            className={`px-3 py-1.5 text-xs font-medium rounded-md transition-colors ${
              activeTab === "rss" ? "bg-white shadow text-indigo-600" : "text-gray-600 hover:text-gray-900"
            }`}
          >
            <Rss className="w-3.5 h-3.5 inline-block mr-1" />
            RSS 订阅源
          </button>
        </div>
      </div>

      {/* Tab 1: RapidOCR Engine & Real-Time Benchmark */}
      {activeTab === "ocr" && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          {/* Status Card */}
          <div className="border rounded-xl p-5 bg-white shadow-sm space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="font-semibold text-gray-900 flex items-center gap-2">
                <Cpu className="w-4 h-4 text-indigo-600" />
                OCR 运行时状态
              </h3>
              <button
                onClick={() => void loadOcrStatus()}
                disabled={loadingOcr}
                className="p-1 text-gray-400 hover:text-gray-600 rounded"
              >
                <RefreshCw className={`w-4 h-4 ${loadingOcr ? "animate-spin" : ""}`} />
              </button>
            </div>

            {ocrStatus ? (
              <div className="space-y-3 text-sm">
                <div className="flex items-center justify-between">
                  <span className="text-gray-500">可用状态:</span>
                  <span
                    className={`inline-flex items-center gap-1 font-medium ${
                      ocrStatus.available ? "text-emerald-600" : "text-rose-600"
                    }`}
                  >
                    {ocrStatus.available ? (
                      <CheckCircle2 className="w-4 h-4" />
                    ) : (
                      <AlertTriangle className="w-4 h-4" />
                    )}
                    {ocrStatus.available ? "已就绪" : "不可用"}
                  </span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-gray-500">当前推理 Provider:</span>
                  <span className="font-mono text-xs bg-gray-100 px-2 py-0.5 rounded font-medium">
                    {ocrStatus.active_provider}
                  </span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-gray-500">CUDA 加速:</span>
                  <span className="font-medium text-xs">
                    {ocrStatus.using_cuda ? "🚀 已激活" : "无感 CPU 降级"}
                  </span>
                </div>
                {ocrStatus.fallback_reason && (
                  <p className="text-xs text-amber-700 bg-amber-50 p-2 rounded border border-amber-200">
                    {ocrStatus.fallback_reason}
                  </p>
                )}
                <div className="pt-2 border-t text-xs text-gray-400">
                  支持 Provider: {ocrStatus.providers.join(", ") || "CPU"}
                </div>
              </div>
            ) : (
              <div className="text-sm text-gray-400 py-6 text-center">正在检测 OCR 引擎...</div>
            )}
          </div>

          {/* Benchmark Card */}
          <div className="lg:col-span-2 border rounded-xl p-5 bg-white shadow-sm space-y-4">
            <h3 className="font-semibold text-gray-900 flex items-center gap-2">
              <Zap className="w-4 h-4 text-amber-500" />
              在线真机读屏基准测速
            </h3>

            <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-3">
              <div className="flex-1 flex items-center gap-2 border rounded-lg px-3 py-2 bg-gray-50">
                <Smartphone className="w-4 h-4 text-gray-500" />
                <select
                  value={selectedSerial}
                  onChange={(e) => setSelectedSerial(e.target.value)}
                  className="bg-transparent flex-1 text-sm outline-none"
                >
                  {devices.length === 0 && <option value="">暂无在线设备</option>}
                  {devices.map((d) => (
                    <option key={d.serial} value={d.serial}>
                      {d.serial} ({d.model || "Android"})
                    </option>
                  ))}
                </select>
              </div>

              <button
                onClick={() => void handleRunOcrBenchmark()}
                disabled={!selectedSerial || benchmarking}
                className="px-4 py-2 bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 text-white text-sm font-medium rounded-lg flex items-center justify-center gap-2 transition-colors shadow-sm"
              >
                <Zap className={`w-4 h-4 ${benchmarking ? "animate-spin" : ""}`} />
                {benchmarking ? "截屏识别中..." : "实时截屏测速"}
              </button>
            </div>

            {ocrError && (
              <div className="p-3 bg-rose-50 border border-rose-200 text-rose-700 text-xs rounded-lg">
                测速失败: {ocrError}
              </div>
            )}

            {benchmarkResult && (
              <div className="border rounded-lg p-4 bg-gray-50 space-y-3 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b pb-2">
                  <div className="flex items-center gap-2">
                    <span className="font-bold text-sm text-gray-900">
                      ⚡ 耗时: {benchmarkResult.ocr_elapsed_ms} ms
                    </span>
                    <span className="bg-indigo-100 text-indigo-700 px-2 py-0.5 rounded font-mono">
                      {benchmarkResult.ocr_line_count} 行 OCR 识别
                    </span>
                  </div>
                  {benchmarkResult.risk_warning_detected ? (
                    <span className="bg-rose-100 text-rose-700 font-bold px-2 py-0.5 rounded flex items-center gap-1">
                      <AlertTriangle className="w-3.5 h-3.5" />
                      {benchmarkResult.risk_warning_detail || "检测到风控验证"}
                    </span>
                  ) : (
                    <span className="bg-emerald-100 text-emerald-700 font-medium px-2 py-0.5 rounded">
                      ✓ 无风控/滑块
                    </span>
                  )}
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-gray-700">
                  <div>
                    <span className="text-gray-400">提取标题:</span>{" "}
                    <span className="font-medium text-gray-900">
                      {benchmarkResult.title || "（未识别到明显标题）"}
                    </span>
                  </div>
                  <div>
                    <span className="text-gray-400">提取作者:</span>{" "}
                    <span className="font-medium text-gray-900">
                      {benchmarkResult.author || "（未知）"}
                    </span>
                  </div>
                  <div className="sm:col-span-2">
                    <span className="text-gray-400">摘要预览:</span>{" "}
                    <span>{benchmarkResult.body_summary || "（空白）"}</span>
                  </div>
                  <div className="sm:col-span-2 flex gap-4 text-gray-500">
                    <span>👍 赞: {benchmarkResult.likes_count}</span>
                    <span>⭐ 藏: {benchmarkResult.collects_count}</span>
                    <span>💬 评: {benchmarkResult.comments_count}</span>
                    <span>🏷️ 话题: {benchmarkResult.hashtags.join(", ") || "无"}</span>
                  </div>
                </div>

                {benchmarkResult.llm_context_preview && (
                  <div className="pt-2">
                    <div className="text-gray-400 mb-1 font-mono">
                      低 Token 坐标上下文注入预览:
                    </div>
                    <pre className="p-2 bg-gray-900 text-emerald-400 rounded text-[11px] overflow-x-auto max-h-36">
                      {benchmarkResult.llm_context_preview}
                    </pre>
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      )}

      {/* Tab 2: IM Notifiers */}
      {activeTab === "notifiers" && (
        <div className="space-y-6">
          <div className="flex items-center justify-between">
            <p className="text-sm text-gray-500">
              配置飞书、钉钉自定义机器人或 Telegram Bot，每日晨间推送 Top 2~3 高分选题简报并支持快捷放行。
            </p>
            <div className="flex gap-2">
              <button
                onClick={() => void handleTestSend()}
                disabled={testSending}
                className="px-3 py-1.5 border rounded-lg text-xs font-medium text-gray-700 hover:bg-gray-50 flex items-center gap-1.5"
              >
                <Send className="w-3.5 h-3.5" />
                {testSending ? "测试中..." : "全渠道测试"}
              </button>
              <button
                onClick={() => void handleSaveNotifiers()}
                disabled={savingNotifiers}
                className="px-3 py-1.5 bg-indigo-600 hover:bg-indigo-700 text-white rounded-lg text-xs font-medium flex items-center gap-1.5 shadow-sm"
              >
                <Save className="w-3.5 h-3.5" />
                {savingNotifiers ? "保存中..." : "保存配置"}
              </button>
            </div>
          </div>

          {testResults && (
            <div className="space-y-1 p-3 bg-gray-50 border rounded-lg text-xs">
              <span className="font-semibold text-gray-700">发送测试结果:</span>
              {testResults.map((r, i) => (
                <div key={i} className="flex items-center gap-2">
                  <span
                    className={`font-mono px-1.5 py-0.5 rounded text-[11px] ${
                      r.delivered ? "bg-emerald-100 text-emerald-700" : "bg-rose-100 text-rose-700"
                    }`}
                  >
                    {r.channel}
                  </span>
                  <span className="text-gray-600">{r.detail}</span>
                </div>
              ))}
            </div>
          )}

          <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
            {/* Feishu Card */}
            <div className="border rounded-xl p-5 bg-white shadow-sm space-y-4">
              <div className="flex items-center justify-between">
                <span className="font-bold text-gray-900 flex items-center gap-2">
                  <Bot className="w-4 h-4 text-blue-600" />
                  飞书自定义机器人
                </span>
                <label className="relative inline-flex items-center cursor-pointer">
                  <input
                    type="checkbox"
                    checked={notifierEdits["feishu"]?.enabled ?? false}
                    onChange={(e) =>
                      setNotifierEdits((prev) => ({
                        ...prev,
                        feishu: { ...prev.feishu, enabled: e.target.checked },
                      }))
                    }
                    className="sr-only peer"
                  />
                  <div className="w-9 h-5 bg-gray-200 peer-focus:outline-none rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:border-gray-300 after:border after:rounded-full after:h-4 after:w-4 after:transition-all peer-checked:bg-indigo-600"></div>
                </label>
              </div>

              <div className="space-y-3 text-xs">
                <div>
                  <label className="text-gray-600 block mb-1">Webhook URL</label>
                  <input
                    type="text"
                    placeholder="https://open.feishu.cn/open-apis/bot/v2/hook/..."
                    value={notifierEdits["feishu"]?.webhookUrl || ""}
                    onChange={(e) =>
                      setNotifierEdits((prev) => ({
                        ...prev,
                        feishu: { ...prev.feishu, webhookUrl: e.target.value },
                      }))
                    }
                    className="w-full border rounded px-2.5 py-1.5 outline-none focus:border-indigo-500 font-mono text-[11px]"
                  />
                  {notifiers.find((n) => n.platform === "feishu")?.masked_target && (
                    <span className="text-[10px] text-gray-400 mt-0.5 block">
                      已保存: {notifiers.find((n) => n.platform === "feishu")?.masked_target}
                    </span>
                  )}
                </div>
                <div>
                  <label className="text-gray-600 block mb-1">安全签名密钥 (Secret · 可选)</label>
                  <input
                    type="password"
                    placeholder="留空则不校验签名"
                    value={notifierEdits["feishu"]?.secret || ""}
                    onChange={(e) =>
                      setNotifierEdits((prev) => ({
                        ...prev,
                        feishu: { ...prev.feishu, secret: e.target.value },
                      }))
                    }
                    className="w-full border rounded px-2.5 py-1.5 outline-none focus:border-indigo-500 font-mono text-[11px]"
                  />
                </div>
              </div>
            </div>

            {/* DingTalk Card */}
            <div className="border rounded-xl p-5 bg-white shadow-sm space-y-4">
              <div className="flex items-center justify-between">
                <span className="font-bold text-gray-900 flex items-center gap-2">
                  <Bot className="w-4 h-4 text-cyan-600" />
                  钉钉自定义机器人
                </span>
                <label className="relative inline-flex items-center cursor-pointer">
                  <input
                    type="checkbox"
                    checked={notifierEdits["dingtalk"]?.enabled ?? false}
                    onChange={(e) =>
                      setNotifierEdits((prev) => ({
                        ...prev,
                        dingtalk: { ...prev.dingtalk, enabled: e.target.checked },
                      }))
                    }
                    className="sr-only peer"
                  />
                  <div className="w-9 h-5 bg-gray-200 peer-focus:outline-none rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:border-gray-300 after:border after:rounded-full after:h-4 after:w-4 after:transition-all peer-checked:bg-indigo-600"></div>
                </label>
              </div>

              <div className="space-y-3 text-xs">
                <div>
                  <label className="text-gray-600 block mb-1">Webhook URL</label>
                  <input
                    type="text"
                    placeholder="https://oapi.dingtalk.com/robot/send?access_token=..."
                    value={notifierEdits["dingtalk"]?.webhookUrl || ""}
                    onChange={(e) =>
                      setNotifierEdits((prev) => ({
                        ...prev,
                        dingtalk: { ...prev.dingtalk, webhookUrl: e.target.value },
                      }))
                    }
                    className="w-full border rounded px-2.5 py-1.5 outline-none focus:border-indigo-500 font-mono text-[11px]"
                  />
                  {notifiers.find((n) => n.platform === "dingtalk")?.masked_target && (
                    <span className="text-[10px] text-gray-400 mt-0.5 block">
                      已保存: {notifiers.find((n) => n.platform === "dingtalk")?.masked_target}
                    </span>
                  )}
                </div>
                <div>
                  <label className="text-gray-600 block mb-1">加签密钥 (SEC... · 可选)</label>
                  <input
                    type="password"
                    placeholder="留空则使用自定义关键词校验"
                    value={notifierEdits["dingtalk"]?.secret || ""}
                    onChange={(e) =>
                      setNotifierEdits((prev) => ({
                        ...prev,
                        dingtalk: { ...prev.dingtalk, secret: e.target.value },
                      }))
                    }
                    className="w-full border rounded px-2.5 py-1.5 outline-none focus:border-indigo-500 font-mono text-[11px]"
                  />
                </div>
              </div>
            </div>

            {/* Telegram Card */}
            <div className="border rounded-xl p-5 bg-white shadow-sm space-y-4">
              <div className="flex items-center justify-between">
                <span className="font-bold text-gray-900 flex items-center gap-2">
                  <Bot className="w-4 h-4 text-sky-500" />
                  Telegram Bot
                </span>
                <label className="relative inline-flex items-center cursor-pointer">
                  <input
                    type="checkbox"
                    checked={notifierEdits["telegram"]?.enabled ?? false}
                    onChange={(e) =>
                      setNotifierEdits((prev) => ({
                        ...prev,
                        telegram: { ...prev.telegram, enabled: e.target.checked },
                      }))
                    }
                    className="sr-only peer"
                  />
                  <div className="w-9 h-5 bg-gray-200 peer-focus:outline-none rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:border-gray-300 after:border after:rounded-full after:h-4 after:w-4 after:transition-all peer-checked:bg-indigo-600"></div>
                </label>
              </div>

              <div className="space-y-3 text-xs">
                <div>
                  <label className="text-gray-600 block mb-1">Bot Token</label>
                  <input
                    type="password"
                    placeholder="123456:ABC-DEF..."
                    value={notifierEdits["telegram"]?.botToken || ""}
                    onChange={(e) =>
                      setNotifierEdits((prev) => ({
                        ...prev,
                        telegram: { ...prev.telegram, botToken: e.target.value },
                      }))
                    }
                    className="w-full border rounded px-2.5 py-1.5 outline-none focus:border-indigo-500 font-mono text-[11px]"
                  />
                  {notifiers.find((n) => n.platform === "telegram")?.masked_target && (
                    <span className="text-[10px] text-gray-400 mt-0.5 block">
                      已保存: {notifiers.find((n) => n.platform === "telegram")?.masked_target}
                    </span>
                  )}
                </div>
                <div>
                  <label className="text-gray-600 block mb-1">Chat ID</label>
                  <input
                    type="text"
                    placeholder="@channel 或 用户数字 ID"
                    value={notifierEdits["telegram"]?.chatId || ""}
                    onChange={(e) =>
                      setNotifierEdits((prev) => ({
                        ...prev,
                        telegram: { ...prev.telegram, chatId: e.target.value },
                      }))
                    }
                    className="w-full border rounded px-2.5 py-1.5 outline-none focus:border-indigo-500 font-mono text-[11px]"
                  />
                </div>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Tab 3: RSS Feed Management */}
      {activeTab === "rss" && (
        <div className="space-y-6">
          <div className="border rounded-xl p-5 bg-white shadow-sm space-y-4">
            <h3 className="font-semibold text-gray-900 flex items-center gap-2">
              <Plus className="w-4 h-4 text-indigo-600" />
              添加外部 RSS / Atom 订阅源 (内置 SSRF 防护)
            </h3>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <input
                type="text"
                placeholder="源名称 (如: 少数派)"
                value={newRssName}
                onChange={(e) => setNewRssName(e.target.value)}
                className="border rounded px-3 py-2 text-xs outline-none focus:border-indigo-500"
              />
              <input
                type="url"
                placeholder="https://.../feed.xml"
                value={newRssUrl}
                onChange={(e) => setNewRssUrl(e.target.value)}
                className="border rounded px-3 py-2 text-xs outline-none focus:border-indigo-500 font-mono"
              />
              <div className="flex gap-2">
                <input
                  type="text"
                  placeholder="赛道标签 (逗号分隔)"
                  value={newRssTags}
                  onChange={(e) => setNewRssTags(e.target.value)}
                  className="border rounded px-3 py-2 text-xs outline-none focus:border-indigo-500 flex-1"
                />
                <button
                  onClick={() => void handleAddRss()}
                  disabled={savingRss || !newRssName.trim() || !newRssUrl.trim()}
                  className="px-4 py-2 bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 text-white rounded text-xs font-medium shrink-0"
                >
                  添加
                </button>
              </div>
            </div>
          </div>

          <div className="border rounded-xl p-5 bg-white shadow-sm space-y-3">
            <div className="flex items-center justify-between">
              <h3 className="font-semibold text-gray-900 flex items-center gap-2">
                <Globe className="w-4 h-4 text-indigo-600" />
                已配置订阅源清单 ({rssSources.length})
              </h3>
              <button
                onClick={() => void loadRssSources()}
                disabled={loadingRss}
                className="p-1 text-gray-400 hover:text-gray-600 rounded"
              >
                <RefreshCw className={`w-4 h-4 ${loadingRss ? "animate-spin" : ""}`} />
              </button>
            </div>

            <div className="divide-y">
              {rssSources.map((source) => (
                <div key={source.source_id} className="py-3 flex items-center justify-between gap-4">
                  <div className="space-y-1">
                    <div className="flex items-center gap-2">
                      <span className="font-medium text-sm text-gray-900">{source.name}</span>
                      {source.niche_tags.map((t, i) => (
                        <span key={i} className="bg-gray-100 text-gray-600 px-1.5 py-0.5 rounded text-[11px]">
                          {t}
                        </span>
                      ))}
                    </div>
                    <p className="text-xs text-gray-400 font-mono truncate max-w-xl">
                      {source.url}
                    </p>
                  </div>
                  <button
                    onClick={() => void handleDeleteRss(source.source_id)}
                    className="p-1.5 text-gray-400 hover:text-rose-600 rounded transition-colors"
                  >
                    <Trash2 className="w-4 h-4" />
                  </button>
                </div>
              ))}
              {rssSources.length === 0 && (
                <p className="py-6 text-center text-sm text-gray-400">暂无 RSS 订阅源</p>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
