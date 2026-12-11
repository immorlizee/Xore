"""Unit tests for RapidOCR-ONNX Screen Reading Accelerator & Digest Engine (Phase D / D2)."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from app.engines.ocr_accelerator import (
    OCRAccelerator,
    classify_comment_lead_intent,
    detect_risk_or_captcha,
    evaluate_own_7d_metrics,
    merge_and_deduplicate_comments,
    normalize_comment_fingerprint,
    parse_chinese_count,
)
from app.schemas.social_ops import (
    LeadIntentType,
    OCRTextLine,
    OwnMetricsEvaluateRequest,
    SocialPlatform,
)


class TestMetricParsersAndClassifiers:
    def test_parse_chinese_count(self) -> None:
        assert parse_chinese_count("1.2万") == 12000
        assert parse_chinese_count("3.5W") == 35000
        assert parse_chinese_count("4.8千") == 4800
        assert parse_chinese_count("2.1k") == 2100
        assert parse_chinese_count("856") == 856
        assert parse_chinese_count("0") == 0
        assert parse_chinese_count("点赞数未知") == 0

    def test_detect_risk_or_captcha(self) -> None:
        safe_texts = ["今天天气真好", "分享一套桌面搭配", "评论区交流"]
        assert detect_risk_or_captcha(safe_texts) is None

        risk_texts = ["登录保护", "请拖动下方滑块以完成拼图验证", "重试"]
        matched = detect_risk_or_captcha(risk_texts)
        assert matched is not None
        assert "拖动下方滑块" in matched

        account_warning = ["通知", "系统检测到账号存在异常，暂时限制部分功能"]
        matched_warn = detect_risk_or_captcha(account_warning)
        assert matched_warn is not None
        assert "账号存在异常" in matched_warn

    def test_classify_comment_lead_intent(self) -> None:
        intent, hits = classify_comment_lead_intent("求链接，这个怎么买？")
        assert intent == LeadIntentType.PURCHASE_INQUIRY
        assert "求链接" in hits
        assert "怎么买" in hits

        intent_pain, hits_pain = classify_comment_lead_intent("千万别买，发热严重掉电快，已避坑")
        assert intent_pain == LeadIntentType.PAIN_POINT
        assert "发热" in hits_pain
        assert "避坑" in hits_pain
        assert "掉电快" in hits_pain

        intent_cmp, hits_cmp = classify_comment_lead_intent("这款和Mate60对比哪个好？有什么区别")
        assert intent_cmp == LeadIntentType.COMPARISON
        assert "对比" in hits_cmp
        assert "哪个好" in hits_cmp

        intent_other, hits_other = classify_comment_lead_intent("博主拍照技术真棒，好看！")
        assert intent_other == LeadIntentType.OTHER
        assert hits_other == []

    def test_normalize_comment_fingerprint(self) -> None:
        text1 = "求链接！ 刚刚 广东"
        clean1, fp1 = normalize_comment_fingerprint(text1)
        assert clean1 == "求链接！"
        assert len(fp1) == 12

        text2 = "求链接！ 15分钟前 回复"
        clean2, fp2 = normalize_comment_fingerprint(text2)
        assert clean2 == "求链接！"
        assert fp1 == fp2  # Same core comment produces identical fingerprint

    def test_merge_and_deduplicate_comments(self) -> None:
        raw_list = [
            "张三：求链接 刚刚 上海",
            "张三：求链接 5分钟前 回复",  # Duplicate with different tail noise
            "李四: 多少钱出？ 昨天 20:15",
            "说点什么...",  # Chrome UI noise word to filter out
            "王五：发热严重，后悔买了 3天前",
            ("", "首页"),  # Noise word tuple to filter out
            ("赵六", "和Pro对比哪个好？ 刚刚"),
        ]
        items = merge_and_deduplicate_comments(raw_list)
        assert len(items) == 4

        authors = [it.author for it in items]
        assert "张三" in authors
        assert "李四" in authors
        assert "王五" in authors
        assert "赵六" in authors

        lead_map = {it.author: it for it in items}
        assert lead_map["张三"].intent == LeadIntentType.PURCHASE_INQUIRY
        assert lead_map["李四"].intent == LeadIntentType.PURCHASE_INQUIRY
        assert lead_map["王五"].intent == LeadIntentType.PAIN_POINT
        assert lead_map["赵六"].intent == LeadIntentType.COMPARISON


class TestOCRAcceleratorCore:
    @pytest.fixture
    def mock_adb(self) -> MagicMock:
        adb = MagicMock()
        adb.get_screen_size.return_value = (1080, 2400)
        adb.capture_screenshot_png.return_value = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
        adb.dump_ui_hierarchy_xml.return_value = None
        return adb

    def test_locate_text_targets(self, mock_adb: MagicMock) -> None:
        accelerator = OCRAccelerator(adb=mock_adb)
        lines = [
            OCRTextLine(text="关注", confidence=0.95, center_x=100, center_y=120),
            OCRTextLine(text="立即购买", confidence=0.92, center_x=500, center_y=2200),
            OCRTextLine(text="加入购物车", confidence=0.88, center_x=300, center_y=2200),
            OCRTextLine(text="购物车", confidence=0.85, center_x=300, center_y=2200),
            OCRTextLine(text="低置信购买", confidence=0.40, center_x=500, center_y=2200),
        ]

        # Exact match preferred
        targets = accelerator.locate_text_targets(lines, "购物车")
        assert len(targets) == 1
        assert targets[0].text == "购物车"

        # Substring match when no exact match
        targets_sub = accelerator.locate_text_targets(lines, "立即")
        assert len(targets_sub) == 1
        assert targets_sub[0].text == "立即购买"

        # Ignores below min_confidence
        targets_low = accelerator.locate_text_targets(lines, "低置信购买", min_confidence=0.68)
        assert len(targets_low) == 0

        # Empty keyword returns empty list
        assert accelerator.locate_text_targets(lines, "") == []

    def test_format_ocr_context_for_llm(self, mock_adb: MagicMock) -> None:
        accelerator = OCRAccelerator(adb=mock_adb)
        lines = [
            OCRTextLine(text="小红书热榜", confidence=0.95, center_x=540, center_y=150),
            OCRTextLine(text="数码好物推荐", confidence=0.90, center_x=540, center_y=320),
        ]
        context = accelerator.format_ocr_context_for_llm(lines)
        assert '[OCR#1] "小红书热榜" (540,150)' in context
        assert '[OCR#2] "数码好物推荐" (540,320)' in context

    def test_summarize_post_screen_fused(self, mock_adb: MagicMock) -> None:
        accelerator = OCRAccelerator(adb=mock_adb)
        ocr_lines = [
            OCRTextLine(text="@数码小天才", confidence=0.95, center_x=200, center_y=200),
            OCRTextLine(
                text="Redmi K30 Pro评测：2026年还值得买吗？",
                confidence=0.96,
                center_x=540,
                center_y=350,
            ),
            OCRTextLine(
                text="真全面屏确实棒，续航表现很给力。#手机评测 #数码好物",
                confidence=0.92,
                center_x=540,
                center_y=500,
            ),
            OCRTextLine(text="获赞 1.5万", confidence=0.90, center_x=200, center_y=2100),
            OCRTextLine(text="收藏 8.2千", confidence=0.88, center_x=500, center_y=2100),
            OCRTextLine(text="全部评论 320", confidence=0.93, center_x=540, center_y=1200),
            OCRTextLine(
                text="极客小哥：多少钱收的？求链接 刚刚",
                confidence=0.91,
                center_x=540,
                center_y=1350,
            ),
            OCRTextLine(
                text="等等党：发热严重吗？ 2分钟前",
                confidence=0.89,
                center_x=540,
                center_y=1450,
            ),
        ]

        digest = accelerator.summarize_post_screen(
            ocr_lines_override=ocr_lines,
            device_serial="c4afe37a",
            platform=SocialPlatform.XIAOHONGSHU,
        )

        assert digest.device_serial == "c4afe37a"
        assert digest.platform == SocialPlatform.XIAOHONGSHU
        assert digest.author == "数码小天才"
        assert "Redmi K30 Pro评测" in digest.title
        assert "手机评测" in digest.hashtags
        assert "数码好物" in digest.hashtags
        assert digest.likes_count == 15000
        assert digest.collects_count == 8200
        assert digest.comments_count >= 2
        assert digest.risk_warning_detected is False
        assert len(digest.extracted_comments) == 2

        # Check comment lead classification
        lead_types = {c.author: c.intent for c in digest.extracted_comments}
        assert lead_types["极客小哥"] == LeadIntentType.PURCHASE_INQUIRY
        assert lead_types["等等党"] == LeadIntentType.PAIN_POINT

    def test_summarize_post_screen_with_risk_warning(self, mock_adb: MagicMock) -> None:
        accelerator = OCRAccelerator(adb=mock_adb)
        ocr_lines = [
            OCRTextLine(text="安全验证", confidence=0.99, center_x=540, center_y=900),
            OCRTextLine(
                text="请拖动下方滑块以完成拼图验证",
                confidence=0.98,
                center_x=540,
                center_y=1100,
            ),
        ]
        digest = accelerator.summarize_post_screen(
            ocr_lines_override=ocr_lines,
            device_serial="c4afe37a",
        )
        assert digest.risk_warning_detected is True
        assert digest.risk_warning_detail is not None
        assert "拖动下方滑块" in digest.risk_warning_detail

    def test_summarize_post_screen_positional_serial(self, mock_adb: MagicMock) -> None:
        accelerator = OCRAccelerator(adb=mock_adb)
        with patch.object(accelerator, "recognize_frame", return_value=([], 12.5)):
            digest = accelerator.summarize_post_screen("c4afe37a")
            assert digest.device_serial == "c4afe37a"
            mock_adb.capture_screenshot_png.assert_called_with("c4afe37a")

    def test_get_runtime_status(self, mock_adb: MagicMock) -> None:
        accelerator = OCRAccelerator(adb=mock_adb)
        status = accelerator.get_runtime_status()
        assert isinstance(status.available, bool)
        assert isinstance(status.providers, list)
        assert status.active_provider in (
            "CPUExecutionProvider",
            "CUDAExecutionProvider",
            "unavailable",
        )


class TestOwnMetricsEvaluation:
    def test_metrics_evaluation_normal(self) -> None:
        req = OwnMetricsEvaluateRequest(
            current_7d_avg_views=850.0,
            baseline_7d_avg_views=1000.0,
            current_7d_interaction_rate=0.08,
            baseline_7d_interaction_rate=0.10,
        )
        res = evaluate_own_7d_metrics("acct_xhs_01", req)
        assert res.account_id == "acct_xhs_01"
        assert res.views_drop_pct == 15.0
        assert res.interaction_drop_pct == 20.0
        assert res.max_drop_pct == 20.0
        assert res.tripped_circuit_breaker is False

    def test_metrics_evaluation_trip_circuit_breaker(self) -> None:
        # Drop > 40% triggers circuit breaker
        req = OwnMetricsEvaluateRequest(
            current_7d_avg_views=500.0,
            baseline_7d_avg_views=1000.0,  # 50% drop
            current_7d_interaction_rate=0.09,
            baseline_7d_interaction_rate=0.10,
        )
        res = evaluate_own_7d_metrics("acct_xhs_01", req)
        assert res.views_drop_pct == 50.0
        assert res.max_drop_pct == 50.0
        assert res.tripped_circuit_breaker is True

    def test_metrics_evaluation_with_ocr_raw_text(self) -> None:
        req = OwnMetricsEvaluateRequest(
            current_7d_avg_views=0.0,
            baseline_7d_avg_views=5000.0,
            raw_screen_text="创作者中心 数据概览\n近7日阅读: 2000\n互动率: 5.2%",
        )
        res = evaluate_own_7d_metrics("acct_xhs_02", req)
        assert res.current_7d_avg_views == 2000.0
        assert res.views_drop_pct == 60.0
        assert res.tripped_circuit_breaker is True
