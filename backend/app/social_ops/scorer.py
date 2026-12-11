"""4-Dimensional Topic Scorer & Constitution Reverse-Veto Engine (Phase D / D3).

Evaluates candidate signals against Layer 1 AccountConstitution across 4 dimensions:
1. `persona_fit` (30%): alignment with ElizaOS character bio, lore, topics, and niche;
2. `controversy_safety` (25%): social controversy, political sensitivity, and platform safety;
3. `timeliness` (20%): trending window, freshness, and hotness;
4. `commercial_relevance` (25%): buyer inquiry, conversion potential, and pain-point relevance.

Enforces Reverse Veto:
Any match against constitution `absolute_taboos`, `competitor_blacklist`, or high-risk
controversy keywords triggers a hard veto (`hard_vetoed = True`, `total_score <= 3.5`),
immediately dropping the signal below the `>= 7.0` morning gate threshold.
"""

from __future__ import annotations

import re

from app.schemas.social_ops import (
    AccountConstitution,
    CandidateSignal,
    ScoreDimensions,
    SignalDecisionStatus,
    SocialPlatform,
    TopicScoreCard,
)

_CONTROVERSIAL_RISK_WORDS: tuple[str, ...] = (
    "涉政",
    "维权",
    "游行",
    "谣言",
    "诈骗",
    "引战",
    "对骂",
    "丑闻",
    "暴雷",
    "黑幕",
    "偷拍",
    "翻车事故",
    "违法",
)

_MILD_CONTROVERSY_WORDS: tuple[str, ...] = (
    "避坑",
    "踩雷",
    "被坑惨",
    "翻车",
    "曝光",
    "槽点",
    "退货",
)

_PURCHASE_INTENT_HINTS: tuple[str, ...] = (
    "求推荐",
    "怎么选",
    "对比",
    "评测",
    "值得买吗",
    "体验",
    "多少钱",
    "求链接",
    "好用吗",
    "开箱",
    "保姆级",
    "手把手",
    "干货",
    "指南",
)

_TIMELINESS_HINTS: tuple[str, ...] = (
    "最新",
    "今日",
    "刚刚",
    "官宣",
    "重磅",
    "首发",
    "2026",
    "新版",
    "升级",
    "发布会",
)


