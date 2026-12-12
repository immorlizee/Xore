"""FastAPI REST endpoints for V3 Five-Layer Supervisory Social Ops Governance (Phase C)."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from app.engines.ocr_accelerator import OCRAccelerator, evaluate_own_7d_metrics
from app.schemas.social_ops import (
    AccountApprovalModesUpdateRequest,
    AccountBindingUpdateRequest,
    AccountConstitution,
    ApprovalMode,
    AuditLogCreateRequest,
    AuditLogEntry,
    CandidateSignal,
    CardRenderRequest,
    CardRenderResult,
    CharacterCardV2ImportRequest,
    CircuitBreakerResetRequest,
    CircuitBreakerStatus,
    CircuitBreakerTripRequest,
    CircuitTripReason,
    CommentRouteRequest,
    CommentRoutingDecision,
    ComplianceValidateRequest,
    ComplianceValidateResponse,
    CreateDraftsRequest,
    CreationDraftStatus,
    CreationDraftVariant,
    ExtensionsStatusResponse,
    LeadClue,
    MemoryAddRequest,
    MorningGateBatch,
    MorningGateDecisionRequest,
    NotifiersConfigResponse,
    NotifiersConfigUpdateRequest,
    NotifierSendResult,
    NotifierTestRequest,
    OCRRuntimeStatus,
    OwnMetrics7dSnapshot,
    OwnMetricsEvaluateRequest,
    PerceptionCollectRequest,
    PerceptionCollectResponse,
    PublishExecutionResult,
    PublishTaskRequest,
    QACheckRequest,
    QACheckResult,
    RssSourceItem,
    RssSourcesUpdateRequest,
    SchedulerSlotsUpdateRequest,
    SchedulerStatus,
    ScreenPostDigest,
    SlotCheckRequest,
    SlotCheckResponse,
    SocialAccount,
    SocialAccountCreateRequest,
    SocialAccountUpdateRequest,
    SocialPlatform,
    TaskCategory,
    WeeklyReviewApplyRequest,
    WeeklyReviewReport,
    WikiDocDetail,
    WikiDocSaveRequest,
    WikiDocSummary,
    WikiDocumentType,
    WikiSearchHit,
)
from app.social_ops.audit_breaker import (
    AccountCircuitBreaker,
    AttributionAuditLedger,
    UnattributedActionError,
)
from app.social_ops.card_renderer import SocialCardRenderer
from app.social_ops.collector import MultiSourceCollector
from app.social_ops.constitution import (
    ConstitutionStore,
    build_system_prompt_prefix,
    import_character_card_v2,
    validate_content_compliance,
)
from app.social_ops.content_creator import ContentCreationAgent
from app.social_ops.execution_engine import ControlledExecutionEngine
from app.social_ops.external_wiki_client import ExternalLLMWikiClient
from app.social_ops.memory_hub import LocalEmbeddedMemoryHub
from app.social_ops.morning_gate import MorningSelectionGate
from app.social_ops.notifiers import SocialNotifierHub
from app.social_ops.qa_gatekeeper import QAGatekeeperAgent
from app.social_ops.scheduler import SocialAccountRegistry, TimeSlotMutexScheduler
from app.social_ops.tooling_bridge import ExternalToolingBridge
from app.social_ops.wiki_engine import LLMWikiEngine
from app.social_ops.workspace_sandbox import AccountWorkspaceSandbox, SandboxSecurityError


class SocialOpsServices:
    """Container of governance singletons, replaceable in tests with isolated tmp_path."""

    def __init__(self, data_root: Path | None = None) -> None:
        if data_root is not None:
            data_root.mkdir(parents=True, exist_ok=True)
            self.sandbox = AccountWorkspaceSandbox(base_dir=data_root / "workspaces")
            self.constitutions = ConstitutionStore(self.sandbox)
            self.ledger = AttributionAuditLedger(db_path=data_root / "social_ops_audit.db")
            self.breaker = AccountCircuitBreaker(
                storage_path=data_root / "circuit_breakers.json",
                ledger=self.ledger,
            )
            self.registry = SocialAccountRegistry(
                storage_path=data_root / "social_accounts.json",
                sandbox=self.sandbox,
                constitution_store=self.constitutions,
            )
            self.scheduler = TimeSlotMutexScheduler(
                storage_path=data_root / "social_scheduler.json",
                registry=self.registry,
                breaker=self.breaker,
            )
            self.memory_hub = LocalEmbeddedMemoryHub(
                storage_path=data_root / "social_memory_hub.json"
            )
            self.ocr = OCRAccelerator()
            self.notifiers = SocialNotifierHub(storage_path=data_root / "social_notifiers.json")
            self.collector = MultiSourceCollector(
                sandbox=self.sandbox,
                ledger=self.ledger,
                breaker=self.breaker,
                scheduler=self.scheduler,
                constitutions=self.constitutions,
                registry=self.registry,
                ocr=self.ocr,
                rss_storage_path=data_root / "rss_sources.json",
            )
            self.morning_gate = MorningSelectionGate(
                sandbox=self.sandbox,
                ledger=self.ledger,
                notifiers=self.notifiers,
                storage_path=data_root / "morning_gate_batches.json",
            )
            self.external_wiki = ExternalLLMWikiClient(
                storage_path=data_root / "external_wiki_config.json"
            )
            self.wiki = LLMWikiEngine(self.sandbox, external_client=self.external_wiki)
            self.cards = SocialCardRenderer(self.sandbox)
            self.qa = QAGatekeeperAgent(self.constitutions, self.wiki)
            self.creator = ContentCreationAgent(
                sandbox=self.sandbox,
                constitution_store=self.constitutions,
                wiki_engine=self.wiki,
                memory_hub=self.memory_hub,
                card_renderer=self.cards,
                qa_gatekeeper=self.qa,
            )
            self.executor = ControlledExecutionEngine(
                sandbox=self.sandbox,
                ledger=self.ledger,
                breaker=self.breaker,
                registry=self.registry,
                constitutions=self.constitutions,
                wiki_engine=self.wiki,
                notifiers=self.notifiers,
                storage_path=data_root / "weekly_reports.json",
            )
        else:
            self.sandbox = AccountWorkspaceSandbox()
            self.constitutions = ConstitutionStore(self.sandbox)
            self.ledger = AttributionAuditLedger()
            self.breaker = AccountCircuitBreaker(ledger=self.ledger)
            self.registry = SocialAccountRegistry(
                sandbox=self.sandbox,
                constitution_store=self.constitutions,
            )
            self.scheduler = TimeSlotMutexScheduler(
                registry=self.registry,
                breaker=self.breaker,
            )
            self.memory_hub = LocalEmbeddedMemoryHub()
            self.ocr = OCRAccelerator()
            self.notifiers = SocialNotifierHub()
            self.collector = MultiSourceCollector(
                sandbox=self.sandbox,
                ledger=self.ledger,
                breaker=self.breaker,
                scheduler=self.scheduler,
                constitutions=self.constitutions,
                registry=self.registry,
                ocr=self.ocr,
            )
            self.morning_gate = MorningSelectionGate(
                sandbox=self.sandbox,
                ledger=self.ledger,
                notifiers=self.notifiers,
            )
            self.external_wiki = ExternalLLMWikiClient()
            self.wiki = LLMWikiEngine(self.sandbox, external_client=self.external_wiki)
            self.cards = SocialCardRenderer(self.sandbox)
            self.qa = QAGatekeeperAgent(self.constitutions, self.wiki)
            self.creator = ContentCreationAgent(
                sandbox=self.sandbox,
                constitution_store=self.constitutions,
                wiki_engine=self.wiki,
                memory_hub=self.memory_hub,
                card_renderer=self.cards,
                qa_gatekeeper=self.qa,
            )
            self.executor = ControlledExecutionEngine(
                sandbox=self.sandbox,
                ledger=self.ledger,
                breaker=self.breaker,
                registry=self.registry,
                constitutions=self.constitutions,
                wiki_engine=self.wiki,
                notifiers=self.notifiers,
            )
        self.tooling_bridge = ExternalToolingBridge(self.sandbox, self.memory_hub)


services = SocialOpsServices()
social_ops_router = APIRouter(prefix="/api/v1/social", tags=["social-ops"])


def _get_account_or_404(account_id: str) -> SocialAccount:
    try:
        return services.registry.get_account(account_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@social_ops_router.get("/accounts", response_model=list[SocialAccount])
def list_social_accounts() -> list[SocialAccount]:
    return services.registry.list_accounts()


@social_ops_router.post("/accounts", response_model=SocialAccount)
def create_social_account(payload: SocialAccountCreateRequest) -> SocialAccount:
    try:
        acc = services.registry.create_account(payload)
    except (ValueError, SandboxSecurityError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    services.ledger.record(
        AuditLogCreateRequest(
            device_serial=acc.binding.device_serial or "unbound",
            account_id=acc.account_id,
            platform=acc.platform,
            task_id=f"acct_init_{uuid4().hex[:8]}",
            task_category=TaskCategory.MAINTENANCE,
            agent_name="HumanSupervisor",
            constitution_version=acc.constitution_version,
            rule_triggered="account_created",
            input_summary=f"创建账号 {acc.display_name} (@{acc.handle})",
            output_summary="已初始化独立工作区沙箱与第一层账号宪法 v1",
            approval_mode=ApprovalMode.MANUAL_APPROVAL,
            approved_by="operator",
            status="completed",
        )
    )
    return acc


@social_ops_router.get("/accounts/{account_id}", response_model=SocialAccount)
def get_social_account(account_id: str) -> SocialAccount:
    return _get_account_or_404(account_id)


@social_ops_router.put("/accounts/{account_id}", response_model=SocialAccount)
def update_social_account(
    account_id: str,
    payload: SocialAccountUpdateRequest,
) -> SocialAccount:
    _get_account_or_404(account_id)
    try:
        return services.registry.update_account(account_id, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@social_ops_router.delete("/accounts/{account_id}")
def delete_social_account(account_id: str) -> dict[str, object]:
    deleted = services.registry.delete_account(account_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"社媒账号不存在: {account_id}")
    return {"deleted": True, "account_id": account_id}


@social_ops_router.put("/accounts/{account_id}/binding", response_model=SocialAccount)
def update_account_device_binding(
    account_id: str,
    payload: AccountBindingUpdateRequest,
) -> SocialAccount:
    _get_account_or_404(account_id)
    try:
        acc = services.registry.update_binding(account_id, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    mode_desc = "专机专用独占" if acc.binding.exclusive_dedicated else "错峰共享复用"
    services.ledger.record(
        AuditLogCreateRequest(
            device_serial=acc.binding.device_serial or "unbound",
            account_id=acc.account_id,
            platform=acc.platform,
            task_id=f"bind_{uuid4().hex[:8]}",
            task_category=TaskCategory.MAINTENANCE,
            agent_name="HumanSupervisor",
            constitution_version=acc.constitution_version,
            rule_triggered="device_binding_updated",
            input_summary=f"绑定设备: {acc.binding.device_serial or '未绑定'} ({mode_desc})",
            output_summary="账号与设备解耦映射更新完成",
            approval_mode=ApprovalMode.MANUAL_APPROVAL,
            approved_by="operator",
            status="completed",
        )
    )
    return acc


@social_ops_router.put("/accounts/{account_id}/approval-modes", response_model=SocialAccount)
def update_account_approval_modes(
    account_id: str,
    payload: AccountApprovalModesUpdateRequest,
) -> SocialAccount:
    _get_account_or_404(account_id)
    try:
        acc = services.registry.update_approval_modes(account_id, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    summary = ", ".join(f"{k.value}={v.value}" for k, v in payload.approval_modes.items())
    services.ledger.record(
        AuditLogCreateRequest(
            device_serial=acc.binding.device_serial or "unbound",
            account_id=acc.account_id,
            platform=acc.platform,
            task_id=f"mode_{uuid4().hex[:8]}",
            task_category=TaskCategory.MAINTENANCE,
            agent_name="HumanSupervisor",
            constitution_version=acc.constitution_version,
            rule_triggered="approval_mode_switch",
            input_summary=summary,
            output_summary="任务审批/受控自动双模状态已切换（投诉/售后保持永久硬锁人工）",
            approval_mode=ApprovalMode.MANUAL_APPROVAL,
            approved_by="operator",
            status="completed",
        )
    )
    return acc


@social_ops_router.get(
    "/accounts/{account_id}/constitution",
    response_model=AccountConstitution,
)
def get_account_constitution(account_id: str) -> AccountConstitution:
    acc = _get_account_or_404(account_id)
    return services.constitutions.load_or_create(
        account_id,
        display_name=acc.display_name,
        platform=acc.platform,
        niche=acc.niche,
    )


@social_ops_router.put(
    "/accounts/{account_id}/constitution",
    response_model=AccountConstitution,
)
def update_account_constitution(
    account_id: str,
    payload: AccountConstitution,
) -> AccountConstitution:
    acc = _get_account_or_404(account_id)
    saved = services.constitutions.save_by_human(account_id, payload, bump_version=True)
    services.registry.sync_constitution_version(account_id, saved.version)
    services.ledger.record(
        AuditLogCreateRequest(
            device_serial=acc.binding.device_serial or "unbound",
            account_id=acc.account_id,
            platform=acc.platform,
            task_id=f"const_{uuid4().hex[:8]}",
            task_category=TaskCategory.MAINTENANCE,
            agent_name="HumanSupervisor",
            constitution_version=saved.version,
            rule_triggered="constitution_updated",
            input_summary=f"更新账号宪法与人设 ({saved.character.name})",
            output_summary=f"宪法已升级至 v{saved.version}（对下游 Agent 强制只读）",
            approval_mode=ApprovalMode.MANUAL_APPROVAL,
            approved_by="operator",
            status="completed",
        )
    )
    return saved


@social_ops_router.post(
    "/accounts/{account_id}/character/import-v2",
    response_model=AccountConstitution,
)
def import_account_character_card_v2(
    account_id: str,
    payload: CharacterCardV2ImportRequest,
) -> AccountConstitution:
    acc = _get_account_or_404(account_id)
    profile = import_character_card_v2(payload.card)
    cur = services.constitutions.load_or_create(
        account_id,
        display_name=acc.display_name,
        platform=acc.platform,
        niche=acc.niche,
    )
    merged = cur.model_copy(update={"character": profile})
    saved = services.constitutions.save_by_human(account_id, merged, bump_version=True)
    services.registry.sync_constitution_version(account_id, saved.version)
    return saved


@social_ops_router.post(
    "/accounts/{account_id}/constitution/validate",
    response_model=ComplianceValidateResponse,
)
def validate_account_text_compliance(
    account_id: str,
    payload: ComplianceValidateRequest,
) -> ComplianceValidateResponse:
    acc = _get_account_or_404(account_id)
    const = services.constitutions.load_or_create(
        account_id,
        display_name=acc.display_name,
        platform=acc.platform,
        niche=acc.niche,
    )
    violations = validate_content_compliance(const, acc.platform, payload.text)
    prompt_preview = build_system_prompt_prefix(const, acc.platform, scene=payload.scene)
    return ComplianceValidateResponse(
        passed=len(violations) == 0,
        violations=violations,
        system_prompt_preview=prompt_preview,
    )


@social_ops_router.get("/scheduler/status", response_model=SchedulerStatus)
def get_scheduler_status() -> SchedulerStatus:
    return services.scheduler.get_status()


@social_ops_router.post("/scheduler/pause", response_model=SchedulerStatus)
def pause_scheduler() -> SchedulerStatus:
    return services.scheduler.set_paused(True)


@social_ops_router.post("/scheduler/resume", response_model=SchedulerStatus)
def resume_scheduler() -> SchedulerStatus:
    return services.scheduler.set_paused(False)


@social_ops_router.put("/scheduler/slots", response_model=SchedulerStatus)
def update_scheduler_slots(payload: SchedulerSlotsUpdateRequest) -> SchedulerStatus:
    try:
        return services.scheduler.update_slots(payload.slots)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@social_ops_router.post("/scheduler/check-slot", response_model=SlotCheckResponse)
def check_scheduler_slot(payload: SlotCheckRequest) -> SlotCheckResponse:
    _get_account_or_404(payload.account_id)
    return services.scheduler.check_slot_availability(
        payload.account_id,
        payload.device_serial,
        now_hhmm=payload.now_hhmm,
    )


@social_ops_router.get("/audit-logs", response_model=list[AuditLogEntry])
def list_audit_logs(
    account_id: Annotated[str | None, Query()] = None,
    device_serial: Annotated[str | None, Query()] = None,
    platform: Annotated[SocialPlatform | None, Query()] = None,
    task_category: Annotated[TaskCategory | None, Query()] = None,
    status: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> list[AuditLogEntry]:
    return services.ledger.query(
        account_id=account_id,
        device_serial=device_serial,
        platform=platform,
        task_category=task_category,
        status=status,
        limit=limit,
    )


@social_ops_router.post("/audit-logs", response_model=AuditLogEntry)
def create_audit_log(payload: AuditLogCreateRequest) -> AuditLogEntry:
    try:
        return services.ledger.record(payload)
    except UnattributedActionError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@social_ops_router.get("/circuit-breakers", response_model=list[CircuitBreakerStatus])
def list_circuit_breakers() -> list[CircuitBreakerStatus]:
    acc_ids = [a.account_id for a in services.registry.list_accounts()]
    return services.breaker.list_statuses(acc_ids)


@social_ops_router.get(
    "/circuit-breakers/{account_id}",
    response_model=CircuitBreakerStatus,
)
def get_circuit_breaker(account_id: str) -> CircuitBreakerStatus:
    _get_account_or_404(account_id)
    return services.breaker.get_status(account_id)


@social_ops_router.post(
    "/circuit-breakers/{account_id}/trip",
    response_model=CircuitBreakerStatus,
)
def trip_circuit_breaker(
    account_id: str,
    payload: CircuitBreakerTripRequest,
) -> CircuitBreakerStatus:
    acc = _get_account_or_404(account_id)
    req = payload.model_copy(
        update={
            "device_serial": (
                payload.device_serial
                if payload.device_serial != "unbound"
                else (acc.binding.device_serial or "unbound")
            )
        }
    )
    return services.breaker.trip(account_id, acc.platform, req)


@social_ops_router.post(
    "/circuit-breakers/{account_id}/reset",
    response_model=CircuitBreakerStatus,
)
def manual_reset_circuit_breaker(
    account_id: str,
    payload: CircuitBreakerResetRequest,
) -> CircuitBreakerStatus:
    acc = _get_account_or_404(account_id)
    try:
        return services.breaker.manual_reset(
            account_id,
            acc.platform,
            payload,
            device_serial=acc.binding.device_serial or "unbound",
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@social_ops_router.get("/extensions/status", response_model=ExtensionsStatusResponse)
def get_social_extensions_status() -> ExtensionsStatusResponse:
    return services.tooling_bridge.get_status()


# --- Phase D (M2) Read-Only Perception, RapidOCR, RSS & Morning Gate Routes ---


@social_ops_router.get("/ocr/status", response_model=OCRRuntimeStatus)
def get_ocr_runtime_status() -> OCRRuntimeStatus:
    return services.ocr.get_runtime_status()


@social_ops_router.post("/ocr/benchmark/{device_serial}", response_model=ScreenPostDigest)
def benchmark_device_ocr(device_serial: str) -> ScreenPostDigest:
    return services.ocr.summarize_post_screen(device_serial)


@social_ops_router.get("/rss-sources", response_model=list[RssSourceItem])
def list_rss_sources() -> list[RssSourceItem]:
    return services.collector.list_rss_sources()


@social_ops_router.put("/rss-sources", response_model=list[RssSourceItem])
def update_rss_sources(payload: RssSourcesUpdateRequest) -> list[RssSourceItem]:
    return services.collector.update_rss_sources(payload.sources)


@social_ops_router.post(
    "/accounts/{account_id}/perception/collect-and-score",
    response_model=PerceptionCollectResponse,
)
def collect_and_score_signals(
    account_id: str,
    payload: PerceptionCollectRequest,
) -> PerceptionCollectResponse:
    acc = _get_account_or_404(account_id)
    return services.collector.collect_and_score(
        account_id,
        acc.platform,
        payload,
        device_serial=acc.binding.device_serial,
    )


@social_ops_router.get(
    "/accounts/{account_id}/signals",
    response_model=list[CandidateSignal],
)
def list_account_signals(account_id: str) -> list[CandidateSignal]:
    _get_account_or_404(account_id)
    return services.collector._load_persisted_signals(account_id)


@social_ops_router.get(
    "/accounts/{account_id}/leads",
    response_model=list[LeadClue],
)
def list_account_leads(account_id: str) -> list[LeadClue]:
    _get_account_or_404(account_id)
    return services.collector._load_persisted_leads(account_id)


@social_ops_router.post(
    "/accounts/{account_id}/metrics-7d/evaluate",
    response_model=OwnMetrics7dSnapshot,
)
def evaluate_account_7d_metrics(
    account_id: str,
    payload: OwnMetricsEvaluateRequest,
) -> OwnMetrics7dSnapshot:
    acc = _get_account_or_404(account_id)
    snapshot = evaluate_own_7d_metrics(account_id, payload)
    if snapshot.tripped_circuit_breaker:
        services.breaker.trip(
            account_id,
            acc.platform,
            CircuitBreakerTripRequest(
                reason=CircuitTripReason.METRICS_DROP_40PCT,
                detail=f"近7日指标最大跌幅达 {snapshot.max_drop_pct}% (> 40%)，自动熔断暂停发布",
                device_serial=acc.binding.device_serial or "unbound",
                metrics_drop_pct=snapshot.max_drop_pct,
            ),
        )
    return snapshot


@social_ops_router.get("/morning-gate/batches", response_model=list[MorningGateBatch])
def list_morning_gate_batches(
    account_id: Annotated[str | None, Query(description="按账号筛选")] = None,
) -> list[MorningGateBatch]:
    return services.morning_gate.list_batches(account_id=account_id)


@social_ops_router.post(
    "/accounts/{account_id}/morning-gate/push",
    response_model=MorningGateBatch,
)
def push_morning_gate_batch(
    account_id: str,
    max_items: Annotated[int, Query(ge=1, le=5)] = 3,
) -> MorningGateBatch:
    acc = _get_account_or_404(account_id)
    return services.morning_gate.generate_and_push_batch(
        account_id,
        acc.platform,
        acc.display_name,
        max_items=max_items,
    )


@social_ops_router.post(
    "/morning-gate/{batch_id}/decide",
    response_model=MorningGateBatch,
)
def decide_morning_gate_batch(
    batch_id: str,
    payload: MorningGateDecisionRequest,
) -> MorningGateBatch:
    try:
        return services.morning_gate.apply_decision(batch_id, payload)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@social_ops_router.get("/notifiers/config", response_model=NotifiersConfigResponse)
def get_notifiers_config() -> NotifiersConfigResponse:
    return services.notifiers.get_public_config()


@social_ops_router.put("/notifiers/config", response_model=NotifiersConfigResponse)
def update_notifiers_config(
    payload: NotifiersConfigUpdateRequest,
) -> NotifiersConfigResponse:
    return services.notifiers.update_config(payload)


@social_ops_router.post("/notifiers/test", response_model=list[NotifierSendResult])
def test_notifiers_send(payload: NotifierTestRequest) -> list[NotifierSendResult]:
    return services.notifiers.send_message(payload.message, platform=payload.platform)


# ==============================================================================
# Phase E: 知识库 (LLM Wiki)、记忆 (Mem0)、创作与质检车间 REST 路由
# ==============================================================================


@social_ops_router.get(
    "/accounts/{account_id}/wiki/docs",
    response_model=list[WikiDocSummary],
)
def list_wiki_documents(
    account_id: str,
    doc_type: Annotated[WikiDocumentType | None, Query(description="按事实/洞察类型筛选")] = None,
) -> list[WikiDocSummary]:
    _get_account_or_404(account_id)
    return services.wiki.list_documents(account_id, doc_type=doc_type)


@social_ops_router.get(
    "/accounts/{account_id}/wiki/doc",
    response_model=WikiDocDetail,
)
def get_wiki_document(
    account_id: str,
    path: Annotated[str, Query(description="文档相对路径，如 facts/product_specs.md")],
) -> WikiDocDetail:
    _get_account_or_404(account_id)
    try:
        return services.wiki.get_document(account_id, path)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@social_ops_router.post(
    "/accounts/{account_id}/wiki/doc",
    response_model=WikiDocDetail,
)
def save_wiki_document(
    account_id: str,
    payload: WikiDocSaveRequest,
    is_operator_human: Annotated[bool, Query(description="是否运营人工操作")] = True,
) -> WikiDocDetail:
    _get_account_or_404(account_id)
    try:
        return services.wiki.save_document(account_id, payload, is_operator_human=is_operator_human)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except SandboxSecurityError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@social_ops_router.get(
    "/accounts/{account_id}/wiki/search",
    response_model=list[WikiSearchHit],
)
def search_wiki_documents(
    account_id: str,
    q: Annotated[str, Query(min_length=1, description="检索词")],
    limit: Annotated[int, Query(ge=1, le=20)] = 5,
) -> list[WikiSearchHit]:
    _get_account_or_404(account_id)
    return services.wiki.search(account_id, q, limit=limit)


@social_ops_router.get(
    "/accounts/{account_id}/memories",
    response_model=list[dict[str, Any]],
)
def list_account_memories(
    account_id: str,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[dict[str, Any]]:
    _get_account_or_404(account_id)
    return services.memory_hub.list_account_memories(account_id, limit=limit)


@social_ops_router.post(
    "/accounts/{account_id}/memories",
    response_model=dict[str, Any],
)
def add_account_memory(
    account_id: str,
    payload: MemoryAddRequest,
) -> dict[str, Any]:
    _get_account_or_404(account_id)
    return services.memory_hub.add_memory(
        account_id=account_id,
        subject_id=payload.subject_id,
        content=payload.content,
        metadata={"category": payload.category, **payload.metadata},
    )


@social_ops_router.delete(
    "/memories/{memory_id}",
    response_model=dict[str, bool],
)
def delete_memory_item(memory_id: str) -> dict[str, bool]:
    deleted = services.memory_hub.delete_memory(memory_id)
    return {"deleted": deleted}


@social_ops_router.post(
    "/cards/render",
    response_model=CardRenderResult,
)
def render_social_card(payload: CardRenderRequest) -> CardRenderResult:
    _get_account_or_404(payload.account_id)
    try:
        return services.cards.render_card(payload)
    except SandboxSecurityError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@social_ops_router.post(
    "/qa/check",
    response_model=QACheckResult,
)
def check_content_qa(payload: QACheckRequest) -> QACheckResult:
    _get_account_or_404(payload.account_id)
    return services.qa.audit_content(payload)


@social_ops_router.post(
    "/accounts/{account_id}/drafts/create",
    response_model=list[CreationDraftVariant],
)
def create_draft_variants(
    account_id: str,
    payload: CreateDraftsRequest,
) -> list[CreationDraftVariant]:
    acc = _get_account_or_404(account_id)
    # Ensure payload matches account
    payload.account_id = account_id
    payload.target_platform = acc.platform
    return services.creator.create_draft_variants(payload)


@social_ops_router.get(
    "/accounts/{account_id}/drafts",
    response_model=list[CreationDraftVariant],
)
def list_account_drafts(account_id: str) -> list[CreationDraftVariant]:
    _get_account_or_404(account_id)
    return services.creator.list_drafts(account_id)


@social_ops_router.put(
    "/accounts/{account_id}/drafts/{variant_id}/status",
    response_model=CreationDraftVariant,
)
def update_draft_status(
    account_id: str,
    variant_id: str,
    status: Annotated[CreationDraftStatus, Query(description="目标状态")],
    edited_text: Annotated[str | None, Query(description="运营者修改正文")] = None,
) -> CreationDraftVariant:
    _get_account_or_404(account_id)
    try:
        return services.creator.update_draft_status(
            account_id,
            variant_id,
            status,
            operator_edited_text=edited_text,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


# ==============================================================================
# Phase F: 受控执行与进化飞轮 REST 路由
# ==============================================================================


@social_ops_router.post(
    "/accounts/{account_id}/publish/execute",
    response_model=PublishExecutionResult,
)
def execute_account_publish(
    account_id: str,
    payload: PublishTaskRequest,
) -> PublishExecutionResult:
    _get_account_or_404(account_id)
    payload.account_id = account_id
    return services.executor.execute_publish(payload)


@social_ops_router.post(
    "/comments/route",
    response_model=CommentRoutingDecision,
)
def route_comment_intent(payload: CommentRouteRequest) -> CommentRoutingDecision:
    _get_account_or_404(payload.account_id)
    return services.executor.route_comment_intent(payload)


@social_ops_router.post(
    "/accounts/{account_id}/weekly-review/generate",
    response_model=WeeklyReviewReport,
)
def generate_weekly_review(account_id: str) -> WeeklyReviewReport:
    _get_account_or_404(account_id)
    return services.executor.generate_weekly_review(account_id)


@social_ops_router.post(
    "/weekly-review/apply",
    response_model=dict[str, bool],
)
def apply_weekly_review(payload: WeeklyReviewApplyRequest) -> dict[str, bool]:
    try:
        ok = services.executor.apply_weekly_review_feedback(payload)
        return {"success": ok}
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


# =====================================================================
# External LLM Wiki Bridge (nashsu/llm_wiki)
# =====================================================================


class ExternalWikiConfigUpdate(BaseModel):
    enabled: bool | None = None
    base_url: str | None = None
    api_token: str | None = None
    project_id: str | None = None
    timeout_sec: float | None = None


@social_ops_router.get("/wiki/external/config")
def get_external_wiki_config() -> dict[str, Any]:
    client = services.external_wiki
    health = client.check_health() if client.is_enabled else None
    return {
        "config": client.config.to_public_dict(),
        "health": (
            {
                "reachable": health.reachable,
                "version": health.version,
                "status": health.status,
                "mcp_enabled": health.mcp_enabled,
                "current_project_id": health.current_project_id,
                "current_project_name": health.current_project_name,
                "current_project_path": health.current_project_path,
                "projects": health.projects,
                "error": health.error,
            }
            if health is not None
            else None
        ),
    }


@social_ops_router.put("/wiki/external/config")
def update_external_wiki_config(payload: ExternalWikiConfigUpdate) -> dict[str, Any]:
    client = services.external_wiki
    client.update_config(
        enabled=payload.enabled,
        base_url=payload.base_url,
        api_token=payload.api_token,
        project_id=payload.project_id,
        timeout_sec=payload.timeout_sec,
    )
    health = client.check_health() if client.is_enabled else None
    return {
        "config": client.config.to_public_dict(),
        "health": (
            {
                "reachable": health.reachable,
                "version": health.version,
                "status": health.status,
                "mcp_enabled": health.mcp_enabled,
                "current_project_id": health.current_project_id,
                "current_project_name": health.current_project_name,
                "current_project_path": health.current_project_path,
                "projects": health.projects,
                "error": health.error,
            }
            if health is not None
            else None
        ),
    }


@social_ops_router.post("/wiki/external/test")
def test_external_wiki_connection() -> dict[str, Any]:
    health = services.external_wiki.check_health()
    return {
        "reachable": health.reachable,
        "version": health.version,
        "status": health.status,
        "mcp_enabled": health.mcp_enabled,
        "current_project_id": health.current_project_id,
        "current_project_name": health.current_project_name,
        "current_project_path": health.current_project_path,
        "projects": health.projects,
        "error": health.error,
    }
