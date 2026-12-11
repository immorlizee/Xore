"""Layer 5 Attribution Audit Ledger (SQLite) & Manual-Reset Account Circuit Breaker."""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from app.schemas.social_ops import (
    ApprovalMode,
    AuditLogCreateRequest,
    AuditLogEntry,
    CircuitBreakerResetRequest,
    CircuitBreakerStateEnum,
    CircuitBreakerStatus,
    CircuitBreakerTripRequest,
    CircuitTripReason,
    SocialPlatform,
    TaskCategory,
)

_DATA_DIR = Path(__file__).resolve().parents[2] / "data"
_DEFAULT_AUDIT_DB = _DATA_DIR / "social_ops_audit.db"
_DEFAULT_BREAKER_JSON = _DATA_DIR / "circuit_breakers.json"


class UnattributedActionError(ValueError):
    """Raised when an action attempts to bypass mandatory attribution chain fields."""


class CircuitBreakerTrippedError(RuntimeError):
    """Raised when an automated task is blocked by an active circuit breaker."""


class AttributionAuditLedger:
    """Immutable SQLite ledger recording full device->account->task->agent->rule chain."""

    def __init__(self, db_path: Path | None = None) -> None:
        self._db_path = db_path or _DEFAULT_AUDIT_DB
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self._db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS audit_ledger (
                    audit_id TEXT PRIMARY KEY,
                    timestamp TEXT NOT NULL,
                    device_serial TEXT NOT NULL,
                    account_id TEXT NOT NULL,
                    platform TEXT NOT NULL,
                    task_id TEXT NOT NULL,
                    task_category TEXT NOT NULL,
                    agent_name TEXT NOT NULL,
                    constitution_version INTEGER NOT NULL,
                    rule_triggered TEXT NOT NULL,
                    input_summary TEXT NOT NULL,
                    output_summary TEXT NOT NULL,
                    confidence REAL NOT NULL,
                    approval_mode TEXT NOT NULL,
                    approved_by TEXT,
                    status TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_audit_acc_ts "
                "ON audit_ledger(account_id, timestamp DESC)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_audit_dev_ts "
                "ON audit_ledger(device_serial, timestamp DESC)"
            )

    def record(self, req: AuditLogCreateRequest) -> AuditLogEntry:
        if not req.account_id.strip() or not req.agent_name.strip() or not req.task_id.strip():
            raise UnattributedActionError(
                "禁止执行无归属野动作：account_id/task_id/agent_name 必填。"
            )

        entry = AuditLogEntry(
            audit_id=f"aud_{uuid4().hex[:14]}",
            timestamp=datetime.now(UTC),
            **req.model_dump(),
        )
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO audit_ledger (
                    audit_id, timestamp, device_serial, account_id, platform,
                    task_id, task_category, agent_name, constitution_version,
                    rule_triggered, input_summary, output_summary, confidence,
                    approval_mode, approved_by, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    entry.audit_id,
                    entry.timestamp.isoformat(),
                    entry.device_serial,
                    entry.account_id,
                    entry.platform.value,
                    entry.task_id,
                    entry.task_category.value,
                    entry.agent_name,
                    entry.constitution_version,
                    entry.rule_triggered,
                    entry.input_summary,
                    entry.output_summary,
                    entry.confidence,
                    entry.approval_mode.value,
                    entry.approved_by,
                    entry.status,
                ),
            )
        return entry

    def query(
        self,
        *,
        account_id: str | None = None,
        device_serial: str | None = None,
        platform: SocialPlatform | None = None,
        task_category: TaskCategory | None = None,
        status: str | None = None,
        limit: int = 100,
    ) -> list[AuditLogEntry]:
        clauses: list[str] = []
        params: list[object] = []
        if account_id:
            clauses.append("account_id = ?")
            params.append(account_id)
        if device_serial:
            clauses.append("device_serial = ?")
            params.append(device_serial)
        if platform:
            clauses.append("platform = ?")
            params.append(platform.value)
        if task_category:
            clauses.append("task_category = ?")
            params.append(task_category.value)
        if status:
            clauses.append("status = ?")
            params.append(status)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        safe_limit = max(1, min(500, limit))
        sql = (
            f"SELECT * FROM audit_ledger {where_sql} "
            "ORDER BY timestamp DESC, rowid DESC LIMIT ?"
        )
        params.append(safe_limit)

        with self._lock, self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()

        return [
            AuditLogEntry(
                audit_id=row["audit_id"],
                timestamp=datetime.fromisoformat(row["timestamp"]),
                device_serial=row["device_serial"],
                account_id=row["account_id"],
                platform=SocialPlatform(row["platform"]),
                task_id=row["task_id"],
                task_category=TaskCategory(row["task_category"]),
                agent_name=row["agent_name"],
                constitution_version=int(row["constitution_version"]),
                rule_triggered=row["rule_triggered"],
                input_summary=row["input_summary"],
                output_summary=row["output_summary"],
                confidence=float(row["confidence"]),
                approval_mode=ApprovalMode(row["approval_mode"]),
                approved_by=row["approved_by"],
                status=row["status"],
            )
            for row in rows
        ]


