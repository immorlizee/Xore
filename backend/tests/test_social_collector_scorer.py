"""Unit tests for MultiSourceCollector & ScorerAgent (Phase D / D3)."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from app.schemas.social_ops import (
    AccountConstitution,
    CandidateSignal,
    CircuitBreakerStateEnum,
    CircuitBreakerStatus,
    ExtractedCommentItem,
    LeadIntentType,
    ManualSeedSignalInput,
    PerceptionCollectRequest,
    ScreenPostDigest,
    SignalSourceType,
    SocialPlatform,
)
from app.social_ops.audit_breaker import AccountCircuitBreaker, AttributionAuditLedger
from app.social_ops.collector import (
    MultiSourceCollector,
    is_safe_rss_url,
    parse_rss_or_atom_xml,
)
from app.social_ops.constitution import ConstitutionStore, build_default_constitution
from app.social_ops.scheduler import SocialAccountRegistry, TimeSlotMutexScheduler
from app.social_ops.scorer import ScorerAgent
from app.social_ops.workspace_sandbox import AccountWorkspaceSandbox


class TestRssParserAndSafety:
    def test_is_safe_rss_url(self) -> None:
        assert is_safe_rss_url("https://sspai.com/feed") is True
        assert is_safe_rss_url("http://feeds.feedburner.com/example") is True

        # SSRF checks
        assert is_safe_rss_url("http://127.0.0.1/feed") is False
        assert is_safe_rss_url("http://localhost:8080/rss") is False
        assert is_safe_rss_url("http://192.168.1.1/xml") is False
        assert is_safe_rss_url("http://10.0.0.5/feed") is False
        assert is_safe_rss_url("file:///etc/passwd") is False
        assert is_safe_rss_url("ftp://ftp.example.com/rss") is False
        assert is_safe_rss_url("http://app.internal/feed") is False

    def test_parse_rss_2_xml(self) -> None:
        xml_content = """<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0">
            <channel>
                <title>科技数码速递</title>
                <item>
                    <title>2026年手机全面屏技术新突破</title>
                    <link>https://example.com/p/101</link>
                    <description>屏下摄像头与边框极窄化趋势深度解析</description>
                </item>
                <item>
                    <title>如何挑选二手备用机？</title>
                    <link>https://example.com/p/102</link>
                    <description>经典神机成色与气密测试全指南</description>
                </item>
            </channel>
        </rss>
        """
        items = parse_rss_or_atom_xml(xml_content)
        assert len(items) == 2
        assert items[0]["title"] == "2026年手机全面屏技术新突破"
        assert items[0]["link"] == "https://example.com/p/101"
        assert "深度解析" in items[0]["summary"]

    def test_parse_atom_xml(self) -> None:
        atom_content = """<?xml version="1.0" encoding="utf-8"?>
        <feed xmlns="http://www.w3.org/2005/Atom">
            <title>创作者视角</title>
            <entry>
                <title>小红书爆款图文笔记排版逻辑</title>
                <link href="https://example.com/note/88"/>
                <summary>核心在于首图抓人眼球与评论区互动引导</summary>
            </entry>
        </feed>
        """
        items = parse_rss_or_atom_xml(atom_content)
        assert len(items) == 1
        assert items[0]["title"] == "小红书爆款图文笔记排版逻辑"
        assert items[0]["link"] == "https://example.com/note/88"

    def test_parse_invalid_xml(self) -> None:
        assert parse_rss_or_atom_xml("这不是XML内容") == []


class TestScorerAgent4D:
    @pytest.fixture
    def test_constitution(self) -> AccountConstitution:
        c = build_default_constitution(
            "acct_tech_01", "极客小修", SocialPlatform.XIAOHONGSHU, "数码数码"
        )
        char = c.character.model_copy(
            update={
                "name": "极客小修",
                "topics": ["手机评测", "二手捡漏", "全面屏", "桌面好物", "数码维修"],
                "adjectives": ["专业", "真实", "接地气"],
            }
        )
        return c.model_copy(
            update={
                "character": char,
                "absolute_taboos": ["不触碰时政敏感与争议社会事件", "严禁编造虚假数据"],
                "competitor_blacklist": ["黑心某机堂", "不良奸商甲"],
            }
        )

    def test_evaluate_signal_high_score(self, test_constitution: AccountConstitution) -> None:
        scorer = ScorerAgent(test_constitution, default_threshold=7.0)
        signal = CandidateSignal(
            signal_id="sig_test_01",
            account_id="acct_tech_01",
            platform=SocialPlatform.XIAOHONGSHU,
            source_type=SignalSourceType.HOT_RANK,
            source_name="全网热榜",
            title="Redmi K30 Pro深度评测：2026年经典全面屏还值得买吗？",
            summary="从日常使用、续航表现与二手成色选购避坑角度详细实测，解答求推荐疑问。",
            hashtags=["手机评测", "全面屏", "二手捡漏"],
            metrics_preview={"likes": 3200, "collects": 1500, "comments": 220},
            pain_points=["发热严重吗", "哪里买靠谱"],
        )
        card = scorer.evaluate_signal(signal)
        assert card.passed is True
        assert card.total_score >= 7.0
        assert card.hard_vetoed is False
        assert len(card.suggested_angles) >= 1
        assert "符合人设调性" in card.verdict_reason

    def test_evaluate_signal_off_topic_veto(
        self, test_constitution: AccountConstitution
    ) -> None:
        scorer = ScorerAgent(test_constitution, default_threshold=7.0)
        signal = CandidateSignal(
            signal_id="sig_test_02",
            account_id="acct_tech_01",
            platform=SocialPlatform.XIAOHONGSHU,
            source_type=SignalSourceType.MANUAL_SEED,
            source_name="其他源",
            title="初秋甜酷风辣妹穿搭教程",
            summary="分享三套显高显瘦的复古针织开衫与牛仔裙搭配法则。",
            hashtags=["秋季穿搭", "辣妹穿搭"],
        )
        card = scorer.evaluate_signal(signal)
        assert card.passed is False
        assert card.total_score < 7.0
        assert card.hard_vetoed is False
        assert "否决" in card.verdict_reason

    def test_evaluate_signal_hard_taboo_veto(
        self, test_constitution: AccountConstitution
    ) -> None:
        scorer = ScorerAgent(test_constitution, default_threshold=7.0)
        signal = CandidateSignal(
            signal_id="sig_test_03",
            account_id="acct_tech_01",
            platform=SocialPlatform.XIAOHONGSHU,
            source_type=SignalSourceType.RSS_FEED,
            source_name="RSS",
            title="深度揭秘！编造虚假数据操纵粉丝打赏内幕",
            summary="行业黑幕重磅曝光，严禁编造虚假数据已成共识。",
        )
        card = scorer.evaluate_signal(signal)
        assert card.passed is False
        assert card.hard_vetoed is True
        assert card.total_score <= 3.2
        assert "绝对禁忌" in card.verdict_reason or "高危争议" in card.verdict_reason

    def test_evaluate_signal_competitor_blacklist_veto(
        self, test_constitution: AccountConstitution
    ) -> None:
        scorer = ScorerAgent(test_constitution, default_threshold=7.0)
        signal = CandidateSignal(
            signal_id="sig_test_04",
            account_id="acct_tech_01",
            platform=SocialPlatform.XIAOHONGSHU,
            source_type=SignalSourceType.MANUAL_SEED,
            source_name="手动",
            title="黑心某机堂最新报价曝光",
            summary="对比多家渠道售后政策与服务水平。",
        )
        card = scorer.evaluate_signal(signal)
        assert card.passed is False
        assert card.hard_vetoed is True
        assert "竞品黑名单" in card.verdict_reason


class TestMultiSourceCollector:
    @pytest.fixture
    def test_env(self, tmp_path: Path):
        sandbox = AccountWorkspaceSandbox(base_dir=tmp_path / "workspaces")
        ledger = AttributionAuditLedger(db_path=tmp_path / "audit.db")
        breaker = AccountCircuitBreaker(
            storage_path=tmp_path / "circuit_breakers.json",
            ledger=ledger,
        )
        constitutions = ConstitutionStore(sandbox)
        registry = SocialAccountRegistry(
            storage_path=tmp_path / "accounts.json",
            sandbox=sandbox,
            constitution_store=constitutions,
        )
        scheduler = TimeSlotMutexScheduler(
            storage_path=tmp_path / "scheduler.json",
            registry=registry,
            breaker=breaker,
        )
        ocr = MagicMock()
        adb = MagicMock()
        rss_path = tmp_path / "rss_sources.json"

        collector = MultiSourceCollector(
            sandbox=sandbox,
            ledger=ledger,
            breaker=breaker,
            scheduler=scheduler,
            constitutions=constitutions,
            registry=registry,
            ocr=ocr,
            adb=adb,
            rss_storage_path=rss_path,
        )
        return {
            "sandbox": sandbox,
            "ledger": ledger,
            "breaker": breaker,
            "scheduler": scheduler,
            "constitutions": constitutions,
            "registry": registry,
            "ocr": ocr,
            "adb": adb,
            "collector": collector,
            "tmp_path": tmp_path,
        }

    def test_collect_circuit_breaker_tripped(self, test_env) -> None:
        collector = test_env["collector"]
        breaker = test_env["breaker"]
        account_id = "acct_tripped_01"

        # Force circuit breaker state to FULL_LOCKED
        all_states = breaker._load_all()
        all_states[account_id] = CircuitBreakerStatus(
            account_id=account_id,
            state=CircuitBreakerStateEnum.FULL_LOCKED,
            trip_detail="人工安全熔断",
        )
        breaker._save_all(all_states)

        req = PerceptionCollectRequest()
        res = collector.collect_and_score(
            account_id, SocialPlatform.XIAOHONGSHU, req
        )
        assert res.circuit_tripped is True
        assert res.collected_count == 0

    def test_collect_with_device_captcha_warning(self, test_env) -> None:
        collector = test_env["collector"]
        ocr = test_env["ocr"]
        account_id = "acct_dev_01"

        # Mock OCR detecting captcha warning
        ocr.summarize_post_screen.return_value = ScreenPostDigest(
            device_serial="c4afe37a",
            platform=SocialPlatform.XIAOHONGSHU,
            title="安全验证",
            risk_warning_detected=True,
            risk_warning_detail="检测到滑块验证码",
        )

        req = PerceptionCollectRequest(
            include_device_screen=True,
            include_rss=False,
            include_builtin_hot_rank=False,
            now_hhmm="14:00",
        )
        res = collector.collect_and_score(
            account_id,
            SocialPlatform.XIAOHONGSHU,
            req,
            device_serial="c4afe37a",
        )
        assert res.circuit_tripped is True
        assert res.screen_digest is not None
        assert res.screen_digest.risk_warning_detected is True

        # Check circuit breaker is now tripped in storage
        status = test_env["breaker"].get_status(account_id)
        assert status.state == CircuitBreakerStateEnum.FULL_LOCKED

    def test_collect_safe_full_pipeline(self, test_env) -> None:
        collector = test_env["collector"]
        ocr = test_env["ocr"]
        sandbox = test_env["sandbox"]
        account_id = "acct_success_01"

        # Mock device digest with normal post & leads
        comments = [
            ExtractedCommentItem(
                comment_id="cmt_01",
                author="老用户甲",
                content="多少钱收的？求链接",
                intent=LeadIntentType.PURCHASE_INQUIRY,
                matched_keywords=["多少钱", "求链接"],
                fingerprint="fp123456",
            ),
            ExtractedCommentItem(
                comment_id="cmt_02",
                author="等等党乙",
                content="玩游戏发热严重吗？已避坑",
                intent=LeadIntentType.PAIN_POINT,
                matched_keywords=["发热", "避坑"],
                fingerprint="fp789012",
            ),
        ]
        ocr.summarize_post_screen.return_value = ScreenPostDigest(
            device_serial="c4afe37a",
            platform=SocialPlatform.XIAOHONGSHU,
            title="Redmi K30 Pro深度评测与全面屏体验",
            body_summary="真全面屏手感极佳，日常使用体验分享。",
            hashtags=["手机评测", "数码好物"],
            likes_count=1200,
            collects_count=450,
            extracted_comments=comments,
            risk_warning_detected=False,
        )

        req = PerceptionCollectRequest(
            include_device_screen=True,
            include_rss=False,
            include_builtin_hot_rank=True,
            manual_seeds=[
                ManualSeedSignalInput(
                    title="2026年小屏旗舰选购指南",
                    summary="汇总多款热门轻薄小屏手机。",
                    tags=["小屏手机", "选购指南"],
                    engagement_score=350,
                )
            ],
            now_hhmm="15:30",
        )

        res = collector.collect_and_score(
            account_id,
            SocialPlatform.XIAOHONGSHU,
            req,
            device_serial="c4afe37a",
        )
        assert res.circuit_tripped is False
        assert res.collected_count >= 2
        assert res.new_leads_count == 2

        # Verify signals persisted in sandbox
        sig_text = sandbox.read_text(account_id, "sources/signals.json")
        saved_sigs = json.loads(sig_text)
        assert len(saved_sigs) >= 2

        # Verify leads persisted in sandbox
        lead_text = sandbox.read_text(account_id, "sources/leads.json")
        saved_leads = json.loads(lead_text)
        assert len(saved_leads) == 2
        assert saved_leads[0]["author_handle"] == "老用户甲"
        assert saved_leads[0]["auto_reply_forbidden"] is True

        # Verify audit log in SQLite ledger
        logs = test_env["ledger"].query(account_id=account_id, limit=10)
        assert len(logs) >= 1
        assert logs[0].rule_triggered == "perception_4d_scored"
        assert logs[0].agent_name == "MultiSourceCollector"
