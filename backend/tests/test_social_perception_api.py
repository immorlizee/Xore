"""Integration tests for Phase D Perception, OCR, RSS, Notifiers & Morning Gate REST APIs."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.api import social_ops as social_ops_module
from app.main import create_app
from app.schemas.social_ops import (
    ExtractedCommentItem,
    LeadIntentType,
    ScreenPostDigest,
    SocialPlatform,
)


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    test_services = social_ops_module.SocialOpsServices(data_root=tmp_path / "data")
    social_ops_module.services = test_services
    app = create_app()
    return TestClient(app)


class TestPerceptionAndOCRAPI:
    def test_get_ocr_status(self, client: TestClient) -> None:
        resp = client.get("/api/v1/social/ocr/status")
        assert resp.status_code == 200
        data = resp.json()
        assert "available" in data
        assert "active_provider" in data
        assert isinstance(data["providers"], list)

    def test_ocr_benchmark_endpoint(self, client: TestClient) -> None:
        mock_digest = ScreenPostDigest(
            device_serial="c4afe37a",
            platform=SocialPlatform.XIAOHONGSHU,
            title="Redmi K30 Pro深度评测",
            body_summary="全面屏体验与发热控制",
            hashtags=["手机评测"],
            likes_count=1500,
            collects_count=800,
            comments_count=120,
            ocr_line_count=8,
            ocr_elapsed_ms=45.2,
        )
        with patch.object(
            social_ops_module.services.ocr,
            "summarize_post_screen",
            return_value=mock_digest,
        ):
            resp = client.post("/api/v1/social/ocr/benchmark/c4afe37a")
            assert resp.status_code == 200
            data = resp.json()
            assert data["device_serial"] == "c4afe37a"
            assert data["title"] == "Redmi K30 Pro深度评测"
            assert data["likes_count"] == 1500

    def test_rss_sources_crud(self, client: TestClient) -> None:
        get_res = client.get("/api/v1/social/rss-sources")
        assert get_res.status_code == 200
        initial_sources = get_res.json()
        assert len(initial_sources) >= 1

        update_payload = {
            "sources": [
                {
                    "source_id": "rss_custom_01",
                    "name": "极客视界",
                    "url": "https://example.com/geek/rss",
                    "niche_tags": ["前沿数码", "极客生活"],
                    "enabled": True,
                }
            ]
        }
        put_res = client.put("/api/v1/social/rss-sources", json=update_payload)
        assert put_res.status_code == 200
        updated = put_res.json()
        assert len(updated) == 1
        assert updated[0]["source_id"] == "rss_custom_01"


class TestPerceptionCollectAndMorningGate:
    @pytest.fixture
    def test_account(self, client: TestClient) -> str:
        acct_payload = {
            "account_id": "acct_xhs_gate_01",
            "platform": "xiaohongshu",
            "handle": "geek_tester",
            "display_name": "极客小修",
            "niche": "数码好物测评",
            "device_serial": "c4afe37a",
            "exclusive_dedicated": False,
        }
        res = client.post("/api/v1/social/accounts", json=acct_payload)
        assert res.status_code == 200
        return res.json()["account_id"]

    def test_collect_and_score_pipeline(
        self, client: TestClient, test_account: str
    ) -> None:
        mock_comments = [
            ExtractedCommentItem(
                comment_id="cmt_lead_01",
                author="求购用户A",
                content="多少钱能出？诚心要求链接",
                intent=LeadIntentType.PURCHASE_INQUIRY,
                matched_keywords=["多少钱", "求链接"],
                fingerprint="fp1111",
            )
        ]
        mock_digest = ScreenPostDigest(
            device_serial="c4afe37a",
            platform=SocialPlatform.XIAOHONGSHU,
            title="Redmi K30 Pro深度评测：2026年还值得买吗？",
            body_summary="全面屏日常体验测评，续航避坑指南。",
            hashtags=["手机评测", "数码好物"],
            likes_count=2100,
            collects_count=980,
            extracted_comments=mock_comments,
            risk_warning_detected=False,
        )

        with patch.object(
            social_ops_module.services.ocr,
            "summarize_post_screen",
            return_value=mock_digest,
        ):
            collect_req = {
                "include_device_screen": True,
                "include_rss": False,
                "include_builtin_hot_rank": True,
                "manual_seeds": [
                    {
                        "title": "2026年小屏旗舰避坑指南",
                        "summary": "详细拆解续航、发热与手感。",
                        "tags": ["小屏手机", "避坑"],
                        "engagement_score": 500,
                    }
                ],
                "score_threshold": 7.0,
                "now_hhmm": "14:20",
            }
            resp = client.post(
                f"/api/v1/social/accounts/{test_account}/perception/collect-and-score",
                json=collect_req,
            )
            assert resp.status_code == 200
            data = resp.json()
            assert data["circuit_tripped"] is False
            assert data["collected_count"] >= 2
            assert data["new_leads_count"] >= 1

        # Check signals and leads queries
        sig_resp = client.get(f"/api/v1/social/accounts/{test_account}/signals")
        assert sig_resp.status_code == 200
        assert len(sig_resp.json()) >= 2

        lead_resp = client.get(f"/api/v1/social/accounts/{test_account}/leads")
        assert lead_resp.status_code == 200
        leads = lead_resp.json()
        assert len(leads) >= 1
        assert leads[0]["author_handle"] == "求购用户A"
        assert leads[0]["auto_reply_forbidden"] is True

    def test_metrics_7d_evaluate_and_circuit_trip(
        self, client: TestClient, test_account: str
    ) -> None:
        # 1. Normal evaluation (< 40% drop)
        eval_payload = {
            "current_7d_avg_views": 850.0,
            "baseline_7d_avg_views": 1000.0,
            "current_7d_interaction_rate": 0.08,
            "baseline_7d_interaction_rate": 0.10,
        }
        resp = client.post(
            f"/api/v1/social/accounts/{test_account}/metrics-7d/evaluate",
            json=eval_payload,
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["tripped_circuit_breaker"] is False

        # 2. Critical drop (> 40%) -> automatically trips circuit breaker
        drop_payload = {
            "current_7d_avg_views": 450.0,
            "baseline_7d_avg_views": 1000.0,  # 55% drop
            "current_7d_interaction_rate": 0.08,
            "baseline_7d_interaction_rate": 0.10,
        }
        drop_resp = client.post(
            f"/api/v1/social/accounts/{test_account}/metrics-7d/evaluate",
            json=drop_payload,
        )
        assert drop_resp.status_code == 200
        drop_data = drop_resp.json()
        assert drop_data["tripped_circuit_breaker"] is True

        # Verify breaker state
        st_resp = client.get(f"/api/v1/social/circuit-breakers/{test_account}")
        assert st_resp.status_code == 200
        assert st_resp.json()["trip_reason"] == "metrics_drop_40pct"

    def test_morning_gate_push_and_decide_flow(
        self, client: TestClient, test_account: str
    ) -> None:
        # Push batch
        push_resp = client.post(
            f"/api/v1/social/accounts/{test_account}/morning-gate/push?max_items=3"
        )
        assert push_resp.status_code == 200
        batch = push_resp.json()
        batch_id = batch["batch_id"]
        assert batch["status"] == "waiting_human"
        assert len(batch["items"]) >= 1

        # Query batch list
        list_resp = client.get("/api/v1/social/morning-gate/batches")
        assert list_resp.status_code == 200
        assert any(b["batch_id"] == batch_id for b in list_resp.json())

        # Decide: approve item 1
        decide_payload = {
            "reply_text": "1",
            "operator_name": "chief_editor",
            "source_channel": "workbench",
        }
        decide_resp = client.post(
            f"/api/v1/social/morning-gate/{batch_id}/decide",
            json=decide_payload,
        )
        assert decide_resp.status_code == 200
        decided_data = decide_resp.json()
        assert decided_data["status"] == "approved"
        assert decided_data["selected_indices"] == [1]
        assert decided_data["decided_by"] == "chief_editor"

        # Attempt to decide again -> 400 Bad Request
        dup_resp = client.post(
            f"/api/v1/social/morning-gate/{batch_id}/decide",
            json=decide_payload,
        )
        assert dup_resp.status_code == 400


class TestNotifiersAPI:
    def test_notifiers_config_and_test_send(self, client: TestClient) -> None:
        # 1. Get initial masked config
        res = client.get("/api/v1/social/notifiers/config")
        assert res.status_code == 200
        channels = res.json()["channels"]
        assert len(channels) == 3

        # 2. Update Feishu channel config
        update_payload = {
            "channels": [
                {
                    "platform": "feishu",
                    "enabled": True,
                    "webhook_url": "https://open.feishu.cn/open-apis/bot/v2/hook/sample-token-123456",
                    "secret": "feishu-secret-abc",
                }
            ]
        }
        put_res = client.put("/api/v1/social/notifiers/config", json=update_payload)
        assert put_res.status_code == 200
        updated_channels = put_res.json()["channels"]
        feishu_view = next(c for c in updated_channels if c["platform"] == "feishu")
        assert feishu_view["enabled"] is True
        assert feishu_view["configured"] is True
        assert feishu_view["has_secret"] is True
        assert "sample" not in feishu_view["masked_target"] or "..." in feishu_view["masked_target"]

        # 3. Test notifier send (graceful fallback)
        test_payload = {
            "platform": "feishu",
            "message": "【测试连通性】晨间选题放行测试",
        }
        with patch("httpx.post") as mock_post:
            mock_post.return_value.status_code = 200
            mock_post.return_value.json.return_value = {"code": 0, "msg": "success"}
            test_res = client.post("/api/v1/social/notifiers/test", json=test_payload)
            assert test_res.status_code == 200
            results = test_res.json()
            assert len(results) >= 1
            assert results[0]["delivered"] is True
