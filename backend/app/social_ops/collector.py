"""Multi-source Read-Only Perception Collector (Phase D / D3).

Coordinates:
1. Pre-flight governance checks (Circuit Breaker state, TimeSlotMutex slot, Quiet Hours);
2. Device screen read-only inspection (RapidOCR post digest, captcha check & scroll comments);
3. Safe external RSS feed harvesting (SSRF-protected, XML parse);
4. Built-in platform trending topic / hot rank generation;
5. Manual seed signal ingestion;
6. Automatic LeadClue (buyer inquiries & pain points) extraction into sandbox leads database;
7. Layer-5 AttributionAuditLedger immutable event recording.
"""

from __future__ import annotations

import ipaddress
import json
import logging
import time
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import httpx

from app.devices.adb import ADBManager
from app.devices.transport import TransportManager
from app.engines.ocr_accelerator import OCRAccelerator
from app.schemas.social_ops import (
    ApprovalMode,
    AuditLogCreateRequest,
    CandidateSignal,
    CircuitBreakerStateEnum,
    CircuitBreakerTripRequest,
    CircuitTripReason,
    LeadClue,
    LeadIntentType,
    PerceptionCollectRequest,
    PerceptionCollectResponse,
    RssSourceItem,
    ScreenPostDigest,
    SignalDecisionStatus,
    SignalSourceType,
    SocialPlatform,
    TaskCategory,
)
from app.social_ops.audit_breaker import AccountCircuitBreaker, AttributionAuditLedger
from app.social_ops.constitution import ConstitutionStore, is_within_quiet_hours
from app.social_ops.scheduler import SocialAccountRegistry, TimeSlotMutexScheduler
from app.social_ops.scorer import ScorerAgent
from app.social_ops.workspace_sandbox import AccountWorkspaceSandbox

logger = logging.getLogger(__name__)

_DEFAULT_DATA_DIR = Path(__file__).resolve().parents[2] / "data"
_DEFAULT_RSS_FILE = _DEFAULT_DATA_DIR / "rss_sources.json"

_BUILTIN_HOT_TOPICS: dict[SocialPlatform, list[tuple[str, str, list[str]]]] = {
    SocialPlatform.XIAOHONGSHU: [
        (
            "2026轻量数码桌面好物推荐：小屏手机与极简生产力实测",
            "分析真全面屏、高刷护眼与手感表现，拆解日常通勤与阅读痛点。",
            ["桌面搭配", "数码好物", "手机评测"],
        ),
        (
            "二手高性价比神机避坑指南：手把手教你看气密与电池健康",
            "成色辨析、常见暗病排查与正品渠道对比，评论区收集读者提问。",
            ["避坑指南", "二手手机", "数码干货"],
        ),
        (
            "学生党/预算党千元备用机选购：性能与续航如何不踩雷？",
            "对比多款经典神机，拆解游戏帧率、发热控制与长久使用的保值率。",
            ["千元神机", "学生党", "选购指南"],
        ),
    ],
    SocialPlatform.DOUYIN: [
        (
            "实测某经典旗舰机深度拆解：换屏换壳到底有哪些猫腻？",
            "原装屏与组装屏色彩对比实拍，展示真实成色检测步骤，解答购买困惑。",
            ["拆机实测", "手机维修", "数码真相"],
        ),
        (
            "别花冤枉钱！2026年这三款老神机依旧能再战三年",
            "流畅度对比与日常重度使用评测，引爆评论区情怀与求购讨论。",
            ["数码盘点", "数码极客", "好物测评"],
        ),
    ],
    SocialPlatform.XIANYU: [
        (
            "【自用闲置】经典全面屏高配成色95新，带原盒配件转让",
            "全功能正常无暗病，屏幕无划痕，真实自用非商家，可当面验机走平台。",
            ["闲置转让", "数码捡漏", "个人闲置"],
        ),
        (
            "【同城交流】闲置数码备用机成色极品，诚心爽快者小刀",
            "支持平台验货宝，验货包邮，私聊发详细细节图和电池截图。",
            ["诚心出", "数码转让", "走验货宝"],
        ),
    ],
}


