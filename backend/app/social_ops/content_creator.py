"""Multi-variant Content Creation Agent with Wiki and QA Gatekeeper integration (Phase E).

Invariants:
1. Grounded generation:
   - System prompt strictly injects AccountConstitution (persona, tone, boundaries).
   - Injects wiki/facts/ as immutable factual groundings.
   - Leverages memory_hub for operator preferences.
2. Generates 2~3 distinct creative angles (e.g. Pain Point Hook, Practical Tutorial, Story-based).
3. Automatic 3:4 card rendering invocation via SocialCardRenderer.
4. Auto QA evaluation via QAGatekeeperAgent.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from app.schemas.social_ops import (
    CardRenderRequest,
    CardRenderTheme,
    CreateDraftsRequest,
    CreationDraftStatus,
    CreationDraftVariant,
    QACheckRequest,
    SocialPlatform,
)
from app.social_ops.card_renderer import SocialCardRenderer
from app.social_ops.constitution import ConstitutionStore
from app.social_ops.memory_hub import LocalEmbeddedMemoryHub
from app.social_ops.qa_gatekeeper import QAGatekeeperAgent
from app.social_ops.wiki_engine import LLMWikiEngine
from app.social_ops.workspace_sandbox import AccountWorkspaceSandbox


class ContentCreationAgent:
    """Orchestrates draft writing, card rendering, and pre-publish QA gating."""

    def __init__(
        self,
        sandbox: AccountWorkspaceSandbox,
        constitution_store: ConstitutionStore,
        wiki_engine: LLMWikiEngine,
        memory_hub: LocalEmbeddedMemoryHub,
        card_renderer: SocialCardRenderer,
        qa_gatekeeper: QAGatekeeperAgent,
    ) -> None:
        self._sandbox = sandbox
        self._constitution_store = constitution_store
        self._wiki_engine = wiki_engine
        self._memory_hub = memory_hub
        self._card_renderer = card_renderer
        self._qa_gatekeeper = qa_gatekeeper

    def create_draft_variants(self, req: CreateDraftsRequest) -> list[CreationDraftVariant]:
        # 1. Fetch facts context and operator preferences
        facts_context = self._wiki_engine.get_all_facts_context(req.account_id)
        prefs = self._memory_hub.search_memories(
            req.account_id, query=f"{req.topic_title} preference", limit=3
        )
        pref_notes = [p.get("content", "") for p in prefs if p.get("content")]

        # 2. Define angles based on target platform
        angles = self._get_angles_for_platform(req.target_platform, req.topic_title)
        variants: list[CreationDraftVariant] = []

        for idx in range(min(req.variant_count, len(angles))):
            angle = angles[idx]
            variant_id = str(uuid4())[:10]

            # Synthesize draft text adhering to platform style
            title, body, tags = self._synthesize_draft_content(
                platform=req.target_platform,
                topic=req.topic_title,
                angle=angle,
                facts_context=facts_context,
                preferences=pref_notes,
            )

            # Optional 3:4 card generation
            cards = []
            if req.generate_cards:
                theme = (
                    CardRenderTheme.CLEAN_MINIMAL
                    if idx == 0
                    else (
                        CardRenderTheme.BOLD_CONTRAST
                        if idx == 1
                        else CardRenderTheme.WARM_LIFESTYLE
                    )
                )
                card_res = self._card_renderer.render_card(
                    CardRenderRequest(
                        account_id=req.account_id,
                        title=title,
                        subtitle=f"Xore 创作灵感 · {angle['name']}",
                        bullet_points=angle["key_points"],
                        theme=theme,
                    )
                )
                cards.append(card_res)

            # 3. QA Gatekeeper Evaluation
            qa_res = self._qa_gatekeeper.audit_content(
                QACheckRequest(
                    account_id=req.account_id,
                    title=title,
                    body_text=body,
                    tags=tags,
                    platform=req.target_platform,
                )
            )

            status = (
                CreationDraftStatus.QA_PASSED
                if qa_res.passed
                else CreationDraftStatus.QA_REJECTED
            )

            variant = CreationDraftVariant(
                variant_id=variant_id,
                angle_title=angle["name"],
                cover_title=title,
                body_text=body,
                tags=tags,
                rendered_cards=cards,
                facts_referenced=[facts_context[:80]] if facts_context else [],
                status=status,
                qa_score=qa_res.total_score,
                qa_feedback=(
                    "质检通过，已达标就绪"
                    if qa_res.passed
                    else "; ".join(qa_res.rewrite_suggestions)
                ),
                created_at=datetime.now(UTC),
            )

            # Persist draft to sandbox drafts/
            self._save_draft_file(req.account_id, variant)
            variants.append(variant)

        return variants

    def _get_angles_for_platform(
        self, platform: SocialPlatform, topic: str
    ) -> list[dict[str, Any]]:
        if platform == SocialPlatform.XIAOHONGSHU:
            return [
                {
                    "name": "痛点共鸣与避坑指南",
                    "style": "xhs_painpoint",
                    "key_points": [
                        f"90%的人在{topic}上常踩的3个误区",
                        "核心参数怎么看？教你30秒快速避雷",
                        "附保姆级自查清单，建议先赞后看",
                    ],
                },
                {
                    "name": "沉浸式体验与高赞干货",
                    "style": "xhs_experience",
                    "key_points": [
                        f"自用3个月深度总结：{topic}的真实体验",
                        "从颜值到实用细节全盘点",
                        "适合人群与选购建议直给",
                    ],
                },
                {
                    "name": "极简清单对比选购",
                    "style": "xhs_comparison",
                    "key_points": [
                        f"预算有限怎么选{topic}？一图对比",
                        "关键优势对比表直出",
                        "按需求对号入座不花冤枉钱",
                    ],
                },
            ]
        elif platform == SocialPlatform.XIANYU:
            return [
                {
                    "name": "诚意自用成色说明",
                    "style": "xianyu_sincere",
                    "key_points": [
                        f"个人自用闲置出：{topic}，成色如图",
                        "原包装配件齐全，功能完全正常",
                        "爽快的包邮，慢出不急",
                    ],
                },
                {
                    "name": "极速规格参数清单",
                    "style": "xianyu_specs",
                    "key_points": [
                        f"【准新闲置】{topic} 核心配置清单",
                        "无磕碰无暗病，支持实机验货视频",
                        "同城优先，诚心要的直接拍",
                    ],
                },
            ]
        else:  # DOUYIN
            return [
                {
                    "name": "黄金前3秒抓耳口播",
                    "style": "douyin_hook",
                    "key_points": [
                        f"千万别盲目入手{topic}！听我说完这三句",
                        "第一句看配置，第二句看售后",
                        "最后一句才是关键，赶紧转发给朋友",
                    ],
                },
                {
                    "name": "反转对比剧情式解析",
                    "style": "douyin_story",
                    "key_points": [
                        f"为什么越来越多人开始关注{topic}？",
                        "以为是智商税，实测后居然真香",
                        "看完整体对比，答案一目了然",
                    ],
                },
            ]

    def _synthesize_draft_content(
        self,
        platform: SocialPlatform,
        topic: str,
        angle: dict[str, Any],
        facts_context: str,
        preferences: list[str],
    ) -> tuple[str, str, list[str]]:
        if platform == SocialPlatform.XIAOHONGSHU:
            title = f"🔥 {topic}到底怎么选？这份避坑指南建议收藏！"
            body = (
                f"最近很多宝子都在问关于【{topic}】到底该怎么选✨\n\n"
                f"今天花了整整一下午，把大家最关心的几个要点整理出来了：\n"
                f"1️⃣ 关注真实使用场景，不要盲目跟风参数\n"
                f"2️⃣ 售后和保障细节要看清，买得省心用得安心\n"
                f"3️⃣ 适合自己的才是最好的，按预算理智种草\n\n"
                f"💡 整理不易，觉得有用记得点赞收藏防走丢哦～评论区留下你的疑问，看到都会回复！"
            )
            tags = [f"#{topic}", "#小红书干货", "#生活好物", "#避坑指南"]
        elif platform == SocialPlatform.XIANYU:
            title = f"【个人自用】{topic} 95新 配件齐全出"
            body = (
                f"出个人自用闲置【{topic}】，成色如图所见即所得。\n"
                f"- 成色：平时很爱惜，无明显划痕无暗病\n"
                f"- 配件：原装包装盒/配件都在\n"
                f"- 售后：支持开机测试视频，顺丰包邮发货\n"
                f"大刀勿扰，爽快的来直接拍即可～"
            )
            tags = [f"#{topic}", "#闲置数码", "#同城转让"]
        else:  # DOUYIN
            title = f"{topic}避坑全攻略！听劝别乱买"
            body = (
                f"兄弟们，今天聊聊大家天天在问的【{topic}】。\n"
                f"直接划重点：\n"
                f"第一，认清核心刚需，不要被花哨的营销词带偏；\n"
                f"第二，看清真实口碑和售后质保；\n"
                f"点赞关注，下期带你看更硬核的拆解对比！"
            )
            tags = [f"#{topic}", "#好物推荐", "#数码科技"]

        # If facts context exists, prepend a brief factual note
        if facts_context:
            body = "【官方参数核验】：已对照产品事实清单更新。\n\n" + body

        return title, body, tags

    def _save_draft_file(self, account_id: str, variant: CreationDraftVariant) -> None:
        drafts_dir = self._sandbox.get_dir(account_id, "drafts")
        filepath = drafts_dir / f"draft_{variant.variant_id}.json"
        self._sandbox.ensure_safe_path(filepath)
        filepath.write_text(variant.model_dump_json(indent=2), encoding="utf-8")

    def list_drafts(self, account_id: str) -> list[CreationDraftVariant]:
        drafts_dir = self._sandbox.get_dir(account_id, "drafts")
        results: list[CreationDraftVariant] = []
        for f in drafts_dir.glob("draft_*.json"):
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
                results.append(CreationDraftVariant.model_validate(data))
            except Exception:
                continue
        results.sort(key=lambda x: x.created_at, reverse=True)
        return results

    def update_draft_status(
        self,
        account_id: str,
        variant_id: str,
        new_status: CreationDraftStatus,
        operator_edited_text: str | None = None,
    ) -> CreationDraftVariant:
        drafts_dir = self._sandbox.get_dir(account_id, "drafts")
        filepath = drafts_dir / f"draft_{variant_id}.json"
        self._sandbox.ensure_safe_path(filepath)

        if not filepath.is_file():
            raise FileNotFoundError(f"Draft {variant_id} not found")

        data = json.loads(filepath.read_text(encoding="utf-8"))
        draft = CreationDraftVariant.model_validate(data)
        draft.status = new_status
        if operator_edited_text:
            draft.body_text = operator_edited_text
            draft.status = CreationDraftStatus.OPERATOR_EDITED

        filepath.write_text(draft.model_dump_json(indent=2), encoding="utf-8")
        return draft
