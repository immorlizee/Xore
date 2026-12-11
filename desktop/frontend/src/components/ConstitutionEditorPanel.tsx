import { useCallback, useEffect, useState } from "react";
import {
  BookOpenCheck,
  CheckCircle2,
  FileJson,
  Lock,
  Puzzle,
  Save,
  Shield,
} from "lucide-react";
import type {
  AccountConstitution,
  ComplianceValidateResponse,
  ExtensionsStatusResponse,
  SocialAccount,
  TrayDaemonState,
} from "../types/api";
import {
  fetchAccountConstitution,
  fetchSocialAccounts,
  fetchSocialExtensionsStatus,
  importCharacterCardV2,
  updateAccountConstitution,
  validateConstitutionText,
} from "../lib/api";

interface ConstitutionEditorPanelProps {
  backendUrl: string;
}

const linesToArray = (val: string): string[] =>
  val
    .split(/\r?\n/)
    .map((s) => s.trim())
    .filter(Boolean);

export function ConstitutionEditorPanel({ backendUrl }: ConstitutionEditorPanelProps) {
  const [accounts, setAccounts] = useState<SocialAccount[]>([]);
  const [selectedAccountId, setSelectedAccountId] = useState<string>("");
  const [constitution, setConstitution] = useState<AccountConstitution | null>(null);
  const [extensions, setExtensions] = useState<ExtensionsStatusResponse | null>(null);
  const [trayState, setTrayState] = useState<TrayDaemonState | null>(null);
  const [notice, setNotice] = useState<{ ok: boolean; text: string } | null>(null);

  // Editable text areas synced with constitution
  const [charName, setCharName] = useState<string>("");
  const [charBio, setCharBio] = useState<string>("");
  const [styleAll, setStyleAll] = useState<string>("");
  const [taboos, setTaboos] = useState<string>("");
  const [competitors, setCompetitors] = useState<string>("");
  const [forbiddenPromises, setForbiddenPromises] = useState<string>("");
  const [quietStart, setQuietStart] = useState<string>("23:30");
  const [quietEnd, setQuietEnd] = useState<string>("07:30");
  const [maxPostsDay, setMaxPostsDay] = useState<number>(3);
  const [maxRepliesHour, setMaxRepliesHour] = useState<number>(10);

  // Character Card V2 JSON import & Compliance live tester
  const [cardJsonInput, setCardJsonInput] = useState<string>("");
  const [showImportBox, setShowImportBox] = useState<boolean>(false);
  const [sampleText, setSampleText] = useState<string>(
    "实测这台 Redmi K30 Pro 两周，续航和屏幕表现很稳，优缺点我都整理在图2清单里了。",
  );
  const [validationResult, setValidationResult] = useState<ComplianceValidateResponse | null>(
    null,
  );

  const hydrateEditor = (c: AccountConstitution) => {
    setConstitution(c);
    setCharName(c.character.name);
    setCharBio(c.character.bio.join("\n"));
    setStyleAll(c.character.style.all.join("\n"));
    setTaboos(c.absolute_taboos.join("\n"));
    setCompetitors(c.competitor_blacklist.join("\n"));
    setForbiddenPromises(c.forbidden_promises.join("\n"));
    setQuietStart(c.rate_limit.quiet_hours_start);
    setQuietEnd(c.rate_limit.quiet_hours_end);
    setMaxPostsDay(c.rate_limit.max_posts_per_day);
    setMaxRepliesHour(c.rate_limit.max_replies_per_hour);
  };

  const loadInitial = useCallback(async () => {
    try {
      const [accList, ext] = await Promise.all([
        fetchSocialAccounts(backendUrl),
        fetchSocialExtensionsStatus(backendUrl),
      ]);
      setAccounts(accList);
      setExtensions(ext);
      if (accList.length > 0) {
        setSelectedAccountId((prev) => prev || accList[0].account_id);
      }
      if (window.xore?.getTrayState) {
        setTrayState(await window.xore.getTrayState());
      }
    } catch {
      // Ignore initial load error when backend is starting
    }
  }, [backendUrl]);

  useEffect(() => {
    void loadInitial();
  }, [loadInitial]);

  useEffect(() => {
    if (!selectedAccountId) {
      setConstitution(null);
      return;
    }
    void fetchAccountConstitution(backendUrl, selectedAccountId)
      .then(hydrateEditor)
      .catch((err) =>
        setNotice({
          ok: false,
          text: err instanceof Error ? err.message : "读取账号宪法失败",
        }),
      );
  }, [backendUrl, selectedAccountId]);

  const handleSaveConstitution = async () => {
    if (!constitution || !selectedAccountId) return;
    setNotice(null);
    const payload: AccountConstitution = {
      ...constitution,
      character: {
        ...constitution.character,
        name: charName.trim() || constitution.character.name,
        bio: linesToArray(charBio),
        style: {
          ...constitution.character.style,
          all: linesToArray(styleAll),
        },
      },
      absolute_taboos: linesToArray(taboos),
      competitor_blacklist: linesToArray(competitors),
      forbidden_promises: linesToArray(forbiddenPromises),
      rate_limit: {
        ...constitution.rate_limit,
        quiet_hours_start: quietStart,
        quiet_hours_end: quietEnd,
        max_posts_per_day: maxPostsDay,
        max_replies_per_hour: maxRepliesHour,
      },
    };
    try {
      const saved = await updateAccountConstitution(backendUrl, selectedAccountId, payload);
      hydrateEditor(saved);
      setNotice({
        ok: true,
        text: `已保存账号宪法并升级至 v${saved.version}（对所有下游 Agent 严格只读）`,
      });
    } catch (err) {
      setNotice({
        ok: false,
        text: err instanceof Error ? err.message : "保存宪法失败",
      });
    }
  };

  const handleImportV2 = async () => {
    if (!selectedAccountId || !cardJsonInput.trim()) return;
    setNotice(null);
    try {
      const parsed = JSON.parse(cardJsonInput) as Record<string, unknown>;
      const saved = await importCharacterCardV2(backendUrl, selectedAccountId, parsed);
      hydrateEditor(saved);
      setShowImportBox(false);
      setCardJsonInput("");
      setNotice({
        ok: true,
        text: `成功导入 Character Card V2 / ElizaOS 人设「${saved.character.name}」(宪法 v${saved.version})`,
      });
    } catch (err) {
      setNotice({
        ok: false,
        text: err instanceof Error ? err.message : "JSON 解析或导入失败",
      });
    }
  };

  const handleValidateSample = async () => {
    if (!selectedAccountId) return;
    try {
      const res = await validateConstitutionText(
        backendUrl,
        selectedAccountId,
        sampleText,
        "post",
      );
      setValidationResult(res);
    } catch (err) {
      setNotice({
        ok: false,
        text: err instanceof Error ? err.message : "校验失败",
      });
    }
  };

  const handleToggleCloseToTray = async (checked: boolean) => {
    if (window.xore?.setCloseToTray) {
      setTrayState(await window.xore.setCloseToTray(checked));
    }
  };

  const handleToggleOpenAtLogin = async (checked: boolean) => {
    if (window.xore?.setOpenAtLogin) {
      setTrayState(await window.xore.setOpenAtLogin(checked));
    }
  };

  return (
    <div className="space-y-3">
      {/* Tray Daemon & Security Sandbox / Extension Slots Status */}
      <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="flex items-center gap-1.5 text-sm font-semibold text-slate-800">
              <Puzzle className="h-4 w-4 text-blue-600" />
              托盘常驻守护、安全沙箱防线与外部工具桥接扩展槽
            </h2>
            <p className="text-[11px] text-slate-500">
              无人值守后台默认硬锁禁止任意动态代码执行（防间接提示词注入）
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-3 text-xs">
            <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2.5 py-0.5 text-[11px] font-semibold text-emerald-700">
              <Lock className="h-3 w-3" />
              后台动态 exec:{" "}
              {extensions?.workspace_dynamic_exec_allowed ? "开启" : "已硬锁禁用"}
            </span>
            {trayState?.supported && (
              <>
                <label className="inline-flex cursor-pointer items-center gap-1.5 text-xs text-slate-700">
                  <input
                    type="checkbox"
                    checked={trayState.closeToTray}
                    onChange={(e) => void handleToggleCloseToTray(e.target.checked)}
                  />
                  关闭窗口最小化至系统托盘
                </label>
                <label className="inline-flex cursor-pointer items-center gap-1.5 text-xs text-slate-700">
                  <input
                    type="checkbox"
                    checked={trayState.openAtLogin}
                    onChange={(e) => void handleToggleOpenAtLogin(e.target.checked)}
                  />
                  开机自动后台守护
                </label>
              </>
            )}
          </div>
        </div>

        {extensions && (
          <div className="grid grid-cols-1 gap-2 md:grid-cols-2">
            {extensions.slots.map((slot) => (
              <div
                key={slot.slot_key}
                className="rounded-lg border border-slate-100 bg-slate-50/80 px-3 py-2 text-xs"
              >
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-slate-800">{slot.name}</span>
                  <span className="inline-flex items-center gap-1 rounded bg-blue-50 px-1.5 py-0.5 text-[10px] font-medium text-blue-700">
                    <CheckCircle2 className="h-3 w-3" />
                    {slot.provider}
                  </span>
                </div>
                <p className="mt-1 text-[11px] text-slate-500">{slot.detail}</p>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Layer 1 Account Constitution & ElizaOS Characterfile Editor */}
      <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="flex items-center gap-1.5 text-sm font-semibold text-slate-800">
              <Shield className="h-4 w-4 text-blue-600" />
              第一层账号宪法与 ElizaOS Characterfile 编辑器（Agent 只读）
            </h2>
            <p className="text-[11px] text-slate-500">
              兼容导入 SillyTavern Character Card V2，作为强制 System Prompt 与输出硬校验器注入全链路
            </p>
          </div>
          <div className="flex items-center gap-2">
            <select
              value={selectedAccountId}
              onChange={(e) => setSelectedAccountId(e.target.value)}
              className="rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs"
            >
              {accounts.length === 0 && <option value="">请先在工作台创建账号</option>}
              {accounts.map((a) => (
                <option key={a.account_id} value={a.account_id}>
                  {a.display_name} ({a.platform})
                </option>
              ))}
            </select>
            {constitution && (
              <>
                <button
                  type="button"
                  onClick={() => setShowImportBox((v) => !v)}
                  className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs text-slate-700 hover:bg-slate-50"
                >
                  <FileJson className="h-3.5 w-3.5" />
                  导入 Character Card V2
                </button>
                <button
                  type="button"
                  onClick={() => void handleSaveConstitution()}
                  className="inline-flex items-center gap-1 rounded-lg bg-blue-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-blue-700"
                >
                  <Save className="h-3.5 w-3.5" />
                  保存宪法 (当前 v{constitution.version})
                </button>
              </>
            )}
          </div>
        </div>

        {notice && (
          <div
            className={`mb-3 rounded-lg border px-3 py-2 text-xs ${
              notice.ok
                ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                : "border-rose-200 bg-rose-50 text-rose-800"
            }`}
          >
            {notice.text}
          </div>
        )}

        {showImportBox && (
          <div className="mb-3 space-y-2 rounded-lg border border-blue-200 bg-blue-50/40 p-3">
            <div className="text-xs font-medium text-slate-700">
              粘贴 SillyTavern Character Card V2 或 ElizaOS Characterfile JSON：
            </div>
            <textarea
              rows={4}
              value={cardJsonInput}
              onChange={(e) => setCardJsonInput(e.target.value)}
              placeholder='{"spec":"chara_card_v2","data":{"name":"数码老张","description":"实测博主","personality":"真诚克制"}}'
              className="w-full rounded-lg border border-slate-200 bg-white p-2 font-mono text-xs"
            />
            <button
              type="button"
              onClick={() => void handleImportV2()}
              className="rounded-lg bg-blue-600 px-3 py-1 text-xs font-medium text-white hover:bg-blue-700"
            >
              确认解析并合入宪法
            </button>
          </div>
        )}

        {constitution ? (
          <div className="space-y-3">
            <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
              <div>
                <label className="mb-1 block text-[11px] font-medium text-slate-600">
                  人设角色名 (character.name)
                </label>
                <input
                  type="text"
                  value={charName}
                  onChange={(e) => setCharName(e.target.value)}
                  className="w-full rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs"
                />
                <label className="mt-2 mb-1 block text-[11px] font-medium text-slate-600">
                  人设简介 (bio，每行一条)
                </label>
                <textarea
                  rows={3}
                  value={charBio}
                  onChange={(e) => setCharBio(e.target.value)}
                  className="w-full rounded-lg border border-slate-200 p-2 text-xs"
                />
              </div>

              <div>
                <label className="mb-1 block text-[11px] font-medium text-slate-600">
                  全局文风硬约束 (style.all，每行一条)
                </label>
                <textarea
                  rows={3}
                  value={styleAll}
                  onChange={(e) => setStyleAll(e.target.value)}
                  className="w-full rounded-lg border border-slate-200 p-2 text-xs"
                />
                <label className="mt-2 mb-1 block text-[11px] font-medium text-slate-600">
                  绝对禁忌红线 (absolute_taboos)
                </label>
                <textarea
                  rows={3}
                  value={taboos}
                  onChange={(e) => setTaboos(e.target.value)}
                  className="w-full rounded-lg border border-slate-200 p-2 text-xs"
                />
              </div>

              <div>
                <label className="mb-1 block text-[11px] font-medium text-slate-600">
                  禁提竞品黑名单 (每行一个)
                </label>
                <textarea
                  rows={2}
                  value={competitors}
                  onChange={(e) => setCompetitors(e.target.value)}
                  className="w-full rounded-lg border border-slate-200 p-2 text-xs"
                />
                <label className="mt-2 mb-1 block text-[11px] font-medium text-slate-600">
                  商业禁止承诺词 (防闲鱼/带货虚假承诺)
                </label>
                <textarea
                  rows={2}
                  value={forbiddenPromises}
                  onChange={(e) => setForbiddenPromises(e.target.value)}
                  className="w-full rounded-lg border border-slate-200 p-2 text-xs"
                />
                <div className="mt-2 grid grid-cols-4 gap-1.5">
                  <div>
                    <span className="block text-[10px] text-slate-500">静默开始</span>
                    <input
                      type="time"
                      value={quietStart}
                      onChange={(e) => setQuietStart(e.target.value)}
                      className="w-full rounded border border-slate-200 px-1.5 py-1 text-[11px]"
                    />
                  </div>
                  <div>
                    <span className="block text-[10px] text-slate-500">静默结束</span>
                    <input
                      type="time"
                      value={quietEnd}
                      onChange={(e) => setQuietEnd(e.target.value)}
                      className="w-full rounded border border-slate-200 px-1.5 py-1 text-[11px]"
                    />
                  </div>
                  <div>
                    <span className="block text-[10px] text-slate-500">日发文上限</span>
                    <input
                      type="number"
                      min={0}
                      value={maxPostsDay}
                      onChange={(e) => setMaxPostsDay(Number(e.target.value))}
                      className="w-full rounded border border-slate-200 px-1.5 py-1 text-[11px]"
                    />
                  </div>
                  <div>
                    <span className="block text-[10px] text-slate-500">时回评上限</span>
                    <input
                      type="number"
                      min={0}
                      value={maxRepliesHour}
                      onChange={(e) => setMaxRepliesHour(Number(e.target.value))}
                      className="w-full rounded border border-slate-200 px-1.5 py-1 text-[11px]"
                    />
                  </div>
                </div>
              </div>
            </div>

            {/* Online Compliance Validator */}
            <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
              <div className="mb-1.5 flex items-center justify-between">
                <span className="inline-flex items-center gap-1 text-xs font-semibold text-slate-700">
                  <BookOpenCheck className="h-3.5 w-3.5 text-blue-600" />
                  宪法合规与平台极限词在线试测
                </span>
                <button
                  type="button"
                  onClick={() => void handleValidateSample()}
                  className="rounded-lg bg-slate-800 px-3 py-1 text-xs font-medium text-white hover:bg-slate-900"
                >
                  测试文案合规性
                </button>
              </div>
              <input
                type="text"
                value={sampleText}
                onChange={(e) => setSampleText(e.target.value)}
                className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs"
              />
              {validationResult && (
                <div className="mt-2 space-y-1.5 text-xs">
                  <div
                    className={
                      validationResult.passed
                        ? "font-semibold text-emerald-700"
                        : "font-semibold text-rose-700"
                    }
                  >
                    {validationResult.passed
                      ? "✅ 合规校验通过（无 AI 腔残留与违禁极限词）"
                      : `⛔ 拦截到 ${validationResult.violations.length} 项违规：${validationResult.violations.join(" | ")}`}
                  </div>
                  <pre className="max-h-28 overflow-auto rounded bg-slate-900 p-2 font-mono text-[11px] text-slate-200">
                    {validationResult.system_prompt_preview}
                  </pre>
                </div>
              )}
            </div>
          </div>
        ) : (
          <div className="text-xs text-slate-400">
            请先在「AI 自主工作台」创建至少一个社媒账号以编辑对应宪法。
          </div>
        )}
      </div>
    </div>
  );
}