class AccountCircuitBreaker:
    """Three-condition circuit breaker strictly requiring human operator confirmation to reset."""

    def __init__(
        self,
        storage_path: Path | None = None,
        ledger: AttributionAuditLedger | None = None,
    ) -> None:
        self._path = storage_path or _DEFAULT_BREAKER_JSON
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._ledger = ledger
        self._lock = threading.Lock()

    def _load_all(self) -> dict[str, CircuitBreakerStatus]:
        if not self._path.is_file():
            return {}
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                return {}
            return {
                acc_id: CircuitBreakerStatus.model_validate(val)
                for acc_id, val in raw.items()
            }
        except (json.JSONDecodeError, ValueError):
            return {}

    def _save_all(self, data: dict[str, CircuitBreakerStatus]) -> None:
        serializable = {k: v.model_dump(mode="json") for k, v in data.items()}
        self._path.write_text(
            json.dumps(serializable, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def get_status(self, account_id: str) -> CircuitBreakerStatus:
        with self._lock:
            all_states = self._load_all()
            return all_states.get(account_id, CircuitBreakerStatus(account_id=account_id))

    def list_statuses(self, account_ids: list[str] | None = None) -> list[CircuitBreakerStatus]:
        with self._lock:
            all_states = self._load_all()
            if account_ids is None:
                return list(all_states.values())
            return [
                all_states.get(acc_id, CircuitBreakerStatus(account_id=acc_id))
                for acc_id in account_ids
            ]

    def record_execution_failure(
        self,
        account_id: str,
        platform: SocialPlatform,
        detail: str,
        device_serial: str = "unbound",
    ) -> CircuitBreakerStatus:
        with self._lock:
            all_states = self._load_all()
            cur = all_states.get(account_id, CircuitBreakerStatus(account_id=account_id))
            next_failures = cur.consecutive_failures + 1
            if next_failures >= 2 and cur.state == CircuitBreakerStateEnum.HEALTHY:
                cur = cur.model_copy(
                    update={
                        "state": CircuitBreakerStateEnum.PUBLISH_PAUSED,
                        "consecutive_failures": next_failures,
                        "trip_reason": CircuitTripReason.CONSECUTIVE_FAILURES,
                        "trip_detail": f"连续 {next_failures} 次执行失败: {detail}",
                        "tripped_at": datetime.now(UTC),
                        "requires_manual_reset": True,
                    }
                )
                tripped_now = True
            else:
                cur = cur.model_copy(update={"consecutive_failures": next_failures})
                tripped_now = False
            all_states[account_id] = cur
            self._save_all(all_states)

        if tripped_now and self._ledger:
            self._ledger.record(
                AuditLogCreateRequest(
                    device_serial=device_serial,
                    account_id=account_id,
                    platform=platform,
                    task_id=f"breaker_trip_{uuid4().hex[:8]}",
                    task_category=TaskCategory.PUBLISH,
                    agent_name="AccountCircuitBreaker",
                    rule_triggered="consecutive_failures>=2",
                    input_summary=detail,
                    output_summary="触发熔断：暂停发布队列，等待人工确认复位",
                    status="circuit_tripped",
                )
            )
        return cur

    def record_execution_success(self, account_id: str) -> CircuitBreakerStatus:
        """Clears failure count ONLY when healthy; never auto-recovers a tripped breaker."""
        with self._lock:
            all_states = self._load_all()
            cur = all_states.get(account_id, CircuitBreakerStatus(account_id=account_id))
            if cur.state == CircuitBreakerStateEnum.HEALTHY and not cur.requires_manual_reset:
                cur = cur.model_copy(update={"consecutive_failures": 0})
                all_states[account_id] = cur
                self._save_all(all_states)
            return cur

    def trip(
        self,
        account_id: str,
        platform: SocialPlatform,
        req: CircuitBreakerTripRequest,
    ) -> CircuitBreakerStatus:
        if (
            req.reason == CircuitTripReason.METRICS_DROP_40PCT
            and req.metrics_drop_pct is not None
            and req.metrics_drop_pct <= 40.0
        ):
            return self.get_status(account_id)

        if req.reason in (
            CircuitTripReason.CAPTCHA_OR_WARNING,
            CircuitTripReason.MANUAL_EMERGENCY,
        ):
            target_state = CircuitBreakerStateEnum.FULL_LOCKED
        elif req.reason == CircuitTripReason.CONSECUTIVE_FAILURES:
            target_state = CircuitBreakerStateEnum.PUBLISH_PAUSED
        else:
            target_state = CircuitBreakerStateEnum.AUTO_INTERACTION_PAUSED

        with self._lock:
            all_states = self._load_all()
            cur = all_states.get(account_id, CircuitBreakerStatus(account_id=account_id))
            # Escalate severity if already tripped to a harsher lock
            if cur.state == CircuitBreakerStateEnum.FULL_LOCKED:
                target_state = CircuitBreakerStateEnum.FULL_LOCKED
            updated = cur.model_copy(
                update={
                    "state": target_state,
                    "consecutive_failures": max(
                        cur.consecutive_failures,
                        2 if req.reason == CircuitTripReason.CONSECUTIVE_FAILURES else 1,
                    ),
                    "trip_reason": req.reason,
                    "trip_detail": req.detail,
                    "tripped_at": datetime.now(UTC),
                    "requires_manual_reset": True,
                }
            )
            all_states[account_id] = updated
            self._save_all(all_states)

        if self._ledger:
            self._ledger.record(
                AuditLogCreateRequest(
                    device_serial=req.device_serial,
                    account_id=account_id,
                    platform=platform,
                    task_id=f"breaker_trip_{uuid4().hex[:8]}",
                    task_category=TaskCategory.MAINTENANCE,
                    agent_name="AccountCircuitBreaker",
                    rule_triggered=req.reason.value,
                    input_summary=req.detail,
                    output_summary=f"账号进入熔断状态 [{target_state.value}]，严禁自动恢复",
                    status="circuit_tripped",
                )
            )
        return updated

    def is_action_allowed(
        self,
        account_id: str,
        task_category: TaskCategory,
        approval_mode: ApprovalMode,
    ) -> tuple[bool, str]:
        st = self.get_status(account_id)
        if st.state == CircuitBreakerStateEnum.HEALTHY and not st.requires_manual_reset:
            return (True, "ok")
        if st.state == CircuitBreakerStateEnum.FULL_LOCKED:
            return (
                False,
                f"账号已触发全流程紧急熔断 ({st.trip_detail})，强制纯人工接管，需人工确认复位。",
            )
        if (
            st.state == CircuitBreakerStateEnum.PUBLISH_PAUSED
            and task_category == TaskCategory.PUBLISH
        ):
            return (
                False,
                f"发布队列已熔断暂停 ({st.trip_detail})，需人工排查确认复位。",
            )
        if (
            st.state == CircuitBreakerStateEnum.AUTO_INTERACTION_PAUSED
            and approval_mode == ApprovalMode.CONTROLLED_AUTO
        ):
            return (
                False,
                f"近7日数据下滑超阈值 ({st.trip_detail})，自动互动已暂停，仅允许人工审批操作。",
            )
        return (True, "ok")

    def manual_reset(
        self,
        account_id: str,
        platform: SocialPlatform,
        req: CircuitBreakerResetRequest,
        device_serial: str = "unbound",
    ) -> CircuitBreakerStatus:
        operator = req.operator_name.strip()
        reason = req.reason.strip()
        if not operator or len(reason) < 2:
            raise ValueError("人工复位必须填写有效的操作人姓名与排查原因说明。")

        now = datetime.now(UTC)
        with self._lock:
            all_states = self._load_all()
            cur = all_states.get(account_id, CircuitBreakerStatus(account_id=account_id))
            prev_state = cur.state.value
            reset_status = CircuitBreakerStatus(
                account_id=account_id,
                state=CircuitBreakerStateEnum.HEALTHY,
                consecutive_failures=0,
                trip_reason=None,
                trip_detail=None,
                tripped_at=None,
                requires_manual_reset=False,
                last_reset_by=operator,
                last_reset_reason=reason,
                last_reset_at=now,
            )
            all_states[account_id] = reset_status
            self._save_all(all_states)

        if self._ledger:
            self._ledger.record(
                AuditLogCreateRequest(
                    device_serial=device_serial,
                    account_id=account_id,
                    platform=platform,
                    task_id=f"breaker_reset_{uuid4().hex[:8]}",
                    task_category=TaskCategory.MAINTENANCE,
                    agent_name="HumanSupervisor",
                    rule_triggered="manual_circuit_reset",
                    input_summary=f"原状态: {prev_state} | 排查说明: {reason}",
                    output_summary="人工确认复位成功，熔断器恢复 HEALTHY",
                    approval_mode=ApprovalMode.MANUAL_APPROVAL,
                    approved_by=operator,
                    status="circuit_breaker_manual_reset",
                )
            )
        return reset_status
