import React, { useEffect, useState } from "react";
import {
  BookOpen,
  BrainCircuit,
  CheckCircle2,
  AlertTriangle,
  Send,
  Layers,
  Sparkles,
  RefreshCw,
  TrendingUp,
  RotateCcw,
  Plus,
  Link2,
} from "lucide-react";
import {
  CreationDraftVariant,
  WikiDocSummary,
  WikiDocDetail,
  SocialAccount,
  WeeklyReviewReport,
  MemoryItem,
  ExternalWikiStatusResponse,
} from "../types/api";
import {
  fetchWikiDocs,
  fetchWikiDocDetail,
  saveWikiDoc,
  createDraftVariants,
  fetchAccountDrafts,
  fetchAccountMemories,
  addAccountMemory,
  executePublish,
  generateWeeklyReview,
  applyWeeklyReview,
  fetchExternalWikiStatus,
  updateExternalWikiConfig,
  testExternalWikiConnection,
} from "../lib/api";

interface ProductionWorkshopPanelProps {
  baseUrl: string;
  accounts: SocialAccount[];
  selectedAccountId: string | null;
  onSelectAccount: (id: string) => void;
}

export const ProductionWorkshopPanel: React.FC<ProductionWorkshopPanelProps> = ({
  baseUrl,
  accounts,
  selectedAccountId,
  onSelectAccount,
}) => {
  const [activeTab, setActiveTab] = useState<"drafts" | "wiki" | "memory" | "review">("drafts");
  const [drafts, setDrafts] = useState<CreationDraftVariant[]>([]);
  const [wikiDocs, setWikiDocs] = useState<WikiDocSummary[]>([]);
  const [selectedDoc, setSelectedDoc] = useState<WikiDocDetail | null>(null);
  const [memories, setMemories] = useState<MemoryItem[]>([]);
  const [weeklyReport, setWeeklyReport] = useState<WeeklyReviewReport | null>(null);
  const [loading, setLoading] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  // Draft Creation Form
  const [topicTitle, setTopicTitle] = useState("");
  const [variantCount] = useState(3);
  const [generateCards, setGenerateCards] = useState(true);

  // Wiki Editor Form
  const [wikiTitle, setWikiTitle] = useState("");
  const [wikiFilename, setWikiFilename] = useState("");
  const [wikiType, setWikiType] = useState<"fact" | "insight">("fact");
  const [wikiContent, setWikiContent] = useState("");

  // External LLM Wiki (nashsu/llm_wiki)
  const [extWikiStatus, setExtWikiStatus] = useState<ExternalWikiStatusResponse | null>(null);
  const [extWikiConnecting, setExtWikiConnecting] = useState(false);

  // Memory Form
  const [memSubject, setMemSubject] = useState("operator_preference");
  const [memContent, setMemContent] = useState("");

  // Load account data
  const loadData = async () => {
    if (!selectedAccountId) return;
    setLoading(true);
    setMessage(null);
    try {
      const [dList, wList, mList, extStatus] = await Promise.all([
        fetchAccountDrafts(baseUrl, selectedAccountId).catch(() => []),
        fetchWikiDocs(baseUrl, selectedAccountId).catch(() => []),
        fetchAccountMemories(baseUrl, selectedAccountId).catch(() => []),
        fetchExternalWikiStatus(baseUrl).catch(() => null),
      ]);
      setDrafts(dList);
      setWikiDocs(wList);
      setMemories(mList);
      setExtWikiStatus(extStatus);
    } catch (err) {
      setMessage(`加载数据失败: ${(err as Error).message}`);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData();
  }, [baseUrl, selectedAccountId]);

  const handleCreateDrafts = async () => {
    if (!selectedAccountId || !topicTitle.trim()) return;
    setLoading(true);
    try {
      const newVariants = await createDraftVariants(baseUrl, selectedAccountId, {
        account_id: selectedAccountId,
        topic_title: topicTitle.trim(),
        variant_count: variantCount,
        generate_cards: generateCards,
      });
      setDrafts((prev) => [...newVariants, ...prev]);
      setTopicTitle("");
      setMessage(`成功起草 ${newVariants.length} 个创意版本！已完成独立质检。`);
    } catch (err) {
      setMessage(`起草草稿失败: ${(err as Error).message}`);
    } finally {
      setLoading(false);
    }
  };

  const handlePublishDraft = async (draft: CreationDraftVariant) => {
    if (!selectedAccountId) return;
    setLoading(true);
    try {
      const res = await executePublish(baseUrl, selectedAccountId, {
        account_id: selectedAccountId,
        draft_id: draft.variant_id,
        title: draft.cover_title,
        body_text: draft.body_text,
        tags: draft.tags,
        channel_mode: "mobile_draft_auto",
      });
      if (res.success) {
        setMessage(`发布指令已执行: ${res.detail}`);
      } else {
        setMessage(`发布未能全自动执行: ${res.detail}`);
      }
    } catch (err) {
      setMessage(`发布失败: ${(err as Error).message}`);
    } finally {
      setLoading(false);
    }
  };

  const handleSaveWiki = async () => {
    if (!selectedAccountId || !wikiTitle.trim() || !wikiFilename.trim() || !wikiContent.trim()) {
      setMessage("请完整填写标题、文件名与内容");
      return;
    }
    setLoading(true);
    try {
      const doc = await saveWikiDoc(
        baseUrl,
        selectedAccountId,
        {
          doc_type: wikiType,
          filename: wikiFilename.endsWith(".md") ? wikiFilename : `${wikiFilename}.md`,
          title: wikiTitle.trim(),
          content: wikiContent,
        },
        true // isOperatorHuman
      );
      setSelectedDoc(doc);
      setMessage(`知识库文档 [${doc.title}] 保存成功！`);
      const wList = await fetchWikiDocs(baseUrl, selectedAccountId);
      setWikiDocs(wList);
    } catch (err) {
      setMessage(`保存知识库失败: ${(err as Error).message}`);
    } finally {
      setLoading(false);
    }
  };

  const handleAddMemory = async () => {
    if (!selectedAccountId || !memContent.trim()) return;
    setLoading(true);
    try {
      const mem = await addAccountMemory(baseUrl, selectedAccountId, {
        account_id: selectedAccountId,
        subject_id: memSubject.trim(),
        content: memContent.trim(),
      });
      setMemories((prev) => [mem, ...prev]);
      setMemContent("");
      setMessage("偏好/买家记忆已写入嵌入式记忆中枢！");
    } catch (err) {
      setMessage(`添加记忆失败: ${(err as Error).message}`);
    } finally {
      setLoading(false);
    }
  };

  const handleGenerateReview = async () => {
    if (!selectedAccountId) return;
    setLoading(true);
    try {
      const rep = await generateWeeklyReview(baseUrl, selectedAccountId);
      setWeeklyReport(rep);
      setMessage("周度策略复盘报告已自动合成！");
    } catch (err) {
      setMessage(`生成周报失败: ${(err as Error).message}`);
    } finally {
      setLoading(false);
    }
  };

  const handleApplyReview = async () => {
    if (!weeklyReport) return;
    setLoading(true);
    try {
      await applyWeeklyReview(baseUrl, {
        report_id: weeklyReport.report_id,
        apply_forbidden_words: weeklyReport.suggested_constitution_edits.slice(0, 2),
        apply_ai_hallmarks: weeklyReport.suggested_constitution_edits.slice(2),
        operator_name: "workbench_operator",
      });
      setWeeklyReport((prev) => (prev ? { ...prev, applied_to_constitution: true } : null));
      setMessage("复盘结论已成功反写至账号宪法与知识库洞察！进化闭环达成。");
    } catch (err) {
      setMessage(`应用反写失败: ${(err as Error).message}`);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="flex h-full flex-col bg-slate-50 text-slate-900">
      {/* Top Header */}
      <div className="flex items-center justify-between border-b bg-white px-6 py-4 shadow-sm">
        <div className="flex items-center space-x-3">
          <div className="rounded-lg bg-indigo-600 p-2 text-white">
            <Sparkles className="h-5 w-5" />
          </div>
          <div>
            <h1 className="text-lg font-bold">生产与质检车间 & 受控执行飞轮</h1>
            <p className="text-xs text-slate-500">
              LLM Wiki 知识弹药库 · 3:4 图文卡片渲染 · 独立质检打回 · 受控发布与策略进化
            </p>
          </div>
        </div>

        {/* Account Selector */}
        <div className="flex items-center space-x-3">
          <select
            className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium shadow-sm"
            value={selectedAccountId || ""}
            onChange={(e) => onSelectAccount(e.target.value)}
          >
            {accounts.map((acc) => (
              <option key={acc.account_id} value={acc.account_id}>
                {acc.display_name} ({acc.platform})
              </option>
            ))}
          </select>
          <button
            onClick={loadData}
            disabled={loading}
            className="rounded-md border border-slate-200 bg-white p-2 text-slate-600 hover:bg-slate-50"
            title="刷新数据"
          >
            <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} />
          </button>
        </div>
      </div>

      {/* Message alert banner */}
      {message && (
        <div className="bg-indigo-50 border-b border-indigo-100 px-6 py-2 text-xs text-indigo-700 flex items-center justify-between">
          <span>{message}</span>
          <button onClick={() => setMessage(null)} className="font-bold">×</button>
        </div>
      )}

      {/* Nav Tabs */}
      <div className="flex border-b bg-white px-6">
        <button
          onClick={() => setActiveTab("drafts")}
          className={`flex items-center space-x-2 border-b-2 px-4 py-3 text-sm font-semibold transition-colors ${
            activeTab === "drafts"
              ? "border-indigo-600 text-indigo-600"
              : "border-transparent text-slate-500 hover:text-slate-800"
          }`}
        >
          <Layers className="h-4 w-4" />
          <span>多版本创作与质检 ({drafts.length})</span>
        </button>
        <button
          onClick={() => setActiveTab("wiki")}
          className={`flex items-center space-x-2 border-b-2 px-4 py-3 text-sm font-semibold transition-colors ${
            activeTab === "wiki"
              ? "border-indigo-600 text-indigo-600"
              : "border-transparent text-slate-500 hover:text-slate-800"
          }`}
        >
          <BookOpen className="h-4 w-4" />
          <span>LLM Wiki 知识库 ({wikiDocs.length})</span>
        </button>
        <button
          onClick={() => setActiveTab("memory")}
          className={`flex items-center space-x-2 border-b-2 px-4 py-3 text-sm font-semibold transition-colors ${
            activeTab === "memory"
              ? "border-indigo-600 text-indigo-600"
              : "border-transparent text-slate-500 hover:text-slate-800"
          }`}
        >
          <BrainCircuit className="h-4 w-4" />
          <span>Mem0 记忆中枢 ({memories.length})</span>
        </button>
        <button
          onClick={() => setActiveTab("review")}
          className={`flex items-center space-x-2 border-b-2 px-4 py-3 text-sm font-semibold transition-colors ${
            activeTab === "review"
              ? "border-indigo-600 text-indigo-600"
              : "border-transparent text-slate-500 hover:text-slate-800"
          }`}
        >
          <TrendingUp className="h-4 w-4" />
          <span>周度复盘进化飞轮</span>
        </button>
      </div>

      {/* Main Content Area */}
      <div className="flex-1 overflow-y-auto p-6">
        {/* Tab 1: Drafts & QA */}
        {activeTab === "drafts" && (
          <div className="space-y-6">
            {/* Quick Generator Box */}
            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <h2 className="text-sm font-bold text-slate-800 mb-3 flex items-center space-x-2">
                <Sparkles className="h-4 w-4 text-indigo-600" />
                <span>一键多切入角起草（强结合知识库事实清单 + 3:4 卡片）</span>
              </h2>
              <div className="flex flex-col md:flex-row gap-4">
                <input
                  type="text"
                  placeholder="输入今日选题或核心词（如：高性价比无线投屏避坑指南）"
                  value={topicTitle}
                  onChange={(e) => setTopicTitle(e.target.value)}
                  className="flex-1 rounded-lg border border-slate-300 px-3.5 py-2 text-sm focus:border-indigo-500 focus:outline-none"
                />
                <div className="flex items-center space-x-3">
                  <label className="text-xs text-slate-600 flex items-center space-x-1.5">
                    <input
                      type="checkbox"
                      checked={generateCards}
                      onChange={(e) => setGenerateCards(e.target.checked)}
                      className="rounded text-indigo-600"
                    />
                    <span>生成 3:4 卡片</span>
                  </label>
                  <button
                    onClick={handleCreateDrafts}
                    disabled={loading || !topicTitle.trim()}
                    className="flex items-center space-x-2 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white shadow-sm hover:bg-indigo-700 disabled:opacity-50"
                  >
                    <Plus className="h-4 w-4" />
                    <span>起草 3 个版本</span>
                  </button>
                </div>
              </div>
            </div>

            {/* Drafts List */}
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
              {drafts.map((d) => (
                <div
                  key={d.variant_id}
                  className="flex flex-col rounded-xl border border-slate-200 bg-white p-5 shadow-sm hover:border-indigo-300 transition-all"
                >
                  <div className="flex items-center justify-between mb-2">
                    <span className="rounded bg-indigo-50 px-2 py-0.5 text-xs font-bold text-indigo-600">
                      {d.angle_title}
                    </span>
                    <span
                      className={`flex items-center space-x-1 text-xs font-semibold px-2 py-0.5 rounded ${
                        d.status === "qa_passed"
                          ? "bg-emerald-50 text-emerald-700"
                          : d.status === "qa_rejected"
                          ? "bg-rose-50 text-rose-700"
                          : "bg-amber-50 text-amber-700"
                      }`}
                    >
                      {d.status === "qa_passed" && <CheckCircle2 className="h-3 w-3" />}
                      {d.status === "qa_rejected" && <AlertTriangle className="h-3 w-3" />}
                      <span>质检分: {d.qa_score}</span>
                    </span>
                  </div>

                  <h3 className="font-bold text-sm text-slate-900 mb-2 line-clamp-2">
                    {d.cover_title}
                  </h3>

                  <p className="text-xs text-slate-600 flex-1 whitespace-pre-wrap line-clamp-6 mb-4">
                    {d.body_text}
                  </p>

                  {d.rendered_cards && d.rendered_cards.length > 0 && (
                    <div className="mb-4 rounded bg-slate-50 border p-2 text-xs text-slate-500">
                      <span className="font-semibold text-indigo-600">🖼️ 3:4 排版卡片已生成</span> ({d.rendered_cards[0].theme})
                    </div>
                  )}

                  {d.qa_feedback && (
                    <div className="mb-4 rounded bg-slate-50 p-2 text-xs text-slate-500 border-l-2 border-indigo-400">
                      <span className="font-semibold">质检反馈:</span> {d.qa_feedback}
                    </div>
                  )}

                  <div className="flex items-center justify-between pt-3 border-t">
                    <span className="text-[10px] text-slate-400">
                      {new Date(d.created_at).toLocaleTimeString()}
                    </span>
                    <button
                      onClick={() => handlePublishDraft(d)}
                      disabled={loading || d.status === "qa_rejected"}
                      className="flex items-center space-x-1 rounded bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-40"
                    >
                      <Send className="h-3 w-3" />
                      <span>端侧草稿预填</span>
                    </button>
                  </div>
                </div>
              ))}
              {drafts.length === 0 && (
                <div className="col-span-full py-12 text-center text-slate-400">
                  暂无草稿内容，请在上方输入选题起草。
                </div>
              )}
            </div>
          </div>
        )}

        {/* Tab 2: LLM Wiki */}
        {activeTab === "wiki" && (
          <div className="space-y-4">
            {/* External Wiki Bridge Card */}
            <div className="rounded-xl border border-indigo-100 bg-indigo-50/40 p-4 shadow-sm flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <div className="flex items-center space-x-3">
                <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-indigo-600 text-white shadow-sm">
                  <Link2 className="h-5 w-5" />
                </div>
                <div>
                  <div className="flex items-center space-x-2">
                    <span className="text-sm font-bold text-slate-800">
                      本地 nashsu/llm_wiki 知识中枢桥接
                    </span>
                    {extWikiStatus?.health?.reachable ? (
                      <span className="inline-flex items-center rounded-full bg-emerald-100 px-2 py-0.5 text-[11px] font-semibold text-emerald-800">
                        ● 已连接 v{extWikiStatus.health.version}
                      </span>
                    ) : (
                      <span className="inline-flex items-center rounded-full bg-slate-200 px-2 py-0.5 text-[11px] font-medium text-slate-700">
                        ○ 未连接 / 离线
                      </span>
                    )}
                  </div>
                  <p className="text-xs text-slate-500 mt-0.5">
                    {extWikiStatus?.health?.reachable ? (
                      <>
                        当前项目: <span className="font-semibold text-slate-700">{extWikiStatus.health.current_project_name}</span>{" "}
                        ({extWikiStatus.health.current_project_id.slice(0, 8)}...) · 混合检索与只读事实自动注入
                      </>
                    ) : (
                      <>端点: {extWikiStatus?.config.base_url || "http://127.0.0.1:19828"} (支持通过 Token 自动发现项目与文档)</>
                    )}
                  </p>
                </div>
              </div>

              <div className="flex items-center space-x-2">
                <button
                  onClick={async () => {
                    setExtWikiConnecting(true);
                    try {
                      const res = await testExternalWikiConnection(baseUrl);
                      if (res.reachable) {
                        const status = await fetchExternalWikiStatus(baseUrl);
                        setExtWikiStatus(status);
                        setMessage(`已成功连接 nashsu/llm_wiki: 项目「${res.current_project_name}」`);
                        if (selectedAccountId) {
                          const wList = await fetchWikiDocs(baseUrl, selectedAccountId);
                          setWikiDocs(wList);
                        }
                      } else {
                        setMessage(`连接失败: ${res.error || "未知原因"}`);
                      }
                    } catch (e) {
                      setMessage(`测试连接出错: ${(e as Error).message}`);
                    } finally {
                      setExtWikiConnecting(false);
                    }
                  }}
                  disabled={extWikiConnecting}
                  className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 shadow-sm hover:bg-slate-50 disabled:opacity-50"
                >
                  {extWikiConnecting ? "检测中..." : "测试连接 / 刷新"}
                </button>
                <button
                  onClick={async () => {
                    if (!extWikiStatus) return;
                    const nextEnabled = !extWikiStatus.config.enabled;
                    try {
                      const updated = await updateExternalWikiConfig(baseUrl, { enabled: nextEnabled });
                      setExtWikiStatus(updated);
                      setMessage(nextEnabled ? "已启用外部 LLM Wiki 桥接" : "已停用外部 LLM Wiki 桥接");
                      if (selectedAccountId) {
                        const wList = await fetchWikiDocs(baseUrl, selectedAccountId);
                        setWikiDocs(wList);
                      }
                    } catch (e) {
                      setMessage(`切换状态失败: ${(e as Error).message}`);
                    }
                  }}
                  className={`rounded-lg px-3 py-1.5 text-xs font-semibold text-white shadow-sm ${
                    extWikiStatus?.config.enabled
                      ? "bg-amber-600 hover:bg-amber-700"
                      : "bg-indigo-600 hover:bg-indigo-700"
                  }`}
                >
                  {extWikiStatus?.config.enabled ? "停用外部桥接" : "启用外部桥接"}
                </button>
              </div>
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            {/* Left Doc List */}
            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <h2 className="text-sm font-bold text-slate-800 mb-4 flex items-center justify-between">
                <span>知识库文档清单</span>
                <span className="text-xs text-slate-400">FTS5 全文索引已激活</span>
              </h2>
              <div className="space-y-2 max-h-[600px] overflow-y-auto">
                {wikiDocs.map((doc) => (
                  <div
                    key={doc.doc_id}
                    onClick={async () => {
                      if (!selectedAccountId) return;
                      const detail = await fetchWikiDocDetail(baseUrl, selectedAccountId, doc.relative_path);
                      setSelectedDoc(detail);
                      setWikiTitle(detail.title);
                      setWikiFilename(detail.relative_path.split("/").pop() || "");
                      setWikiType(detail.doc_type);
                      setWikiContent(detail.content);
                    }}
                    className={`cursor-pointer rounded-lg border p-3 transition-colors ${
                      selectedDoc?.doc_id === doc.doc_id
                        ? "border-indigo-600 bg-indigo-50/50"
                        : "border-slate-100 bg-slate-50/50 hover:bg-slate-100"
                    }`}
                  >
                    <div className="flex items-center justify-between mb-1">
                      <span className="text-xs font-bold text-slate-900">{doc.title}</span>
                      <span
                        className={`text-[10px] font-semibold px-1.5 py-0.5 rounded ${
                          doc.read_only
                            ? "bg-amber-100 text-amber-800"
                            : "bg-blue-100 text-blue-800"
                        }`}
                      >
                        {doc.read_only ? "事实清单(只读)" : "赛道洞察(演进)"}
                      </span>
                    </div>
                    <div className="text-[11px] text-slate-500 font-mono">{doc.relative_path}</div>
                  </div>
                ))}
              </div>
            </div>

            {/* Right Editor */}
            <div className="col-span-2 rounded-xl border border-slate-200 bg-white p-5 shadow-sm flex flex-col">
              <h2 className="text-sm font-bold text-slate-800 mb-4 flex items-center justify-between">
                <span>文档编辑与事实核验</span>
                <button
                  onClick={() => {
                    setSelectedDoc(null);
                    setWikiTitle("");
                    setWikiFilename("");
                    setWikiType("fact");
                    setWikiContent("");
                  }}
                  className="text-xs text-indigo-600 font-semibold"
                >
                  + 新建空白文档
                </button>
              </h2>

              <div className="grid grid-cols-3 gap-4 mb-4">
                <div>
                  <label className="text-xs text-slate-600 font-medium">文档分类</label>
                  <select
                    value={wikiType}
                    onChange={(e) => setWikiType(e.target.value as "fact" | "insight")}
                    className="mt-1 w-full rounded border border-slate-300 p-2 text-sm"
                  >
                    <option value="fact">facts/ 真实商品事实清单 (Agent只读)</option>
                    <option value="insight">insights/ 爆款结构与FAQ洞察</option>
                  </select>
                </div>
                <div>
                  <label className="text-xs text-slate-600 font-medium">标题</label>
                  <input
                    type="text"
                    value={wikiTitle}
                    onChange={(e) => setWikiTitle(e.target.value)}
                    placeholder="如：旗舰版投屏器参数规格"
                    className="mt-1 w-full rounded border border-slate-300 p-2 text-sm"
                  />
                </div>
                <div>
                  <label className="text-xs text-slate-600 font-medium">文件名 (.md)</label>
                  <input
                    type="text"
                    value={wikiFilename}
                    onChange={(e) => setWikiFilename(e.target.value)}
                    placeholder="如：product_specs.md"
                    className="mt-1 w-full rounded border border-slate-300 p-2 text-sm font-mono"
                  />
                </div>
              </div>

              <div className="flex-1 flex flex-col mb-4">
                <label className="text-xs text-slate-600 font-medium mb-1">
                  Markdown 正文（支持 YAML Frontmatter 与 [[双链链接]]）
                </label>
                <textarea
                  value={wikiContent}
                  onChange={(e) => setWikiContent(e.target.value)}
                  placeholder="在此输入事实规格参数、保修条款或高赞结构拆解..."
                  className="flex-1 min-h-[300px] w-full rounded-lg border border-slate-300 p-3 font-mono text-xs leading-relaxed focus:border-indigo-500 focus:outline-none"
                />
              </div>

              <div className="flex justify-end">
                <button
                  onClick={handleSaveWiki}
                  disabled={loading}
                  className="rounded-lg bg-indigo-600 px-5 py-2 text-sm font-semibold text-white shadow-sm hover:bg-indigo-700"
                >
                  保存并同步 FTS5 索引
                </button>
              </div>
            </div>
          </div>
        </div>
        )}

        {/* Tab 3: Mem0 Memory Hub */}
        {activeTab === "memory" && (
          <div className="space-y-6">
            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <h2 className="text-sm font-bold text-slate-800 mb-3 flex items-center space-x-2">
                <BrainCircuit className="h-4 w-4 text-indigo-600" />
                <span>写入运营偏好或买家交互上下文 (Mem0 嵌入式记忆)</span>
              </h2>
              <div className="grid grid-cols-1 md:grid-cols-3 gap-4 mb-3">
                <input
                  type="text"
                  placeholder="关联对象 (如: operator_pref 或 buyer_888)"
                  value={memSubject}
                  onChange={(e) => setMemSubject(e.target.value)}
                  className="rounded border border-slate-300 px-3 py-2 text-sm font-mono"
                />
                <input
                  type="text"
                  placeholder="记忆内容 (如: 运营者厌恶多重感叹号，文案严格短句)"
                  value={memContent}
                  onChange={(e) => setMemContent(e.target.value)}
                  className="col-span-2 rounded border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <div className="flex justify-end">
                <button
                  onClick={handleAddMemory}
                  disabled={loading || !memContent.trim()}
                  className="rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700"
                >
                  记录至记忆中枢
                </button>
              </div>
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <h3 className="text-sm font-bold text-slate-800 mb-4">当前沉淀记忆清单</h3>
              <div className="space-y-3">
                {memories.map((m) => (
                  <div key={m.memory_id} className="rounded-lg border border-slate-100 bg-slate-50/70 p-3 text-xs">
                    <div className="flex items-center justify-between text-slate-500 mb-1">
                      <span className="font-mono font-bold text-indigo-600">[{m.subject_id}]</span>
                      <span>{new Date(m.created_at).toLocaleString()}</span>
                    </div>
                    <div className="text-slate-800 font-medium">{m.content}</div>
                  </div>
                ))}
              </div>
            </div>
          </div>
        )}

        {/* Tab 4: Weekly Review */}
        {activeTab === "review" && (
          <div className="space-y-6">
            <div className="flex items-center justify-between rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <div>
                <h2 className="text-sm font-bold text-slate-800">周度人工复盘与策略反写</h2>
                <p className="text-xs text-slate-500">
                  一键综合 7 日生产量、质检通过率、线索产出与争议拦截，反写更新第一层宪法与第二层评分权重。
                </p>
              </div>
              <button
                onClick={handleGenerateReview}
                disabled={loading}
                className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-700"
              >
                生成本周复盘报告
              </button>
            </div>

            {weeklyReport && (
              <div className="rounded-xl border border-indigo-200 bg-white p-6 shadow-sm space-y-6">
                <div className="flex items-center justify-between border-b pb-4">
                  <div>
                    <h3 className="text-base font-bold text-slate-900">
                      周度复盘报告 ({weeklyReport.period_start} ~ {weeklyReport.period_end})
                    </h3>
                    <span className="text-xs text-slate-400">报告 ID: {weeklyReport.report_id}</span>
                  </div>
                  <span
                    className={`text-xs px-2.5 py-1 rounded-full font-bold ${
                      weeklyReport.applied_to_constitution
                        ? "bg-emerald-100 text-emerald-800"
                        : "bg-amber-100 text-amber-800"
                    }`}
                  >
                    {weeklyReport.applied_to_constitution ? "已反写生效" : "待人工确认反写"}
                  </span>
                </div>

                {/* Metrics Grid */}
                <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                  <div className="rounded-lg bg-slate-50 p-3 border">
                    <span className="text-xs text-slate-500">发布作品数</span>
                    <div className="text-xl font-extrabold text-slate-900 mt-1">
                      {weeklyReport.metrics.posts_published_count}
                    </div>
                  </div>
                  <div className="rounded-lg bg-slate-50 p-3 border">
                    <span className="text-xs text-slate-500">质检通过率</span>
                    <div className="text-xl font-extrabold text-emerald-600 mt-1">
                      {(
                        (weeklyReport.metrics.qa_passed_count /
                          Math.max(1, weeklyReport.metrics.drafts_created_count)) *
                        100
                      ).toFixed(0)}
                      %
                    </div>
                  </div>
                  <div className="rounded-lg bg-slate-50 p-3 border">
                    <span className="text-xs text-slate-500">收集潜客线索</span>
                    <div className="text-xl font-extrabold text-indigo-600 mt-1">
                      {weeklyReport.metrics.leads_collected_count}
                    </div>
                  </div>
                  <div className="rounded-lg bg-slate-50 p-3 border">
                    <span className="text-xs text-slate-500">熔断次数</span>
                    <div className="text-xl font-extrabold text-slate-900 mt-1">
                      {weeklyReport.metrics.circuit_breaker_trips_count}
                    </div>
                  </div>
                </div>

                {/* Insights and edits */}
                <div>
                  <h4 className="text-xs font-bold text-slate-700 uppercase tracking-wider mb-2">
                    💡 策略洞察总结
                  </h4>
                  <ul className="list-disc pl-5 space-y-1 text-xs text-slate-600">
                    {weeklyReport.insights_summary.map((i, idx) => (
                      <li key={idx}>{i}</li>
                    ))}
                  </ul>
                </div>

                <div>
                  <h4 className="text-xs font-bold text-slate-700 uppercase tracking-wider mb-2">
                    🛡️ 建议反写更新的违规/AI腔词库
                  </h4>
                  <div className="flex flex-wrap gap-2">
                    {weeklyReport.suggested_constitution_edits.map((w, idx) => (
                      <span key={idx} className="rounded bg-rose-50 border border-rose-200 px-2.5 py-1 text-xs font-semibold text-rose-700">
                        + {w}
                      </span>
                    ))}
                  </div>
                </div>

                {!weeklyReport.applied_to_constitution && (
                  <div className="flex justify-end pt-4 border-t">
                    <button
                      onClick={handleApplyReview}
                      disabled={loading}
                      className="rounded-lg bg-slate-900 px-5 py-2 text-sm font-semibold text-white shadow-sm hover:bg-slate-800 flex items-center space-x-2"
                    >
                      <RotateCcw className="h-4 w-4" />
                      <span>一键确认反写至账号宪法与知识库</span>
                    </button>
                  </div>
                )}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
};
