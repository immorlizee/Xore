"""Unit tests for Phase C Checkpoint C3: AttributionAuditLedger, CircuitBreaker & Scheduler."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app.schemas.social_ops import (
    AccountApprovalModesUpdateRequest,
    AccountBindingUpdateRequest,
    ApprovalMode,
    AuditLogCreateRequest,
    CircuitBreakerResetRequest,
    CircuitBreakerStateEnum,
    CircuitBreakerTripRequest,
    CircuitTripReason,
    SocialAccountCreateRequest,
    SocialPlatform,
    TaskCategory,
    TimeSlotRule,
)
from app.social_ops.audit_breaker import (
    AccountCircuitBreaker,
    AttributionAuditLedger,
    UnattributedActionError,
)
from app.social_ops.scheduler import SocialAccountRegistry, TimeSlotMutexScheduler
from app.social_ops.workspace_sandbox import AccountWorkspaceSandbox


def test_audit_ledger_and_manual_only_circuit_breaker(tmp_path: Path) -> None:
    ledger = AttributionAuditLedger(db_path=tmp_path / "audit.db")
    breaker = AccountCircuitBreaker(storage_path=tmp_path / "breakers.json", ledger=ledger)

    # Reject unattributed wild actions
    with pytest.raises(UnattributedActionError):
        ledger.record(
            AuditLogCreateRequest(
                device_serial="c4afe37a",
                account_id="   ",
                platform=SocialPlatform.XIAOHONGSHU,
                task_id="t1",
                task_category=TaskCategory.PUBLISH,
                agent_name="PublisherAgent",
            )
        )

    # 1st failure does not trip; 2nd consecutive failure trips PUBLISH_PAUSED
    st1 = breaker.record_execution_failure(
        "xhs_01", SocialPlatform.XIAOHONGSHU, "网络超时", device_serial="c4afe37a"
    )
    assert st1.state == CircuitBreakerStateEnum.HEALTHY
    assert st1.consecutive_failures == 1

    st2 = breaker.record_execution_failure(
        "xhs_01", SocialPlatform.XIAOHONGSHU, "控件未响应", device_serial="c4afe37a"
    )
    assert st2.state == CircuitBreakerStateEnum.PUBLISH_PAUSED
    assert st2.requires_manual_reset is True

    # Execution success MUST NOT auto-recover a tripped breaker
    after_success = breaker.record_execution_success("xhs_01")
    assert after_success.state == CircuitBreakerStateEnum.PUBLISH_PAUSED
    assert after_success.requires_manual_reset is True

    allowed_pub, _ = breaker.is_action_allowed(
        "xhs_01", TaskCategory.PUBLISH, ApprovalMode.MANUAL_APPROVAL
    )
    assert allowed_pub is False

    # Captcha / platform warning escalates to FULL_LOCKED
    st_lock = breaker.trip(
        "xhs_01",
        SocialPlatform.XIAOHONGSHU,
        CircuitBreakerTripRequest(
            reason=CircuitTripReason.CAPTCHA_OR_WARNING,
            detail="检测到滑块验证码",
            device_serial="c4afe37a",
        ),
    )
    assert st_lock.state == CircuitBreakerStateEnum.FULL_LOCKED
    allowed_collect, _ = breaker.is_action_allowed(
        "xhs_01", TaskCategory.COLLECT_SIGNAL, ApprovalMode.CONTROLLED_AUTO
    )
    assert allowed_collect is False

    # Manual reset restores HEALTHY and writes human audit record
    st_reset = breaker.manual_reset(
        "xhs_01",
        SocialPlatform.XIAOHONGSHU,
        CircuitBreakerResetRequest(
            operator_name="张运营",
            reason="已在真机 c4afe37a 手动通过滑块并检查账号状态正常",
        ),
        device_serial="c4afe37a",
    )
    assert st_reset.state == CircuitBreakerStateEnum.HEALTHY
    assert st_reset.requires_manual_reset is False
    assert st_reset.last_reset_by == "张运营"

    logs = ledger.query(account_id="xhs_01")
    assert len(logs) >= 3
    assert logs[0].status == "circuit_breaker_manual_reset"
    assert logs[0].approved_by == "张运营"

    # Metrics drop > 40% pauses controlled_auto interaction only
    st_drop = breaker.trip(
        "dy_01",
        SocialPlatform.DOUYIN,
        CircuitBreakerTripRequest(
            reason=CircuitTripReason.METRICS_DROP_40PCT,
            detail="7日均播放下跌 52%",
            metrics_drop_pct=52.0,
        ),
    )
    assert st_drop.state == CircuitBreakerStateEnum.AUTO_INTERACTION_PAUSED
    ok_auto, _ = breaker.is_action_allowed(
        "dy_01", TaskCategory.REPLY_COMMENT, ApprovalMode.CONTROLLED_AUTO
    )
    ok_manual, _ = breaker.is_action_allowed(
        "dy_01", TaskCategory.REPLY_COMMENT, ApprovalMode.MANUAL_APPROVAL
    )
    assert ok_auto is False
    assert ok_manual is True


def test_account_decoupling_and_timeslot_mutex_scheduler(tmp_path: Path) -> None:
    sandbox = AccountWorkspaceSandbox(base_dir=tmp_path / "ws")
    registry = SocialAccountRegistry(
        storage_path=tmp_path / "accounts.json",
        sandbox=sandbox,
    )
    breaker = AccountCircuitBreaker(storage_path=tmp_path / "breakers.json")
    scheduler = TimeSlotMutexScheduler(
        storage_path=tmp_path / "scheduler.json",
        registry=registry,
        breaker=breaker,
    )

    # Single device c4afe37a shared by Xiaohongshu & Xianyu accounts
    xhs = registry.create_account(
        SocialAccountCreateRequest(
            account_id="xhs_k30",
            platform=SocialPlatform.XIAOHONGSHU,
            handle="red_k30",
            display_name="小红书好物号",
            device_serial="c4afe37a",
            exclusive_dedicated=False,
        )
    )
    xy = registry.create_account(
        SocialAccountCreateRequest(
            account_id="xy_k30",
            platform=SocialPlatform.XIANYU,
            handle="idle_k30",
            display_name="闲鱼严选号",
            device_serial="c4afe37a",
            exclusive_dedicated=False,
        )
    )
    assert xhs.binding.device_serial == "c4afe37a"
    assert xy.binding.device_serial == "c4afe37a"

    # Complaint/after-sales category cannot be switched to controlled_auto
    with pytest.raises(ValueError):
        AccountApprovalModesUpdateRequest(
            approval_modes={TaskCategory.COMPLAINT_AFTER_SALES: ApprovalMode.CONTROLLED_AUTO}
        )

    # Overlapping time slots on the same device c4afe37a must be rejected
    with pytest.raises(ValueError):
        scheduler.update_slots(
            [
                TimeSlotRule(
                    slot_id="s1",
                    account_id="xhs_k30",
                    device_serial="c4afe37a",
                    start_time="09:00",
                    end_time="11:00",
                ),
                TimeSlotRule(
                    slot_id="s2",
                    account_id="xy_k30",
                    device_serial="c4afe37a",
                    start_time="10:30",
                    end_time="12:00",
                ),
            ]
        )

    # Staggered slots on c4afe37a + parallel overlapping slot on 2nd device device_b
    scheduler.update_slots(
        [
            TimeSlotRule(
                slot_id="s1",
                account_id="xhs_k30",
                device_serial="c4afe37a",
                start_time="09:00",
                end_time="11:00",
                cooldown_minutes=20,
            ),
            TimeSlotRule(
                slot_id="s2",
                account_id="xy_k30",
                device_serial="c4afe37a",
                start_time="11:30",
                end_time="13:30",
                cooldown_minutes=20,
            ),
            TimeSlotRule(
                slot_id="s3",
                account_id="dy_dev2",
                device_serial="device_02",
                start_time="09:00",
                end_time="11:00",
            ),
        ]
    )

    t0 = datetime(2026, 12, 11, 2, 0, tzinfo=UTC)
    acq1 = scheduler.acquire_device_slot("xhs_k30", "c4afe37a", now_hhmm="09:30", now_dt=t0)
    assert acq1.allowed is True

    # Parallel device_02 is completely unaffected
    acq_parallel = scheduler.acquire_device_slot(
        "dy_dev2", "device_02", now_hhmm="09:30", now_dt=t0
    )
    assert acq_parallel.allowed is True

    # xy_k30 blocked while xhs_k30 holds mutex on c4afe37a
    blocked_mutex = scheduler.check_slot_availability(
        "xy_k30", "c4afe37a", now_hhmm="11:35", now_dt=t0
    )
    assert blocked_mutex.allowed is False
    assert blocked_mutex.active_holder_account_id == "xhs_k30"

    # Release xhs_k30 and verify 20-min cross-app cooldown blocks immediate switch
    t_rel = datetime(2026, 12, 11, 3, 25, tzinfo=UTC)
    scheduler.release_device_slot("xhs_k30", "c4afe37a", cooldown_minutes=20, now_dt=t_rel)

    blocked_cd = scheduler.check_slot_availability(
        "xy_k30", "c4afe37a", now_hhmm="11:35", now_dt=t_rel + timedelta(minutes=10)
    )
    assert blocked_cd.allowed is False
    assert blocked_cd.cooldown_remaining_seconds == 600

    # After 21 minutes cooldown, xy_k30 acquires c4afe37a cleanly
    ok_after_cd = scheduler.acquire_device_slot(
        "xy_k30", "c4afe37a", now_hhmm="11:50", now_dt=t_rel + timedelta(minutes=21)
    )
    assert ok_after_cd.allowed is True

    # Later upgrade xy_k30 to dedicated device_03 cleanly
    upgraded = registry.update_binding(
        "xy_k30",
        AccountBindingUpdateRequest(device_serial="device_03", exclusive_dedicated=True),
    )
    assert upgraded.binding.device_serial == "device_03"
    assert upgraded.binding.exclusive_dedicated is True
