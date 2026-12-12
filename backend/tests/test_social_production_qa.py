"""Unit and integration tests for Phase E: LLM Wiki, Mem0 Hub, Card Renderer, QA Gatekeeper & Creation."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.social_ops import SocialOpsServices, social_ops_router
from app.schemas.social_ops import (
    CardRenderRequest,
    CardRenderTheme,
    CreateDraftsRequest,
    CreationDraftStatus,
    QACheckRequest,
    SocialAccountCreateRequest,
    SocialPlatform,
    WikiDocSaveRequest,
    WikiDocumentType,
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


def test_wiki_fts5_and_isolation(test_app):
    _, services, client = test_app

    # Create account
    acc = services.registry.create_account(
        SocialAccountCreateRequest(
            platform=SocialPlatform.XIAOHONGSHU,
            account_alias="test_xhs_wiki",
            handle="test_xhs_wiki",
            display_name="测试小红书",
        )
    )

    # 1. Agent attempts to mutate facts -> Forbidden
    with pytest.raises(PermissionError):
        services.wiki.save_document(
            acc.account_id,
            WikiDocSaveRequest(
                doc_type=WikiDocumentType.FACT,
                filename="price_list.md",
                title="产品定价表",
                content="旗舰版 ¥2999，严禁虚报！",
            ),
            is_operator_human=False,
        )

    # 2. Human operator saves facts -> Success
    fact_doc = services.wiki.save_document(
        acc.account_id,
        WikiDocSaveRequest(
            doc_type=WikiDocumentType.FACT,
            filename="price_list.md",
            title="产品官方定价清单",
            tags=["产品", "价格"],
            content="旗舰版官方售价 ¥2999，一年免费包换，七天无理由退货。关联 [[用户常见售后答疑]]",
        ),
        is_operator_human=True,
    )
    assert fact_doc.read_only is True
    assert "用户常见售后答疑" in fact_doc.linked_docs

    # 3. Agent writes insight -> Success
    insight_doc = services.wiki.save_document(
        acc.account_id,
        WikiDocSaveRequest(
            doc_type=WikiDocumentType.INSIGHT,
            filename="viral_hooks.md",
            title="小红书高赞爆款结构拆解",
            tags=["爆款", "结构"],
            content="前3秒黄金Hook：避坑+数字对比，正文拆解三个干货步骤，尾部引导点赞。参考 [[产品官方定价清单]]",
        ),
        is_operator_human=False,
    )
    assert insight_doc.read_only is False

    # 4. FTS5 Search
    hits = services.wiki.search(acc.account_id, "官方售价 定价")
    assert len(hits) >= 1
    assert "产品官方定价清单" in [h.title for h in hits]

    # 5. List documents via REST API
    res = client.get(f"/api/v1/social/accounts/{acc.account_id}/wiki/docs")
    assert res.status_code == 200
    docs = res.json()
    assert len(docs) == 2


def test_mem0_memory_hub_and_preferences(test_app):
    _, services, client = test_app

    acc = services.registry.create_account(
        SocialAccountCreateRequest(
            platform=SocialPlatform.XIANYU,
            account_alias="test_xianyu_mem",
            handle="test_xianyu_mem",
            display_name="测试闲鱼卖家",
        )
    )

    # Add memories
    mem1 = services.memory_hub.add_memory(
        account_id=acc.account_id,
        subject_id="operator_pref",
        content="运营者偏好：文案尽量短句，禁止使用多重感叹号，重点说明配件齐全",
        metadata={"category": "preference"},
    )
    assert mem1["memory_id"] is not None

    services.memory_hub.add_memory(
        account_id=acc.account_id,
        subject_id="buyer_user_888",
        content="买家询问过是否能发顺丰特快，接受2800包邮",
        metadata={"category": "buyer_context"},
    )

    # Search memory
    hits = services.memory_hub.search_memories(acc.account_id, "顺丰 包邮")
    assert len(hits) >= 1
    assert hits[0]["subject_id"] == "buyer_user_888"

    # API test
    res = client.get(f"/api/v1/social/accounts/{acc.account_id}/memories")
    assert res.status_code == 200
    assert len(res.json()) == 2


def test_card_renderer_and_qa_gatekeeper(test_app):
    _, services, client = test_app

    acc = services.registry.create_account(
        SocialAccountCreateRequest(
            platform=SocialPlatform.XIAOHONGSHU,
            account_alias="test_xhs_qa",
            handle="test_xhs_qa",
            display_name="测试质检小红书",
        )
    )

    # 1. Card renderer
    card_res = services.cards.render_card(
        CardRenderRequest(
            account_id=acc.account_id,
            title="小红书爆款避坑指南",
            subtitle="手把手教你少踩雷",
            bullet_points=["要点一：明确使用刚需", "要点二：核对售后质保", "要点三：拒绝参数绑架"],
            theme=CardRenderTheme.WARM_LIFESTYLE,
        )
    )
    assert card_res.card_id is not None
    assert Path(card_res.full_path).is_file()
    assert "小红书爆款避坑指南" in card_res.html_content

    # 2. QA Check: Fail with AI cliches and extreme words
    bad_qa = services.qa.audit_content(
        QACheckRequest(
            account_id=acc.account_id,
            title="这是全网首发的顶级神器！",
            body_text="作为一名自媒体博主，综上所述，毫无疑问这绝对是全网最好的东西，毋庸置疑！",
            tags=["#推荐"],
            platform=SocialPlatform.XIAOHONGSHU,
        )
    )
    assert bad_qa.passed is False
    assert len(bad_qa.forbidden_words_found) >= 1  # 命中 "全网首发" 等
    assert len(bad_qa.ai_cliches_found) >= 1  # 命中 "作为一名", "综上所述" 等
    assert bad_qa.suggested_rewrite_text is not None

    # 3. QA Check: Pass clean text
    clean_qa = services.qa.audit_content(
        QACheckRequest(
            account_id=acc.account_id,
            title="自用三个月真实测评：关于选购的3个真心话",
            body_text="最近很多朋友问这款设备到底值不值得入手✨ 今天花了点时间整理了一份真实使用笔记，从做工、手感到日常续航一一拆解，希望对纠结中的你有帮助！",
            tags=["#数码", "#真实测评", "#实用干货"],
            platform=SocialPlatform.XIAOHONGSHU,
        )
    )
    assert clean_qa.passed is True
    assert clean_qa.total_score >= 7.5


def test_content_creator_draft_flow(test_app):
    _, services, client = test_app

    acc = services.registry.create_account(
        SocialAccountCreateRequest(
            platform=SocialPlatform.XIAOHONGSHU,
            account_alias="test_creator_flow",
            handle="test_creator_flow",
            display_name="创作者小红书",
        )
    )

    # Create draft variants
    req = CreateDraftsRequest(
        account_id=acc.account_id,
        topic_title="无线投屏器选购",
        variant_count=2,
        generate_cards=True,
    )
    res = client.post(
        f"/api/v1/social/accounts/{acc.account_id}/drafts/create",
        json=req.model_dump(),
    )
    assert res.status_code == 200
    variants = res.json()
    assert len(variants) == 2
    assert variants[0]["rendered_cards"] is not None
    assert len(variants[0]["rendered_cards"]) >= 1

    variant_id = variants[0]["variant_id"]

    # Update draft status
    update_res = client.put(
        f"/api/v1/social/accounts/{acc.account_id}/drafts/{variant_id}/status?status=ready_for_publish&edited_text=运营者人工精修后的文案正文✨",
    )
    assert update_res.status_code == 200
    updated = update_res.json()
    assert updated["status"] == CreationDraftStatus.OPERATOR_EDITED.value
    assert "运营者人工精修" in updated["body_text"]


def test_external_llm_wiki_integration(test_app, tmp_path: Path):
    _, services, client = test_app

    # Create dummy external project dir with a markdown file
    ext_proj_dir = tmp_path / "mock_llm_wiki_project"
    ext_proj_dir.mkdir(parents=True, exist_ok=True)
    doc_file = ext_proj_dir / "external_spec.md"
    doc_file.write_text("# 外部规格书\n\n这是来自 nashsu/llm_wiki 的规格说明。\n", encoding="utf-8")

    # Update config via client API
    cfg_res = client.put(
        "/api/v1/social/wiki/external/config",
        json={
            "enabled": True,
            "base_url": "http://127.0.0.1:19828",
            "api_token": "fda88slBYVd8uHxJ94HLLH12psrLu1TwI9GR1y2Gk6A",
            "project_id": "test_pid",
        },
    )
    assert cfg_res.status_code == 200
    data = cfg_res.json()
    assert data["config"]["enabled"] is True
    assert data["config"]["has_token"] is True

    # Manually configure mock project root in client for path resolution
    services.external_wiki._cached_project_root = ext_proj_dir

    # 1. Path traversal protection
    with pytest.raises(PermissionError):
        services.external_wiki.get_document("external:../../sensitive.txt")

    # 2. Reading a valid external doc
    detail = services.external_wiki.get_document("external:external_spec.md")
    assert detail.read_only is True
    assert "外部规格书" in detail.content
    assert detail.doc_type == WikiDocumentType.FACT

    # 3. Reading through wiki engine
    acc = services.registry.create_account(
        SocialAccountCreateRequest(
            platform=SocialPlatform.XIAOHONGSHU,
            account_alias="test_ext_wiki_acc",
            handle="test_ext_wiki_acc",
            display_name="外部Wiki账号",
        )
    )
    wiki_doc = services.wiki.get_document(acc.account_id, "external:external_spec.md")
    assert wiki_doc.title == "external_spec"
    assert "外部规格书" in wiki_doc.content
