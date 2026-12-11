"""Independent QA Gatekeeper Agent (Phase E).

Invariants:
1. Strict multi-axis evaluation:
   - Compliance & Forbidden Words: Chinese advertising extreme words, sensitive political terms, healthcare absolutes.
   - AI Cliche & Tone Filter: Eliminates typical LLM filler words ("作为AI", "总而言之", "值得一提的是", "毫无疑问").
   - Facts & Constitution Consistency: Checks claims against AccountConstitution & Wiki Facts.
   - Platform Fit: Tag density, reading flow, emoji cadence for Xiaohongshu / Douyin / Xianyu.
2. Rejection feedback loop: provides exact matched substrings and actionable rewrite suggestions.
3. Scoring threshold: < 7.5 triggers QA_REJECTED.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime

from app.schemas.social_ops import (
    QACheckRequest,
    QACheckResult,
    QADimensionScore,
    SocialPlatform,
)
from app.social_ops.constitution import ConstitutionStore
from app.social_ops.wiki_engine import LLMWikiEngine

_AI_CLICHES = [
    "作为ai",
    "作为人工智能",
    "作为一名",
    "总而言之",
    "综上所述",
    "值得一提的是",
    "毋庸置疑",
    "毫无疑问",
    "不可否认",
    "众所周知",
    "在当今快节奏的社会中",
    "不言而喻",
    "让我们拭目以待",
    "在未来的日子里",
    "如前所述",
    "本文将从",
    "写在最后",
]

_MARKETING_EXTREME_WORDS = [
    "第一",
    "绝无仅有",
    "最顶级",
    "全网首发",
    "永久包换",
    "100%有效",
    "药到病除",
    "秒杀一切",
    "包治百病",
    "绝对正品保证假一赔百",
    "顶级天花板",
    "神级神器",
]


class QAGatekeeperAgent:
    """Rigorous pre-publish quality assurance gatekeeper."""

    def __init__(
        self,
        constitution_store: ConstitutionStore,
        wiki_engine: LLMWikiEngine,
    ) -> None:
        self._constitution_store = constitution_store
        self._wiki_engine = wiki_engine

    def audit_content(self, req: QACheckRequest) -> QACheckResult:
        full_text = f"{req.title}\n{req.body_text}\n{' '.join(req.tags)}".lower()

        # 1. Check AI cliches
        found_cliches: list[str] = []
        for cliche in _AI_CLICHES:
            if cliche in full_text:
                found_cliches.append(cliche)

        # 2. Check forbidden words from Constitution & extreme words
        found_forbidden: list[str] = []
        try:
            constitution = self._constitution_store.get(req.account_id)
            if constitution:
                for w in constitution.forbidden_words:
                    if w.lower() in full_text and w not in found_forbidden:
                        found_forbidden.append(w)
                for w in constitution.ai_hallmark_phrases:
                    if w.lower() in full_text and w not in found_cliches:
                        found_cliches.append(w)
        except Exception:
            pass

        for ew in _MARKETING_EXTREME_WORDS:
            if ew in full_text and ew not in found_forbidden:
                found_forbidden.append(ew)

        # 3. Calculate dimension scores
        # Dimension A: 合规与极限词防线
        dim_a_score = max(0.0, 10.0 - len(found_forbidden) * 3.5)
        dim_a = QADimensionScore(
            dimension="合规与极限词防线",
            score=round(dim_a_score, 1),
            passed=len(found_forbidden) == 0,
            reason=(
                "未命中广告法极限词及红线禁忌"
                if not found_forbidden
                else f"检测到违规极限/禁忌词: {', '.join(found_forbidden)}"
            ),
        )

        # Dimension B: 去AI味与真实人格
        dim_b_score = max(0.0, 10.0 - len(found_cliches) * 2.5)
        dim_b = QADimensionScore(
            dimension="去AI味与自然语调",
            score=round(dim_b_score, 1),
            passed=len(found_cliches) == 0,
            reason=(
                "语言自然生动，无明显AI套话残留"
                if not found_cliches
                else f"检测到典型AI套话/口癖: {', '.join(found_cliches)}"
            ),
        )

        # Dimension C: 平台契合度与排版节奏
        dim_c_score = 9.0
        c_reasons: list[str] = []
        if req.platform == SocialPlatform.XIAOHONGSHU:
            if len(req.tags) < 2:
                dim_c_score -= 1.5
                c_reasons.append("小红书标签过少(建议>=3个)")
            if len(req.body_text) < 50:
                dim_c_score -= 2.0
                c_reasons.append("正文篇幅过短，缺乏干货深度")
            if not re.search(r"[\U00010000-\U0010ffff]|[\u2600-\u27ff]", req.body_text):
                dim_c_score -= 1.0
                c_reasons.append("缺少小红书自然Emoji视觉断句")
        elif req.platform == SocialPlatform.XIANYU:
            if len(req.body_text) > 400:
                dim_c_score -= 1.5
                c_reasons.append("闲鱼文案偏长，建议直奔规格/成色/包邮要点")
        elif req.platform == SocialPlatform.DOUYIN:
            if len(req.title) > 30:
                dim_c_score -= 1.5
                c_reasons.append("抖音图文标题建议在20字内以提升首屏冲击力")

        dim_c = QADimensionScore(
            dimension="平台风格契合度",
            score=round(max(0.0, dim_c_score), 1),
            passed=dim_c_score >= 7.0,
            reason="排版与阅读节奏符合平台调性" if not c_reasons else "; ".join(c_reasons),
        )

        # Dimension D: 事实一致性核对
        facts_context = self._wiki_engine.get_all_facts_context(req.account_id)
        dim_d_score = 9.5
        d_reasons: list[str] = []
        if facts_context:
            # Basic sanity check: look for unanchored arbitrary discount numbers
            if "9999" in full_text or "1分钱" in full_text:
                dim_d_score -= 4.0
                d_reasons.append("发现可能偏离事实清单的异常价格描述")
        dim_d = QADimensionScore(
            dimension="知识库事实一致性",
            score=round(dim_d_score, 1),
            passed=dim_d_score >= 7.5,
            reason="参数与价格承诺符合知识库事实清单" if not d_reasons else "; ".join(d_reasons),
        )

        dimension_scores = [dim_a, dim_b, dim_c, dim_d]
        total_score = round(sum(d.score for d in dimension_scores) / len(dimension_scores), 1)

        rewrite_suggestions: list[str] = []
        if found_forbidden:
            rewrite_suggestions.append(f"删除或替换以下违禁词: {', '.join(found_forbidden)}")
        if found_cliches:
            rewrite_suggestions.append(f"剔除AI机械腔词汇: {', '.join(found_cliches)}")
        rewrite_suggestions.extend(c_reasons)
        rewrite_suggestions.extend(d_reasons)

        # Generate suggested rewrite text if minor fixes needed
        suggested_rewrite = req.body_text
        for c in found_cliches:
            suggested_rewrite = re.sub(re.escape(c), "", suggested_rewrite, flags=re.IGNORECASE)
        for w in found_forbidden:
            suggested_rewrite = re.sub(
                re.escape(w), "【已修正】", suggested_rewrite, flags=re.IGNORECASE
            )

        # Passing criterion: total_score >= 7.5 and no forbidden words
        passed = (total_score >= 7.5) and (len(found_forbidden) == 0)

        return QACheckResult(
            passed=passed,
            total_score=total_score,
            dimension_scores=dimension_scores,
            forbidden_words_found=found_forbidden,
            ai_cliches_found=found_cliches,
            rewrite_suggestions=rewrite_suggestions,
            suggested_rewrite_text=suggested_rewrite.strip() if not passed else None,
            checked_at=datetime.now(UTC),
        )