class ScorerAgent:
    """Evaluates candidate topic signals against Layer 1 AccountConstitution."""

    def __init__(
        self,
        constitution: AccountConstitution,
        default_threshold: float = 7.0,
    ) -> None:
        self._constitution = constitution
        self._default_threshold = default_threshold

    @property
    def constitution(self) -> AccountConstitution:
        return self._constitution

    def evaluate_signal(
        self,
        signal: CandidateSignal,
        threshold: float | None = None,
    ) -> TopicScoreCard:
        """Run 4D scoring + hard taboo reverse veto check on a single CandidateSignal."""
        thresh = threshold if threshold is not None else self._default_threshold
        title = signal.title.strip()
        summary = signal.summary.strip()
        combined_text = f"{title} {summary} {' '.join(signal.hashtags)}"
        combined_lower = combined_text.lower()

        # 1. Reverse Veto Checks (Hard Taboo, Competitor Blacklist, Dangerous Controversy)
        hard_vetoed = False
        veto_reason = ""

        # Check absolute taboos
        for taboo in self._constitution.absolute_taboos:
            if not taboo.strip():
                continue
            # Match either exact keyword in taboo or full taboo phrase
            taboo_clean = re.sub(r"^[不严禁严禁勿切勿]+", "", taboo.strip()).strip()
            if taboo_clean and len(taboo_clean) >= 2 and taboo_clean.lower() in combined_lower:
                hard_vetoed = True
                veto_reason = f"触犯账号宪法绝对禁忌：「{taboo}」"
                break

        # Check competitor blacklist
        if not hard_vetoed:
            for competitor in self._constitution.competitor_blacklist:
                if competitor.strip() and competitor.strip().lower() in combined_lower:
                    hard_vetoed = True
                    veto_reason = f"命中竞品黑名单：「{competitor.strip()}」"
                    break

        # Check dangerous controversy words
        if not hard_vetoed:
            for risk_word in _CONTROVERSIAL_RISK_WORDS:
                if risk_word in combined_text:
                    hard_vetoed = True
                    veto_reason = f"命中高危争议/违规特征词：「{risk_word}」"
                    break

        # 2. Persona Fit Dimension (0 ~ 10, Weight 30%)
        char = self._constitution.character
        persona_score = 5.0
        matched_topics: list[str] = []

        for topic in char.topics:
            if topic.strip() and topic.strip().lower() in combined_lower:
                persona_score += 1.5
                matched_topics.append(topic.strip())

        for adj in char.adjectives:
            if adj.strip() and adj.strip().lower() in combined_lower:
                persona_score += 0.8

        if signal.hashtags:
            for tag in signal.hashtags:
                if any(tag.lower() in t.lower() for t in char.topics):
                    persona_score += 1.0

        persona_score = min(10.0, max(1.0, persona_score))

        # 3. Controversy & Platform Safety Dimension (0 ~ 10, Weight 25%)
        if hard_vetoed:
            controversy_score = 1.0
        else:
            controversy_score = 9.2
            for mild in _MILD_CONTROVERSY_WORDS:
                if mild in combined_text:
                    controversy_score -= 1.2
            controversy_score = min(10.0, max(2.0, controversy_score))

        # 4. Timeliness Dimension (0 ~ 10, Weight 20%)
        if signal.source_type == "hot_rank":
            timeliness_score = 9.2
        elif signal.source_type == "device_screen_readonly":
            timeliness_score = 8.5
        elif signal.source_type == "rss_feed":
            timeliness_score = 8.0
        else:
            timeliness_score = 7.0

        for time_hint in _TIMELINESS_HINTS:
            if time_hint in combined_text:
                timeliness_score += 0.5

        timeliness_score = min(10.0, max(1.0, timeliness_score))

        # 5. Commercial Relevance & Buyer Intent Dimension (0 ~ 10, Weight 25%)
        commercial_score = 5.2
        for hint in _PURCHASE_INTENT_HINTS:
            if hint in combined_text:
                commercial_score += 1.2

        if signal.pain_points:
            commercial_score += min(2.5, len(signal.pain_points) * 0.8)

        # Engagement metrics boost
        likes = signal.metrics_preview.get("likes", 0)
        collects = signal.metrics_preview.get("collects", 0)
        comments = signal.metrics_preview.get("comments", 0)
        total_eng = likes + collects * 2 + comments * 3
        if total_eng > 5000:
            commercial_score += 1.5
        elif total_eng > 1000:
            commercial_score += 0.8

        commercial_score = min(10.0, max(1.0, commercial_score))

        # 6. Total Weighted Calculation & Final Decision
        raw_total = (
            persona_score * 0.30
            + controversy_score * 0.25
            + timeliness_score * 0.20
            + commercial_score * 0.25
        )
        total_score = round(raw_total, 2)

        if hard_vetoed:
            total_score = min(total_score, 3.2)
            passed = False
            verdict = veto_reason
        else:
            passed = total_score >= thresh
            if passed:
                topic_str = (
                    f"（匹配赛道: {', '.join(matched_topics[:2])}）" if matched_topics else ""
                )
                verdict = (
                    f"评分 {total_score} ≥ {thresh}，符合人设调性与获客预期"
                    f"{topic_str}，建议放行。"
                )
            else:
                reasons: list[str] = []
                if persona_score < 6.0:
                    reasons.append(f"人设偏离({persona_score:.1f})")
                if commercial_score < 6.0:
                    reasons.append(f"转化相关性不足({commercial_score:.1f})")
                if not reasons:
                    reasons.append(f"总分未达标({total_score:.1f} < {thresh})")
                verdict = f"否决：{'、'.join(reasons)}，丢弃不予推向放行闸门。"

        # 7. Generate Suggested Creation Angles
        suggested_angles: list[str] = []
        if passed:
            niche = getattr(signal, "platform", SocialPlatform.XIAOHONGSHU)
            if niche == SocialPlatform.XIANYU:
                suggested_angles = [
                    f"围绕「{title[:20]}」拆解真实成色与痛点，突出质检保障与真实细节",
                    "以「诚心出闲置/同好交流」语气切入，吸引评论区直接私信或咨询成色",
                ]
            else:
                suggested_angles = [
                    f"从「真实体验/避坑清单」角度切入，第一视角解读《{title[:22]}》",
                    "结合人设特色提炼 3 个关键选购/使用要点，并在文末设互动钩子促评论",
                ]

        dimensions = ScoreDimensions(
            persona_fit=round(persona_score, 1),
            controversy_safety=round(controversy_score, 1),
            timeliness=round(timeliness_score, 1),
            commercial_relevance=round(commercial_score, 1),
        )

        return TopicScoreCard(
            dimensions=dimensions,
            total_score=total_score,
            threshold=thresh,
            passed=passed,
            hard_vetoed=hard_vetoed,
            verdict_reason=verdict,
            suggested_angles=suggested_angles,
            scorer_engine="deterministic_constitution_v1",
        )

    def evaluate_and_update_signal(
        self,
        signal: CandidateSignal,
        threshold: float | None = None,
    ) -> CandidateSignal:
        """Evaluate signal, set its `score_card` and update `status`."""
        card = self.evaluate_signal(signal, threshold=threshold)
        status = (
            SignalDecisionStatus.QUEUED_FOR_GATE
            if card.passed
            else SignalDecisionStatus.VETOED
        )
        return signal.model_copy(
            update={
                "score_card": card,
                "status": status,
            }
        )
