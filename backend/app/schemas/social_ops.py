"""Pydantic v2 contracts for V3 Five-Layer Supervisory Social Ops Governance (Phase C)."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field, model_validator


class SocialPlatform(StrEnum):
    XIAOHONGSHU = "xiaohongshu"
    DOUYIN = "douyin"
    XIANYU = "xianyu"


class ApprovalMode(StrEnum):
    MANUAL_APPROVAL = "manual_approval"
    CONTROLLED_AUTO = "controlled_auto"


class TaskCategory(StrEnum):
    PUBLISH = "publish"
    REPLY_COMMENT = "reply_comment"
    COLLECT_SIGNAL = "collect_signal"
    MAINTENANCE = "maintenance"
    COMPLAINT_AFTER_SALES = "complaint_after_sales"


class CircuitBreakerStateEnum(StrEnum):
    HEALTHY = "healthy"
    PUBLISH_PAUSED = "publish_paused"
    AUTO_INTERACTION_PAUSED = "auto_interaction_paused"
    FULL_LOCKED = "full_locked"


class CircuitTripReason(StrEnum):
    CONSECUTIVE_FAILURES = "consecutive_failures"
    CAPTCHA_OR_WARNING = "captcha_or_warning"
    METRICS_DROP_40PCT = "metrics_drop_40pct"
    MANUAL_EMERGENCY = "manual_emergency"


class ElizaStyleConfig(BaseModel):
    all: list[str] = Field(default_factory=list)
    post: list[str] = Field(default_factory=list)
    chat: list[str] = Field(default_factory=list)


class ElizaMessageTurn(BaseModel):
    user: str
    text: str


class ElizaCharacterProfile(BaseModel):
    """ElizaOS Characterfile standard schema (compatible with Character Card V2)."""

    name: str = Field(min_length=1, max_length=80)
    bio: list[str] = Field(default_factory=list)
    lore: list[str] = Field(default_factory=list)
    topics: list[str] = Field(default_factory=list)
    adjectives: list[str] = Field(default_factory=list)
    post_examples: list[str] = Field(default_factory=list)
    message_examples: list[list[ElizaMessageTurn]] = Field(default_factory=list)
    style: ElizaStyleConfig = Field(default_factory=ElizaStyleConfig)


class CharacterCardV2ImportRequest(BaseModel):
    """Accepts raw SillyTavern Character Card V2 or ElizaOS JSON object."""

    card: dict[str, Any]


class ComplianceChannelPolicy(BaseModel):
    prefer_official_api: bool = True
    official_api_configured: bool = False
    forbid_web_cookie_spoofing: bool = True
    max_publish_retries: int = Field(default=2, ge=0, le=2)
    forbid_cross_account_auto_comment: bool = True


class RateLimitAndQuietPolicy(BaseModel):
    max_posts_per_day: int = Field(default=3, ge=0, le=50)
    max_replies_per_hour: int = Field(default=10, ge=0, le=100)
    max_replies_per_day: int = Field(default=40, ge=0, le=300)
    max_likes_per_day: int = Field(default=50, ge=0, le=500)
    max_collect_runs_per_day: int = Field(default=12, ge=0, le=100)
    quiet_hours_start: str = Field(default="23:30", pattern=r"^\d{2}:\d{2}$")
    quiet_hours_end: str = Field(default="07:30", pattern=r"^\d{2}:\d{2}$")
    jitter_min_seconds: float = Field(default=3.0, ge=0.0, le=300.0)
    jitter_max_seconds: float = Field(default=18.0, ge=0.0, le=600.0)

    @model_validator(mode="after")
    def _check_jitter_bounds(self) -> RateLimitAndQuietPolicy:
        if self.jitter_max_seconds < self.jitter_min_seconds:
            raise ValueError("jitter_max_seconds must be >= jitter_min_seconds")
        return self


class AccountConstitution(BaseModel):
    """Layer 1 immutable constitution injected into every downstream Agent."""

    account_id: str
    version: int = Field(default=1, ge=1)
    character: ElizaCharacterProfile
    absolute_taboos: list[str] = Field(
        default_factory=lambda: [
            "不触碰时政敏感与争议社会事件",
            "不编造虚假数据、商品成色或未授权案例",
            "不参与评论区骂战或拉踩同行",
        ]
    )
    competitor_blacklist: list[str] = Field(default_factory=list)
    forbidden_promises: list[str] = Field(
        default_factory=lambda: [
            "包治百病",
            "100%稳赚",
            "假一赔百无条件退全款",
            "永久免费无限售后",
        ]
    )
    custom_banned_words: list[str] = Field(default_factory=list)
    compliance_channel: ComplianceChannelPolicy = Field(default_factory=ComplianceChannelPolicy)
    rate_limit: RateLimitAndQuietPolicy = Field(default_factory=RateLimitAndQuietPolicy)
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


def default_approval_modes() -> dict[TaskCategory, ApprovalMode]:
    return {
        TaskCategory.PUBLISH: ApprovalMode.MANUAL_APPROVAL,
        TaskCategory.REPLY_COMMENT: ApprovalMode.MANUAL_APPROVAL,
        TaskCategory.COLLECT_SIGNAL: ApprovalMode.CONTROLLED_AUTO,
        TaskCategory.MAINTENANCE: ApprovalMode.MANUAL_APPROVAL,
        TaskCategory.COMPLAINT_AFTER_SALES: ApprovalMode.MANUAL_APPROVAL,
    }


class AccountDeviceBinding(BaseModel):
    device_serial: str | None = None
    exclusive_dedicated: bool = False
    preferred_display_id: int = Field(default=0, ge=0)


class TimeSlotRule(BaseModel):
    slot_id: str
    account_id: str
    device_serial: str
    start_time: str = Field(pattern=r"^\d{2}:\d{2}$")
    end_time: str = Field(pattern=r"^\d{2}:\d{2}$")
    cooldown_minutes: int = Field(default=20, ge=0, le=240)
    enabled: bool = True


class SocialAccount(BaseModel):
    account_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{2,48}$")
    platform: SocialPlatform
    handle: str = Field(min_length=1, max_length=80)
    display_name: str = Field(min_length=1, max_length=80)
    niche: str = Field(default="通用赛道", max_length=120)
    enabled: bool = True
    binding: AccountDeviceBinding = Field(default_factory=AccountDeviceBinding)
    approval_modes: dict[TaskCategory, ApprovalMode] = Field(
        default_factory=default_approval_modes
    )
    workspace_path: str | None = None
    constitution_version: int = 1
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @model_validator(mode="after")
    def _enforce_hard_locked_categories(self) -> SocialAccount:
        for cat, mode in default_approval_modes().items():
            self.approval_modes.setdefault(cat, mode)
        if self.approval_modes.get(TaskCategory.COMPLAINT_AFTER_SALES) != (
            ApprovalMode.MANUAL_APPROVAL
        ):
            raise ValueError(
                "complaint_after_sales (质疑/投诉/售后承诺) 永久锁死人工接管，严禁切换为自动模式"
            )
        return self


class SocialAccountCreateRequest(BaseModel):
    account_id: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9_-]{2,48}$")
    platform: SocialPlatform
    handle: str = Field(min_length=1, max_length=80)
    display_name: str = Field(min_length=1, max_length=80)
    niche: str = Field(default="通用赛道", max_length=120)
    device_serial: str | None = None
    exclusive_dedicated: bool = False


class SocialAccountUpdateRequest(BaseModel):
    handle: str | None = Field(default=None, min_length=1, max_length=80)
    display_name: str | None = Field(default=None, min_length=1, max_length=80)
    niche: str | None = Field(default=None, max_length=120)
    enabled: bool | None = None


class AccountBindingUpdateRequest(BaseModel):
    device_serial: str | None = None
    exclusive_dedicated: bool = False
    preferred_display_id: int = Field(default=0, ge=0)


class AccountApprovalModesUpdateRequest(BaseModel):
    approval_modes: dict[TaskCategory, ApprovalMode]

    @model_validator(mode="after")
    def _forbid_auto_complaint(self) -> AccountApprovalModesUpdateRequest:
        if self.approval_modes.get(TaskCategory.COMPLAINT_AFTER_SALES) == (
            ApprovalMode.CONTROLLED_AUTO
        ):
            raise ValueError(
                "complaint_after_sales (质疑/投诉/售后承诺) 永久锁死人工接管，严禁切换为自动模式"
            )
        return self


class ComplianceValidateRequest(BaseModel):
    text: str
    scene: str = Field(default="post", pattern=r"^(post|chat)$")


class ComplianceValidateResponse(BaseModel):
    passed: bool
    violations: list[str] = Field(default_factory=list)
    system_prompt_preview: str


class AuditLogCreateRequest(BaseModel):
    device_serial: str = Field(default="unbound", min_length=1)
    account_id: str = Field(min_length=1)
    platform: SocialPlatform
    task_id: str = Field(min_length=1)
    task_category: TaskCategory
    agent_name: str = Field(min_length=1)
    constitution_version: int = Field(default=1, ge=1)
    rule_triggered: str = Field(default="standard_policy")
    input_summary: str = Field(default="")
    output_summary: str = Field(default="")
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    approval_mode: ApprovalMode = ApprovalMode.MANUAL_APPROVAL
    approved_by: str | None = None
    status: str = Field(default="recorded")


class AuditLogEntry(AuditLogCreateRequest):
    audit_id: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))


class CircuitBreakerStatus(BaseModel):
    account_id: str
    state: CircuitBreakerStateEnum = CircuitBreakerStateEnum.HEALTHY
    consecutive_failures: int = 0
    trip_reason: CircuitTripReason | None = None
    trip_detail: str | None = None
    tripped_at: datetime | None = None
    requires_manual_reset: bool = False
    last_reset_by: str | None = None
    last_reset_reason: str | None = None
    last_reset_at: datetime | None = None


class CircuitBreakerTripRequest(BaseModel):
    reason: CircuitTripReason
    detail: str = Field(min_length=1, max_length=500)
    device_serial: str = "unbound"
    metrics_drop_pct: float | None = None


class CircuitBreakerResetRequest(BaseModel):
    operator_name: str = Field(min_length=1, max_length=80)
    reason: str = Field(min_length=2, max_length=500)


class SchedulerStatus(BaseModel):
    paused: bool = False
    active_locks: dict[str, str] = Field(default_factory=dict)
    last_platform_switch_at: dict[str, str] = Field(default_factory=dict)
    slots: list[TimeSlotRule] = Field(default_factory=list)
    total_accounts: int = 0
    tripped_accounts: int = 0


class SchedulerSlotsUpdateRequest(BaseModel):
    slots: list[TimeSlotRule]


class SlotCheckRequest(BaseModel):
    account_id: str
    device_serial: str
    now_hhmm: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")


class SlotCheckResponse(BaseModel):
    allowed: bool
    reason: str
    active_holder_account_id: str | None = None
    cooldown_remaining_seconds: int = 0


class ExtensionSlotInfo(BaseModel):
    slot_key: str
    name: str
    category: str
    ready: bool
    provider: str
    detail: str


class ExtensionsStatusResponse(BaseModel):
    workspace_dynamic_exec_allowed: bool = False
    slots: list[ExtensionSlotInfo] = Field(default_factory=list)


# --- Phase D (M2): Read-Only Perception, RapidOCR Digest, 4D Scorer & Morning Gate ---


class SignalSourceType(StrEnum):
    DEVICE_SCREEN_READONLY = "device_screen_readonly"
    RSS_FEED = "rss_feed"
    HOT_RANK = "hot_rank"
    MANUAL_SEED = "manual_seed"


class SignalDecisionStatus(StrEnum):
    PENDING_SCORE = "pending_score"
    VETOED = "vetoed"
    QUEUED_FOR_GATE = "queued_for_gate"
    APPROVED_FOR_PRODUCTION = "approved_for_production"
    SKIPPED = "skipped"


class LeadIntentType(StrEnum):
    PURCHASE_INQUIRY = "purchase_inquiry"
    PAIN_POINT = "pain_point"
    COMPARISON = "comparison"
    OTHER = "other"


class NotifierPlatform(StrEnum):
    FEISHU = "feishu"
    DINGTALK = "dingtalk"
    TELEGRAM = "telegram"


class OCRTextLine(BaseModel):
    text: str
    confidence: float = Field(ge=0.0, le=1.0)
    center_x: int
    center_y: int
    box: list[list[int]] = Field(default_factory=list)


class ExtractedCommentItem(BaseModel):
    comment_id: str
    author: str = "匿名用户"
    content: str
    like_count: int = 0
    intent: LeadIntentType = LeadIntentType.OTHER
    matched_keywords: list[str] = Field(default_factory=list)
    fingerprint: str


class ScreenPostDigest(BaseModel):
    device_serial: str = "offline"
    platform: SocialPlatform = SocialPlatform.XIAOHONGSHU
    title: str = ""
    author: str = ""
    body_summary: str = ""
    hashtags: list[str] = Field(default_factory=list)
    likes_count: int = 0
    collects_count: int = 0
    comments_count: int = 0
    risk_warning_detected: bool = False
    risk_warning_detail: str | None = None
    extracted_comments: list[ExtractedCommentItem] = Field(default_factory=list)
    ocr_line_count: int = 0
    tree_node_count: int = 0
    ocr_elapsed_ms: float = 0.0
    active_provider: str = "CPUExecutionProvider"
    llm_context_preview: str = ""


class OCRRuntimeStatus(BaseModel):
    available: bool
    using_cuda: bool
    active_provider: str
    providers: list[str] = Field(default_factory=list)
    fallback_reason: str | None = None


class OwnMetricsEvaluateRequest(BaseModel):
    current_7d_avg_views: float = Field(ge=0.0)
    baseline_7d_avg_views: float = Field(ge=0.0)
    current_7d_interaction_rate: float = Field(default=0.0, ge=0.0)
    baseline_7d_interaction_rate: float = Field(default=0.0, ge=0.0)
    raw_screen_text: str | None = None


class OwnMetrics7dSnapshot(BaseModel):
    account_id: str
    current_7d_avg_views: float
    baseline_7d_avg_views: float
    views_drop_pct: float
    current_7d_interaction_rate: float
    baseline_7d_interaction_rate: float
    interaction_drop_pct: float
    max_drop_pct: float
    tripped_circuit_breaker: bool = False
    evaluated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class RssSourceItem(BaseModel):
    source_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{2,48}$")
    name: str = Field(min_length=1, max_length=80)
    url: str = Field(min_length=8, max_length=500)
    niche_tags: list[str] = Field(default_factory=list)
    enabled: bool = True


class RssSourcesUpdateRequest(BaseModel):
    sources: list[RssSourceItem]


class ManualSeedSignalInput(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    summary: str = Field(default="", max_length=2000)
    source_url: str = Field(default="", max_length=500)
    tags: list[str] = Field(default_factory=list)
    raw_comments: list[str] = Field(default_factory=list)
    engagement_score: int = Field(default=0, ge=0)


class PerceptionCollectRequest(BaseModel):
    include_device_screen: bool = True
    scroll_comment_pages: int = Field(default=0, ge=0, le=3)
    include_rss: bool = True
    include_builtin_hot_rank: bool = True
    manual_seeds: list[ManualSeedSignalInput] = Field(default_factory=list)
    score_threshold: float = Field(default=7.0, ge=0.0, le=10.0)
    now_hhmm: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")


class ScoreDimensions(BaseModel):
    persona_fit: float = Field(ge=0.0, le=10.0)
    controversy_safety: float = Field(ge=0.0, le=10.0)
    timeliness: float = Field(ge=0.0, le=10.0)
    commercial_relevance: float = Field(ge=0.0, le=10.0)


class TopicScoreCard(BaseModel):
    dimensions: ScoreDimensions
    total_score: float = Field(ge=0.0, le=10.0)
    threshold: float = 7.0
    passed: bool
    hard_vetoed: bool = False
    verdict_reason: str
    suggested_angles: list[str] = Field(default_factory=list)
    scorer_engine: str = "deterministic_constitution_v1"


class CandidateSignal(BaseModel):
    signal_id: str
    account_id: str
    platform: SocialPlatform
    source_type: SignalSourceType
    source_name: str
    source_url: str = ""
    title: str
    summary: str = ""
    hashtags: list[str] = Field(default_factory=list)
    metrics_preview: dict[str, int] = Field(default_factory=dict)
    pain_points: list[str] = Field(default_factory=list)
    status: SignalDecisionStatus = SignalDecisionStatus.PENDING_SCORE
    score_card: TopicScoreCard | None = None
    collected_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    decided_by: str | None = None
    decided_at: datetime | None = None


class LeadClue(BaseModel):
    lead_id: str
    account_id: str
    platform: SocialPlatform
    source_signal_id: str
    source_title: str
    author_handle: str = "匿名用户"
    comment_text: str
    intent: LeadIntentType
    matched_keywords: list[str] = Field(default_factory=list)
    auto_reply_forbidden: bool = True
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class PerceptionCollectResponse(BaseModel):
    account_id: str
    collected_count: int
    passed_count: int
    vetoed_count: int
    new_leads_count: int
    circuit_tripped: bool = False
    screen_digest: ScreenPostDigest | None = None
    signals: list[CandidateSignal] = Field(default_factory=list)
    new_leads: list[LeadClue] = Field(default_factory=list)


class MorningGateItem(BaseModel):
    option_index: int = Field(ge=1, le=5)
    signal_id: str
    title: str
    total_score: float
    recommend_reason: str
    suggested_angles: list[str] = Field(default_factory=list)
    source_name: str
    approved: bool = False


class MorningGateBatch(BaseModel):
    batch_id: str
    account_id: str
    platform: SocialPlatform
    display_name: str
    items: list[MorningGateItem] = Field(default_factory=list)
    status: str = "waiting_human"
    selected_indices: list[int] = Field(default_factory=list)
    operator_reply: str | None = None
    decided_by: str | None = None
    notified_channels: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    decided_at: datetime | None = None


class MorningGateDecisionRequest(BaseModel):
    reply_text: str = Field(min_length=1, max_length=64)
    operator_name: str = Field(default="operator", min_length=1, max_length=80)
    source_channel: str = Field(default="workbench", max_length=40)


class NotifierChannelUpdate(BaseModel):
    platform: NotifierPlatform
    enabled: bool = False
    webhook_url: str | None = None
    secret: str | None = None
    bot_token: str | None = None
    chat_id: str | None = None


class NotifierChannelPublicView(BaseModel):
    platform: NotifierPlatform
    enabled: bool = False
    configured: bool = False
    masked_target: str = ""
    has_secret: bool = False
    chat_id: str = ""


class NotifiersConfigUpdateRequest(BaseModel):
    channels: list[NotifierChannelUpdate]


class NotifiersConfigResponse(BaseModel):
    channels: list[NotifierChannelPublicView] = Field(default_factory=list)


class NotifierSendResult(BaseModel):
    channel: str
    delivered: bool
    detail: str


class NotifierTestRequest(BaseModel):
    platform: NotifierPlatform | None = None
    message: str = "【Xore 晨间选题闸门连通性测试】回复 1 / 2 放行或 跳过 即可锁定今日选题。"
