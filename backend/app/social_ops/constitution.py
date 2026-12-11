"""Layer 1 Account Constitution, ElizaOS Characterfile loader, compliance & rate/quiet guard."""

from __future__ import annotations

import random
import re
from datetime import UTC, datetime
from typing import Any

from app.schemas.social_ops import (
    AccountConstitution,
    ElizaCharacterProfile,
    ElizaMessageTurn,
    ElizaStyleConfig,
    RateLimitAndQuietPolicy,
    SocialPlatform,
)
from app.social_ops.workspace_sandbox import AccountWorkspaceSandbox

_AI_RESIDUE_PATTERNS: tuple[str, ...] = (
    "作为一个AI",
    "作为AI",
    "作为人工智能",
    "语言模型",
    "As an AI",
    "I am an AI",
)

_PLATFORM_BANNED_WORDS: dict[SocialPlatform, tuple[str, ...]] = {
    SocialPlatform.XIAOHONGSHU: (
        "国家级",
        "全网第一",
        "最高级",
        "绝对有效",
        "包治百病",
        "根治",
        "加微",
        "微信号",
        "私信加v",
    ),
    SocialPlatform.DOUYIN: (
        "全网第一",
        "最顶尖",
        "稳赚不赔",
        "100%有效",
        "站外交易",
        "加微信领",
    ),
    SocialPlatform.XIANYU: (
        "微信转账",
        "脱离平台",
        "先款后货",
        "假一赔百无条件退全款",
        "包退一切人为损坏",
    ),
}


def build_default_constitution(
    account_id: str,
    display_name: str,
    platform: SocialPlatform,
    niche: str = "通用赛道",
) -> AccountConstitution:
    character = ElizaCharacterProfile(
        name=display_name,
        bio=[f"专注{niche}真实经验分享与高性价比好物测评的创作者。"],
        lore=["坚持实测说话，拒绝夸大吹嘘，用朋友聊天的口吻讲清楚优缺点。"],
        topics=[niche, "实测避坑", "真实体验"],
        adjectives=["真诚", "接地气", "克制", "有干货"],
        post_examples=[
            f"用了两周才敢来聊这个{niche}细节：优点很明显，但有两个小槽点提前说清。"
        ],
        message_examples=[
            [
                ElizaMessageTurn(user="路人买家", text="这个怎么选不踩坑？"),
                ElizaMessageTurn(
                    user=display_name,
                    text="先看你的核心使用场景和预算，参数我放在置顶清单里了，按需选就行。",
                ),
            ]
        ],
        style=ElizaStyleConfig(
            all=["口语化自然表达", "严禁AI腔与排比感叹号轰炸", "尊重客观事实"],
            post=["开头直击具体场景痛点", "优缺点并列透明"],
            chat=["简短礼貌", "不作超出事实清单的额外售后承诺"],
        ),
    )
    return AccountConstitution(account_id=account_id, version=1, character=character)


def _split_lines_or_list(val: Any) -> list[str]:
    if isinstance(val, list):
        return [str(item).strip() for item in val if str(item).strip()]
    if isinstance(val, str):
        return [line.strip() for line in re.split(r"[\r\n]+", val) if line.strip()]
    return []


