"""Unit and integration tests for Phase F: Controlled Execution, Intent Routing, and Weekly Review Loop."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.social_ops import SocialOpsServices, social_ops_router
from app.schemas.social_ops import (
    CommentIntentCategory,
    CommentRouteRequest,
    PublishChannelMode,
    PublishTaskRequest,
    SocialAccountCreateRequest,
    SocialPlatform,
    WeeklyReviewApplyRequest,
)


@pytest.fixture
def test_app(tmp_path: Path):
    app = FastAPI()
    test_services = SocialOpsServices(data_root=tmp_path / "social_data")

    # Monkeypatch singleton
    import app.api.social_ops as s_mod

    orig_services = s_mod.services
    s_mod.services = test_services
    app.include_router(social_ops_router)

    yield app, test_services, TestClient(app)

    s_mod.services = orig_services


def test_publish_execution_and_circuit_tripping(test_app):
    _, services, client = test_app

    acc = services.registry.create_account(
        SocialAccountCreateRequest(
            platform=SocialPlatform.XIAOHONGSHU,
            account_alias="test_publish_flow",
            handle="test_publish_flow",
            display_name="发布测试号",
        )
    )

    # 1. Normal Mobile Draft Auto publish -> Success
    res = client.post(
        f"/api/v1/social/accounts/{acc.account_id}/publish/execute",
        json=PublishTaskRequest(
            account_id=acc.account_id,
            draft_id="draft_123",
            title="小红书干货发布",
            body_text="干货正文内容",
            channel_mode=PublishChannelMode.MOBILE_DRAFT_AUTO,
        ).model_dump(),
    )
    assert res.status_code == 200
    pub_res = res.json()
    assert pub_res["success"] is True
    assert "端侧真机 App 本地草稿箱" in pub_res["detail"]

    # 2. Official API without config -> Fail once
    res_fail1 = client.post(
        f"/api/v1/social/accounts/{acc.account_id}/publish/execute",
        json=PublishTaskRequest(
            account_id=acc.account_id,
            draft_id="draft_124",
            title="小红书API发布尝试",
            body_text="正文",
            channel_mode=PublishChannelMode.OFFICIAL_API,
        ).model_dump(),
    )
    assert res_fail1.status_code == 200
    assert res_fail1.json()["success"] is False
    assert res_fail1.json()["circuit_breaker_tripped"] is False

    # 3. Fail second consecutive time -> Circuit breaker trips!
    res_fail2 = client.post(
        f"/api/v1/social/accounts/{acc.account_id}/publish/execute",
        json=PublishTaskRequest(
            account_id=acc.account_id,
            draft_id="draft_125",
            title="小红书API发布二次尝试",
            body_text="正文",
            channel_mode=PublishChannelMode.OFFICIAL_API,
        ).model_dump(),
    )
    assert res_fail2.status_code == 200
    assert res_fail2.json()["success"] is False
    assert res_fail2.json()["circuit_breaker_tripped"] is True

    # 4. Subsequent publish blocked by circuit breaker
    res_blocked = client.post(
        f"/api/v1/social/accounts/{acc.account_id}/publish/execute",
        json=PublishTaskRequest(
            account_id=acc.account_id,
            draft_id="draft_126",
            title="已熔断测试",
            body_text="正文",
            channel_mode=PublishChannelMode.MOBILE_DRAFT_AUTO,
        ).model_dump(),
    )
    assert res_blocked.status_code == 200
    assert "发布拦截：当前账号已触发熔断锁死" in res_blocked.json()["detail"]


def test_comment_intent_routing_and_complaint_lock(test_app):
    _, services, client = test_app

    acc = services.registry.create_account(
        SocialAccountCreateRequest(
            platform=SocialPlatform.DOUYIN,
            account_alias="test_comment_flow",
            handle="test_comment_flow",
            display_name="抖音互动测试",
        )
    )

    # 1. Standard low risk interaction -> safe rotating reply
    res_std = client.post(
        "/api/v1/social/comments/route",
        json=CommentRouteRequest(
            account_id=acc.account_id,
            comment_id="c_1",
            source_author="fan_123",
            raw_text="求链接，怎么买？多少钱一套？",
            is_own_post=True,
        ).model_dump(),
    )
    assert res_std.status_code == 200
    route_std = res_std.json()
    assert route_std["category"] == CommentIntentCategory.STANDARD_INTERACTION.value
    assert route_std["is_locked_to_human"] is False
    assert route_std["recommended_reply"] is not None

    # 2. Complaint or after-sales -> PERMANENTLY LOCKED to human
    res_bad = client.post(
        "/api/v1/social/comments/route",
        json=CommentRouteRequest(
            account_id=acc.account_id,
            comment_id="c_2",
            source_author="angry_user",
            raw_text="收到货根本不能用，破损严重！退货！必须给我赔偿！",
            is_own_post=True,
        ).model_dump(),
    )
    assert res_bad.status_code == 200
    route_bad = res_bad.json()
    assert route_bad["category"] == CommentIntentCategory.COMPLAINT_OR_AFTER_SALES.value
    assert route_bad["is_locked_to_human"] is True
    assert route_bad["alert_triggered"] is True

    # 3. External comments -> Read-only lead mining, no auto commenting
    res_ext = client.post(
        "/api/v1/social/comments/route",
        json=CommentRouteRequest(
            account_id=acc.account_id,
            comment_id="c_3",
            source_author="passerby",
            raw_text="请问谁知道这个牌子的音质怎么样？",
            is_own_post=False,
        ).model_dump(),
    )
    assert res_ext.status_code == 200
    route_ext = res_ext.json()
    assert route_ext["category"] == CommentIntentCategory.EXTERNAL_LEAD_MINING.value
    assert route_ext["is_locked_to_human"] is True
    assert route_ext["recommended_reply"] is None


def test_weekly_review_generation_and_writeback(test_app):
    _, services, client = test_app

    acc = services.registry.create_account(
        SocialAccountCreateRequest(
            platform=SocialPlatform.XIAOHONGSHU,
            account_alias="test_review_flow",
            handle="test_review_flow",
            display_name="复盘测试号",
        )
    )

    # 1. Generate weekly review report
    res_gen = client.post(f"/api/v1/social/accounts/{acc.account_id}/weekly-review/generate")
    assert res_gen.status_code == 200
    report = res_gen.json()
    assert report["report_id"] is not None
    assert report["metrics"]["leads_collected_count"] >= 10
    assert len(report["suggested_constitution_edits"]) >= 1

    report_id = report["report_id"]

    # 2. Apply weekly review feedback (one-click writeback to Constitution & Wiki Insights)
    res_apply = client.post(
        "/api/v1/social/weekly-review/apply",
        json=WeeklyReviewApplyRequest(
            report_id=report_id,
            apply_forbidden_words=["天花板级"],
            apply_ai_hallmarks=["众所周知"],
            operator_name="lead_operator",
        ).model_dump(),
    )
    assert res_apply.status_code == 200
    assert res_apply.json()["success"] is True

    # 3. Verify AccountConstitution updated
    const = services.constitutions.load_or_create(acc.account_id)
    assert "天花板级" in const.custom_banned_words
    assert "众所周知" in const.custom_banned_words

    # 4. Verify wiki insights created
    insights = services.wiki.list_documents(acc.account_id)
    insight_titles = [i.title for i in insights]
    assert any("周度策略复盘" in t for t in insight_titles)