def is_safe_rss_url(url: str) -> bool:
    """Validate external RSS/Atom URL against SSRF, private IPs, and local schemes."""
    try:
        parsed = urllib.parse.urlparse(url.strip())
        if parsed.scheme.lower() not in ("http", "https"):
            return False
        hostname = (parsed.hostname or "").strip().lower()
        if not hostname:
            return False
        if hostname in ("localhost", "127.0.0.1", "0.0.0.0", "::1"):
            return False
        if (
            hostname.endswith(".local")
            or hostname.endswith(".internal")
            or hostname.endswith(".lan")
        ):
            return False
        try:
            ip = ipaddress.ip_address(hostname)
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
                return False
        except ValueError:
            pass  # Standard domain name
        return True
    except Exception:
        return False


def parse_rss_or_atom_xml(xml_content: str, max_items: int = 5) -> list[dict[str, str]]:
    """Parse RSS 2.0 or Atom XML content into raw item dictionaries."""
    results: list[dict[str, str]] = []
    try:
        root = ET.fromstring(xml_content)
    except ET.ParseError:
        return []

    # RSS 2.0 channel -> item
    channel = root.find("channel")
    if channel is not None:
        for it in channel.findall("item")[:max_items]:
            title = (it.findtext("title") or "").strip()
            link = (it.findtext("link") or "").strip()
            desc = (it.findtext("description") or "").strip()
            if title:
                results.append({"title": title, "link": link, "summary": desc[:500]})
        return results

    # Atom feed -> entry
    for entry in root.findall("{http://www.w3.org/2005/Atom}entry")[:max_items]:
        title = (entry.findtext("{http://www.w3.org/2005/Atom}title") or "").strip()
        link_el = entry.find("{http://www.w3.org/2005/Atom}link")
        link = link_el.get("href", "") if link_el is not None else ""
        summary = (entry.findtext("{http://www.w3.org/2005/Atom}summary") or "").strip()
        if not summary:
            summary = (entry.findtext("{http://www.w3.org/2005/Atom}content") or "").strip()
        if title:
            results.append({"title": title, "link": link, "summary": summary[:500]})

    return results