def import_character_card_v2(raw_card: dict[str, Any]) -> ElizaCharacterProfile:
    """Imports either SillyTavern Character Card V2 or ElizaOS Characterfile JSON."""
    data = raw_card.get("data") if isinstance(raw_card.get("data"), dict) else raw_card
    assert isinstance(data, dict)

    name = str(data.get("name") or raw_card.get("name") or "未命名人设").strip() or "未命名人设"
    bio = _split_lines_or_list(data.get("bio") or data.get("description"))
    lore = _split_lines_or_list(data.get("lore") or data.get("scenario"))
    topics = _split_lines_or_list(data.get("topics") or data.get("tags"))
    adjectives = _split_lines_or_list(data.get("adjectives") or data.get("personality"))
    post_examples = _split_lines_or_list(
        data.get("post_examples") or data.get("postExamples") or data.get("first_mes")
    )

    raw_msg_examples = data.get("message_examples") or data.get("messageExamples")
    parsed_messages: list[list[ElizaMessageTurn]] = []
    if isinstance(raw_msg_examples, list):
        for thread in raw_msg_examples:
            if isinstance(thread, list):
                turns: list[ElizaMessageTurn] = []
                for turn in thread:
                    if isinstance(turn, dict):
                        user = str(turn.get("user") or turn.get("name") or "user")
                        content = turn.get("content")
                        if isinstance(content, dict):
                            text = str(content.get("text") or "")
                        else:
                            text = str(turn.get("text") or content or "")
                        if text.strip():
                            turns.append(ElizaMessageTurn(user=user, text=text.strip()))
                if turns:
                    parsed_messages.append(turns)
    elif isinstance(data.get("mes_example"), str) and data["mes_example"].strip():
        turns = []
        for line in data["mes_example"].splitlines():
            cleaned = line.strip()
            if not cleaned or cleaned == "<START>":
                continue
            if ":" in cleaned:
                speaker, msg = cleaned.split(":", 1)
                turns.append(ElizaMessageTurn(user=speaker.strip(), text=msg.strip()))
        if turns:
            parsed_messages.append(turns)

    raw_style = data.get("style") if isinstance(data.get("style"), dict) else {}
    post_hist = _split_lines_or_list(data.get("post_history_instructions"))
    style = ElizaStyleConfig(
        all=_split_lines_or_list(raw_style.get("all")) + post_hist,
        post=_split_lines_or_list(raw_style.get("post")),
        chat=_split_lines_or_list(raw_style.get("chat")),
    )

    return ElizaCharacterProfile(
        name=name[:80],
        bio=bio,
        lore=lore,
        topics=topics,
        adjectives=adjectives,
        post_examples=post_examples,
        message_examples=parsed_messages,
        style=style,
    )


def build_system_prompt_prefix(
    constitution: AccountConstitution,
    platform: SocialPlatform,
    scene: str = "post",
) -> str:
    char = constitution.character
    scene_styles = char.style.post if scene == "post" else char.style.chat
    merged_styles = [*char.style.all, *scene_styles]
    lines = [
        f"【第一层账号宪法 v{constitution.version} · 严格只读不可覆盖】",
        f"- 运营平台：{platform.value} | 角色名称：{char.name}",
        f"- 人设简介：{'；'.join(char.bio) if char.bio else '真实创作者'}",
    ]
    if char.adjectives:
        lines.append(f"- 调性关键词：{'、'.join(char.adjectives)}")
    if merged_styles:
        lines.append(f"- 当前场景({scene})文风硬约束：{'；'.join(merged_styles)}")
    if char.post_examples and scene == "post":
        lines.append(f"- 真实语感参考样本：{char.post_examples[0]}")
    if constitution.absolute_taboos:
        lines.append(f"- 绝对禁忌红线：{'；'.join(constitution.absolute_taboos)}")
    if constitution.competitor_blacklist:
        lines.append(f"- 禁提竞品清单：{'、'.join(constitution.competitor_blacklist)}")
    if constitution.forbidden_promises:
        lines.append(f"- 严禁承诺用语：{'、'.join(constitution.forbidden_promises)}")
    return "\n".join(lines)


def validate_content_compliance(
    constitution: AccountConstitution,
    platform: SocialPlatform,
    text: str,
) -> list[str]:
    violations: list[str] = []
    lowered = text.lower()

    for residue in _AI_RESIDUE_PATTERNS:
        if residue.lower() in lowered:
            violations.append(f"AI身份暴露残留: '{residue}'")

    for word in _PLATFORM_BANNED_WORDS.get(platform, ()):
        if word.lower() in lowered:
            violations.append(f"{platform.value}平台违禁/导流极限词: '{word}'")

    for comp in constitution.competitor_blacklist:
        if comp and comp.lower() in lowered:
            violations.append(f"触碰竞品黑名单: '{comp}'")

    for promise in constitution.forbidden_promises:
        if promise and promise.lower() in lowered:
            violations.append(f"触碰商业禁止承诺红线: '{promise}'")

    for custom in constitution.custom_banned_words:
        if custom and custom.lower() in lowered:
            violations.append(f"触碰账号自定义禁用词: '{custom}'")

    return violations


def _hhmm_to_minutes(hhmm: str) -> int:
    hour_str, minute_str = hhmm.split(":", 1)
    hour = int(hour_str)
    minute = int(minute_str)
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError(f"非法时间格式: {hhmm}")
    return hour * 60 + minute


def is_within_quiet_hours(policy: RateLimitAndQuietPolicy, now_hhmm: str) -> bool:
    start = _hhmm_to_minutes(policy.quiet_hours_start)
    end = _hhmm_to_minutes(policy.quiet_hours_end)
    cur = _hhmm_to_minutes(now_hhmm)
    if start == end:
        return False
    if start < end:
        return start <= cur < end
    return cur >= start or cur < end


def check_rate_and_quiet_policy(
    policy: RateLimitAndQuietPolicy,
    *,
    now_hhmm: str,
    action_kind: str,
    posts_today: int = 0,
    replies_this_hour: int = 0,
    replies_today: int = 0,
    likes_today: int = 0,
    collect_runs_today: int = 0,
) -> tuple[bool, str]:
    if is_within_quiet_hours(policy, now_hhmm):
        return (
            False,
            f"处于夜间静默期 ({policy.quiet_hours_start}~{policy.quiet_hours_end})，强制休眠。",
        )
    if action_kind == "publish" and posts_today >= policy.max_posts_per_day:
        return (False, f"已达单日发文上限 ({policy.max_posts_per_day})")
    if action_kind == "reply":
        if replies_this_hour >= policy.max_replies_per_hour:
            return (False, f"已达单小时回评上限 ({policy.max_replies_per_hour})")
        if replies_today >= policy.max_replies_per_day:
            return (False, f"已达单日回评上限 ({policy.max_replies_per_day})")
    if action_kind == "like" and likes_today >= policy.max_likes_per_day:
        return (False, f"已达单日点赞上限 ({policy.max_likes_per_day})")
    if action_kind == "collect" and collect_runs_today >= policy.max_collect_runs_per_day:
        return (False, f"已达单日巡检采集上限 ({policy.max_collect_runs_per_day})")
    return (True, "ok")


def compute_jitter_delay_seconds(
    policy: RateLimitAndQuietPolicy,
    rng: random.Random | None = None,
) -> float:
    low = policy.jitter_min_seconds
    high = policy.jitter_max_seconds
    if high <= low:
        return round(low, 2)
    generator = rng or random
    mean = (low + high) / 2.0
    sigma = (high - low) / 4.0
    sampled = generator.gauss(mean, sigma)
    clamped = max(low, min(high, sampled))
    return round(clamped, 2)


class ConstitutionStore:
    """Persists Layer 1 AccountConstitution inside the account's read-only constitution/ dir."""

    REL_FILE = "constitution/constitution.json"

    def __init__(self, sandbox: AccountWorkspaceSandbox) -> None:
        self._sandbox = sandbox

    def load_or_create(
        self,
        account_id: str,
        *,
        display_name: str = "官方主理人",
        platform: SocialPlatform = SocialPlatform.XIAOHONGSHU,
        niche: str = "通用赛道",
    ) -> AccountConstitution:
        try:
            raw = self._sandbox.read_text(account_id, self.REL_FILE)
            return AccountConstitution.model_validate_json(raw)
        except FileNotFoundError:
            default_obj = build_default_constitution(
                account_id=account_id,
                display_name=display_name,
                platform=platform,
                niche=niche,
            )
            self._sandbox.write_text(
                account_id,
                self.REL_FILE,
                default_obj.model_dump_json(indent=2),
                actor="human_operator",
            )
            return default_obj

    def save_by_human(
        self,
        account_id: str,
        updated: AccountConstitution,
        *,
        bump_version: bool = True,
    ) -> AccountConstitution:
        next_version = updated.version
        try:
            existing = AccountConstitution.model_validate_json(
                self._sandbox.read_text(account_id, self.REL_FILE)
            )
            if bump_version:
                next_version = max(existing.version, updated.version) + 1
        except FileNotFoundError:
            next_version = max(1, updated.version)

        finalized = updated.model_copy(
            update={
                "account_id": account_id,
                "version": next_version,
                "updated_at": datetime.now(UTC),
            }
        )
        self._sandbox.write_text(
            account_id,
            self.REL_FILE,
            finalized.model_dump_json(indent=2),
            actor="human_operator",
        )
        return finalized