class MultiSourceCollector:
    """Orchestrates device-side read-only inspection, RSS feeds, and hot rank signals."""

    def __init__(
        self,
        sandbox: AccountWorkspaceSandbox,
        ledger: AttributionAuditLedger,
        breaker: AccountCircuitBreaker,
        scheduler: TimeSlotMutexScheduler,
        constitutions: ConstitutionStore,
        registry: SocialAccountRegistry | None = None,
        ocr: OCRAccelerator | None = None,
        adb: ADBManager | None = None,
        transport: TransportManager | None = None,
        rss_storage_path: Path | None = None,
    ) -> None:
        self._sandbox = sandbox
        self._ledger = ledger
        self._breaker = breaker
        self._scheduler = scheduler
        self._constitutions = constitutions
        self._registry = registry
        self._adb = adb or ADBManager()
        self._transport = transport
        self._ocr = ocr or OCRAccelerator(adb=self._adb, transport=self._transport)
        self._rss_path = rss_storage_path or _DEFAULT_RSS_FILE
        self._rss_path.parent.mkdir(parents=True, exist_ok=True)

    def list_rss_sources(self) -> list[RssSourceItem]:
        if not self._rss_path.is_file():
            return [
                RssSourceItem(
                    source_id="rss_36kr_tech",
                    name="36氪数码科技",
                    url="https://36kr.com/feed",
                    niche_tags=["数码", "前沿硬件", "创作者"],
                    enabled=True,
                ),
                RssSourceItem(
                    source_id="rss_sspai",
                    name="少数派数字生活",
                    url="https://sspai.com/feed",
                    niche_tags=["效率工具", "二手", "生活方式"],
                    enabled=True,
                ),
            ]
        try:
            data = json.loads(self._rss_path.read_text(encoding="utf-8"))
            return [RssSourceItem.model_validate(item) for item in data]
        except (json.JSONDecodeError, ValueError):
            return []

    def update_rss_sources(self, sources: list[RssSourceItem]) -> list[RssSourceItem]:
        cleaned: list[RssSourceItem] = []
        for s in sources:
            if is_safe_rss_url(s.url):
                cleaned.append(s)
            else:
                logger.warning("SSRF 防护：跳过非法/内网 RSS 地址: %s", s.url)
        payload = [s.model_dump(mode="json") for s in cleaned]
        self._rss_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return cleaned

    def _load_persisted_leads(self, account_id: str) -> list[LeadClue]:
        try:
            content = self._sandbox.read_text(account_id, "sources/leads.json")
            data = json.loads(content)
            return [LeadClue.model_validate(item) for item in data]
        except (FileNotFoundError, json.JSONDecodeError, ValueError):
            return []

    def _save_persisted_leads(self, account_id: str, leads: list[LeadClue]) -> None:
        payload = [it.model_dump(mode="json") for it in leads]
        self._sandbox.write_text(
            account_id,
            "sources/leads.json",
            json.dumps(payload, ensure_ascii=False, indent=2),
            actor="agent",
        )

    def _load_persisted_signals(self, account_id: str) -> list[CandidateSignal]:
        try:
            content = self._sandbox.read_text(account_id, "sources/signals.json")
            data = json.loads(content)
            return [CandidateSignal.model_validate(item) for item in data]
        except (FileNotFoundError, json.JSONDecodeError, ValueError):
            return []

    def _save_persisted_signals(self, account_id: str, signals: list[CandidateSignal]) -> None:
        payload = [s.model_dump(mode="json") for s in signals]
        self._sandbox.write_text(
            account_id,
            "sources/signals.json",
            json.dumps(payload, ensure_ascii=False, indent=2),
            actor="agent",
        )

    def collect_and_score(
        self,
        account_id: str,
        platform: SocialPlatform,
        req: PerceptionCollectRequest,
        device_serial: str | None = None,
    ) -> PerceptionCollectResponse:
        """Run complete multi-source perception pipeline, 4D scoring & lead extraction."""
        # 1. Check Circuit Breaker health
        breaker_status = self._breaker.get_status(account_id)
        if breaker_status.state != CircuitBreakerStateEnum.HEALTHY:
            logger.info("账号 %s 熔断器未就绪 (%s)，跳过采集", account_id, breaker_status.state)
            return PerceptionCollectResponse(
                account_id=account_id,
                collected_count=0,
                passed_count=0,
                vetoed_count=0,
                new_leads_count=0,
                circuit_tripped=True,
            )

        # 2. Check Layer 1 Account Constitution & Quiet Hours
        constitution = self._constitutions.load_or_create(account_id)
        cur_hhmm = req.now_hhmm or datetime.now(UTC).strftime("%H:%M")
        if is_within_quiet_hours(constitution.rate_limit, cur_hhmm):
            logger.info("当前时间 %s 处于夜间静默期，跳过巡检采集", cur_hhmm)
            return PerceptionCollectResponse(
                account_id=account_id,
                collected_count=0,
                passed_count=0,
                vetoed_count=0,
                new_leads_count=0,
                circuit_tripped=False,
            )

        candidate_signals: list[CandidateSignal] = []
        new_leads: list[LeadClue] = []
        screen_digest: ScreenPostDigest | None = None

        # 3. Read-Only Device Screen Inspection
        effective_serial = device_serial or "offline"
        if req.include_device_screen and effective_serial != "offline":
            slot_check = self._scheduler.check_slot_availability(
                account_id, effective_serial, now_hhmm=cur_hhmm
            )
            if slot_check.allowed:
                try:
                    digest = self._ocr.summarize_post_screen(
                        effective_serial, platform=platform
                    )
                    screen_digest = digest

                    # Captcha / risk warning check -> triggers immediate Layer 5 Circuit Breaker
                    if digest.risk_warning_detected:
                        logger.warning(
                            "真机 %s 读屏检测到风控/验证码: %s，立即触发全流程熔断！",
                            effective_serial,
                            digest.risk_warning_detail,
                        )
                        self._breaker.trip(
                            account_id,
                            platform,
                            CircuitBreakerTripRequest(
                                reason=CircuitTripReason.CAPTCHA_OR_WARNING,
                                detail=digest.risk_warning_detail or "检测到人机验证/滑块弹窗",
                                device_serial=effective_serial,
                            ),
                        )
                        return PerceptionCollectResponse(
                            account_id=account_id,
                            collected_count=0,
                            passed_count=0,
                            vetoed_count=0,
                            new_leads_count=0,
                            circuit_tripped=True,
                            screen_digest=digest,
                        )

                    # Optional gentle read-only swipe up for comments
                    all_comments = list(digest.extracted_comments)
                    if req.scroll_comment_pages > 0:
                        for _ in range(min(3, req.scroll_comment_pages)):
                            self._adb.swipe(
                                effective_serial,
                                540,
                                1600,
                                540,
                                800,
                                duration_ms=400,
                            )
                            time.sleep(0.6)
                            next_digest = self._ocr.summarize_post_screen(
                                effective_serial, platform=platform
                            )
                            if next_digest.risk_warning_detected:
                                self._breaker.trip(
                                    account_id,
                                    platform,
                                    CircuitBreakerTripRequest(
                                        reason=CircuitTripReason.CAPTCHA_OR_WARNING,
                                        detail=next_digest.risk_warning_detail
                                        or "滑动后触发风控",
                                        device_serial=effective_serial,
                                    ),
                                )
                                break
                            all_comments.extend(next_digest.extracted_comments)

                    # Create CandidateSignal from device post digest
                    if digest.title or digest.body_summary:
                        device_sig_id = f"sig_dev_{uuid4().hex[:10]}"
                        candidate_signals.append(
                            CandidateSignal(
                                signal_id=device_sig_id,
                                account_id=account_id,
                                platform=platform,
                                source_type=SignalSourceType.DEVICE_SCREEN_READONLY,
                                source_name=f"{platform.value}真机端侧只读巡检",
                                source_url="",
                                title=digest.title or "端侧发现博文",
                                summary=digest.body_summary,
                                hashtags=digest.hashtags,
                                metrics_preview={
                                    "likes": digest.likes_count,
                                    "collects": digest.collects_count,
                                    "comments": max(digest.comments_count, len(all_comments)),
                                },
                                pain_points=[
                                    c.content
                                    for c in all_comments
                                    if c.intent == LeadIntentType.PAIN_POINT
                                ],
                            )
                        )

                        # Extract LeadClue items from comments
                        for c in all_comments:
                            if c.intent != LeadIntentType.OTHER:
                                new_leads.append(
                                    LeadClue(
                                        lead_id=f"lead_{c.fingerprint}_{uuid4().hex[:6]}",
                                        account_id=account_id,
                                        platform=platform,
                                        source_signal_id=device_sig_id,
                                        source_title=digest.title or "端侧博文",
                                        author_handle=c.author,
                                        comment_text=c.content,
                                        intent=c.intent,
                                        matched_keywords=c.matched_keywords,
                                        auto_reply_forbidden=True,
                                    )
                                )
                except Exception as exc:
                    logger.warning("设备端侧只读感知采集失败: %s", exc)

        # 4. External RSS Feed Harvesting
        if req.include_rss:
            rss_sources = [s for s in self.list_rss_sources() if s.enabled]
            for source in rss_sources[:3]:
                try:
                    resp = httpx.get(
                        source.url,
                        timeout=4.0,
                        follow_redirects=False,
                        headers={"User-Agent": "XoreSocialPerception/1.0"},
                    )
                    if resp.status_code == 200:
                        parsed_items = parse_rss_or_atom_xml(resp.text, max_items=2)
                        for item in parsed_items:
                            candidate_signals.append(
                                CandidateSignal(
                                    signal_id=f"sig_rss_{uuid4().hex[:10]}",
                                    account_id=account_id,
                                    platform=platform,
                                    source_type=SignalSourceType.RSS_FEED,
                                    source_name=source.name,
                                    source_url=item.get("link", ""),
                                    title=item["title"],
                                    summary=item.get("summary", ""),
                                    hashtags=source.niche_tags,
                                )
                            )
                except Exception as exc:
                    logger.debug("抓取 RSS 源 [%s] 失败: %s", source.name, exc)

        # 5. Built-in Hot Rank Topics
        if req.include_builtin_hot_rank:
            hot_list = _BUILTIN_HOT_TOPICS.get(platform, [])
            for title, desc, tags in hot_list:
                candidate_signals.append(
                    CandidateSignal(
                        signal_id=f"sig_hot_{uuid4().hex[:10]}",
                        account_id=account_id,
                        platform=platform,
                        source_type=SignalSourceType.HOT_RANK,
                        source_name=f"{platform.value}全网趋势热榜",
                        title=title,
                        summary=desc,
                        hashtags=tags,
                        metrics_preview={"hot_heat": 98500},
                    )
                )

        # 6. Manual Seed Signals
        for seed in req.manual_seeds:
            candidate_signals.append(
                CandidateSignal(
                    signal_id=f"sig_seed_{uuid4().hex[:10]}",
                    account_id=account_id,
                    platform=platform,
                    source_type=SignalSourceType.MANUAL_SEED,
                    source_name="运营人工种子",
                    source_url=seed.source_url or "",
                    title=seed.title,
                    summary=seed.summary or "",
                    hashtags=seed.tags,
                    metrics_preview={"engagement": seed.engagement_score},
                )
            )

        # 7. 4D Scoring & Hard Veto with ScorerAgent
        scorer = ScorerAgent(constitution, default_threshold=req.score_threshold)
        scored_signals: list[CandidateSignal] = []
        passed_count = 0
        vetoed_count = 0

        for sig in candidate_signals:
            scored_sig = scorer.evaluate_and_update_signal(sig, threshold=req.score_threshold)
            scored_signals.append(scored_sig)
            if scored_sig.status == SignalDecisionStatus.QUEUED_FOR_GATE:
                passed_count += 1
            else:
                vetoed_count += 1

        # 8. Persist signals and leads into sandbox sources/
        existing_signals = self._load_persisted_signals(account_id)
        sig_map = {s.signal_id: s for s in existing_signals}
        for s in scored_signals:
            sig_map[s.signal_id] = s
        # Keep most recent 120 signals
        updated_signals = list(sig_map.values())[-120:]
        self._save_persisted_signals(account_id, updated_signals)

        if new_leads:
            existing_leads = self._load_persisted_leads(account_id)
            lead_map = {item.lead_id: item for item in existing_leads}
            for item in new_leads:
                lead_map[item.lead_id] = item
            updated_leads = list(lead_map.values())[-200:]
            self._save_persisted_leads(account_id, updated_leads)

        # 9. Record Attribution Audit Ledger entry
        self._ledger.record(
            AuditLogCreateRequest(
                device_serial=effective_serial,
                account_id=account_id,
                platform=platform,
                task_id=f"collect_{uuid4().hex[:8]}",
                task_category=TaskCategory.COLLECT_SIGNAL,
                agent_name="MultiSourceCollector",
                constitution_version=constitution.version,
                rule_triggered="perception_4d_scored",
                input_summary=(
                    f"多源感知采集（设备端侧={req.include_device_screen}, "
                    f"RSS={req.include_rss}, 热榜={req.include_builtin_hot_rank}）"
                ),
                output_summary=(
                    f"采集信号 {len(scored_signals)} 条，通过 {passed_count} 条，"
                    f"否决 {vetoed_count} 条，提取潜客线索 {len(new_leads)} 条"
                ),
                confidence=1.0,
                approval_mode=ApprovalMode.CONTROLLED_AUTO,
                status="completed",
            )
        )

        return PerceptionCollectResponse(
            account_id=account_id,
            collected_count=len(scored_signals),
            passed_count=passed_count,
            vetoed_count=vetoed_count,
            new_leads_count=len(new_leads),
            circuit_tripped=False,
            screen_digest=screen_digest,
            signals=scored_signals,
            new_leads=new_leads,
        )
