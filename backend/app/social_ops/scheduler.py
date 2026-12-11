"""Decoupled SocialAccount registry & TimeSlotMutex single/multi-device staggered scheduler."""

from __future__ import annotations

import json
import re
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from app.schemas.social_ops import (
    AccountApprovalModesUpdateRequest,
    AccountBindingUpdateRequest,
    AccountDeviceBinding,
    ApprovalMode,
    CircuitBreakerStateEnum,
    SchedulerStatus,
    SlotCheckResponse,
    SocialAccount,
    SocialAccountCreateRequest,
    SocialAccountUpdateRequest,
    TaskCategory,
    TimeSlotRule,
    default_approval_modes,
)
from app.social_ops.audit_breaker import AccountCircuitBreaker
from app.social_ops.constitution import ConstitutionStore
from app.social_ops.workspace_sandbox import AccountWorkspaceSandbox

_DATA_DIR = Path(__file__).resolve().parents[2] / "data"
_DEFAULT_ACCOUNTS_JSON = _DATA_DIR / "social_accounts.json"
_DEFAULT_SCHEDULER_JSON = _DATA_DIR / "social_scheduler.json"


def _hhmm_to_minutes(hhmm: str) -> int:
    h_str, m_str = hhmm.split(":", 1)
    h = int(h_str)
    m = int(m_str)
    if not (0 <= h <= 23 and 0 <= m <= 59):
        raise ValueError(f"非法时间格式: {hhmm}")
    return h * 60 + m


def _slots_overlap(a_start: str, a_end: str, b_start: str, b_end: str) -> bool:
    s1, e1 = _hhmm_to_minutes(a_start), _hhmm_to_minutes(a_end)
    s2, e2 = _hhmm_to_minutes(b_start), _hhmm_to_minutes(b_end)
    if e1 <= s1 or e2 <= s2:
        raise ValueError("单个排班时间片必须满足结束时间晚于开始时间（同日时间片）。")
    return max(s1, s2) < min(e1, e2)


class SocialAccountRegistry:
    """Manages SocialAccount entities decoupled from physical device serials."""

    def __init__(
        self,
        storage_path: Path | None = None,
        sandbox: AccountWorkspaceSandbox | None = None,
        constitution_store: ConstitutionStore | None = None,
    ) -> None:
        self._path = storage_path or _DEFAULT_ACCOUNTS_JSON
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._sandbox = sandbox or AccountWorkspaceSandbox()
        self._constitutions = constitution_store or ConstitutionStore(self._sandbox)
        self._lock = threading.Lock()

    def _load(self) -> dict[str, SocialAccount]:
        if not self._path.is_file():
            return {}
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            if not isinstance(raw, list):
                return {}
            accounts = [SocialAccount.model_validate(item) for item in raw]
            return {acc.account_id: acc for acc in accounts}
        except (json.JSONDecodeError, ValueError):
            return {}

    def _save(self, accounts: dict[str, SocialAccount]) -> None:
        payload = [acc.model_dump(mode="json") for acc in accounts.values()]
        self._path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def list_accounts(self) -> list[SocialAccount]:
        with self._lock:
            return list(self._load().values())

    def get_account(self, account_id: str) -> SocialAccount:
        with self._lock:
            accounts = self._load()
            if account_id not in accounts:
                raise KeyError(f"社媒账号不存在: {account_id}")
            return accounts[account_id]

    def _validate_device_exclusivity(
        self,
        accounts: dict[str, SocialAccount],
        target_account_id: str,
        device_serial: str | None,
        exclusive_dedicated: bool,
    ) -> None:
        if not device_serial:
            return
        peers = [
            acc
            for acc in accounts.values()
            if acc.account_id != target_account_id
            and acc.enabled
            and acc.binding.device_serial == device_serial
        ]
        if not peers:
            return
        if exclusive_dedicated:
            peer_ids = ", ".join(p.account_id for p in peers)
            raise ValueError(
                f"设备 {device_serial} 当前已绑定账号 [{peer_ids}]，"
                "无法直接设为专机专用独占，请先解绑其他账号或关闭独占采用错峰复用。"
            )
        for peer in peers:
            if peer.binding.exclusive_dedicated:
                raise ValueError(
                    f"设备 {device_serial} 已被账号 [{peer.account_id}] 设为专机专用独占。"
                )

    def create_account(self, req: SocialAccountCreateRequest) -> SocialAccount:
        slug_base = re.sub(r"[^a-zA-Z0-9_-]", "", req.handle)[:18] or "acct"
        account_id = req.account_id or f"{req.platform.value}_{slug_base}_{uuid4().hex[:6]}"
        self._sandbox.validate_account_id(account_id)

        with self._lock:
            accounts = self._load()
            if account_id in accounts:
                raise ValueError(f"账号 ID 已存在: {account_id}")
            self._validate_device_exclusivity(
                accounts,
                account_id,
                req.device_serial,
                req.exclusive_dedicated,
            )

            ws_root = self._sandbox.ensure_workspace(account_id)
            const = self._constitutions.load_or_create(
                account_id,
                display_name=req.display_name,
                platform=req.platform,
                niche=req.niche,
            )
            now = datetime.now(UTC)
            account = SocialAccount(
                account_id=account_id,
                platform=req.platform,
                handle=req.handle,
                display_name=req.display_name,
                niche=req.niche,
                enabled=True,
                binding=AccountDeviceBinding(
                    device_serial=req.device_serial,
                    exclusive_dedicated=req.exclusive_dedicated,
                ),
                approval_modes=default_approval_modes(),
                workspace_path=str(ws_root),
                constitution_version=const.version,
                created_at=now,
                updated_at=now,
            )
            accounts[account_id] = account
            self._save(accounts)
            return account

    def update_account(self, account_id: str, req: SocialAccountUpdateRequest) -> SocialAccount:
        with self._lock:
            accounts = self._load()
            if account_id not in accounts:
                raise KeyError(f"社媒账号不存在: {account_id}")
            cur = accounts[account_id]
            updates = req.model_dump(exclude_none=True)
            updates["updated_at"] = datetime.now(UTC)
            updated = cur.model_copy(update=updates)
            accounts[account_id] = updated
            self._save(accounts)
            return updated

    def sync_constitution_version(self, account_id: str, version: int) -> SocialAccount:
        with self._lock:
            accounts = self._load()
            if account_id not in accounts:
                raise KeyError(f"社媒账号不存在: {account_id}")
            updated = accounts[account_id].model_copy(
                update={"constitution_version": version, "updated_at": datetime.now(UTC)}
            )
            accounts[account_id] = updated
            self._save(accounts)
            return updated

    def delete_account(self, account_id: str) -> bool:
        with self._lock:
            accounts = self._load()
            if account_id not in accounts:
                return False
            del accounts[account_id]
            self._save(accounts)
            return True

    def update_binding(self, account_id: str, req: AccountBindingUpdateRequest) -> SocialAccount:
        with self._lock:
            accounts = self._load()
            if account_id not in accounts:
                raise KeyError(f"社媒账号不存在: {account_id}")
            self._validate_device_exclusivity(
                accounts,
                account_id,
                req.device_serial,
                req.exclusive_dedicated,
            )
            updated = accounts[account_id].model_copy(
                update={
                    "binding": AccountDeviceBinding(
                        device_serial=req.device_serial,
                        exclusive_dedicated=req.exclusive_dedicated,
                        preferred_display_id=req.preferred_display_id,
                    ),
                    "updated_at": datetime.now(UTC),
                }
            )
            accounts[account_id] = updated
            self._save(accounts)
            return updated

    def update_approval_modes(
        self,
        account_id: str,
        req: AccountApprovalModesUpdateRequest,
    ) -> SocialAccount:
        with self._lock:
            accounts = self._load()
            if account_id not in accounts:
                raise KeyError(f"社媒账号不存在: {account_id}")
            cur = accounts[account_id]
            merged = dict(cur.approval_modes)
            merged.update(req.approval_modes)
            if merged.get(TaskCategory.COMPLAINT_AFTER_SALES) != ApprovalMode.MANUAL_APPROVAL:
                raise ValueError("质疑/投诉/售后承诺永久锁死人工接管。")
            updated = cur.model_copy(
                update={"approval_modes": merged, "updated_at": datetime.now(UTC)}
            )
            accounts[account_id] = updated
            self._save(accounts)
            return updated


class TimeSlotMutexScheduler:
    """Prevents single-device cross-app thrashing while allowing multi-device parallelism."""

    def __init__(
        self,
        storage_path: Path | None = None,
        registry: SocialAccountRegistry | None = None,
        breaker: AccountCircuitBreaker | None = None,
    ) -> None:
        self._path = storage_path or _DEFAULT_SCHEDULER_JSON
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._registry = registry or SocialAccountRegistry()
        self._breaker = breaker or AccountCircuitBreaker()
        self._lock = threading.Lock()
        self._active_locks: dict[str, str] = {}
        self._last_release: dict[str, tuple[str, datetime, int]] = {}

    def _load_persisted(self) -> tuple[bool, list[TimeSlotRule]]:
        if not self._path.is_file():
            return (False, [])
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            paused = bool(raw.get("paused", False))
            slots = [TimeSlotRule.model_validate(item) for item in raw.get("slots", [])]
            return (paused, slots)
        except (json.JSONDecodeError, ValueError):
            return (False, [])

    def _save_persisted(self, paused: bool, slots: list[TimeSlotRule]) -> None:
        payload = {
            "paused": paused,
            "slots": [s.model_dump(mode="json") for s in slots],
        }
        self._path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def set_paused(self, paused: bool) -> SchedulerStatus:
        with self._lock:
            _, slots = self._load_persisted()
            self._save_persisted(paused, slots)
        return self.get_status()

    def update_slots(self, slots: list[TimeSlotRule]) -> SchedulerStatus:
        # Validate no overlapping enabled slots on the same physical device_serial
        enabled_slots = [s for s in slots if s.enabled]
        for idx, slot_a in enumerate(enabled_slots):
            for slot_b in enabled_slots[idx + 1 :]:
                if slot_a.device_serial == slot_b.device_serial and _slots_overlap(
                    slot_a.start_time,
                    slot_a.end_time,
                    slot_b.start_time,
                    slot_b.end_time,
                ):
                    raise ValueError(
                        f"同一设备 ({slot_a.device_serial}) 排班冲突: "
                        f"[{slot_a.account_id} {slot_a.start_time}~{slot_a.end_time}] 与 "
                        f"[{slot_b.account_id} {slot_b.start_time}~{slot_b.end_time}] 重叠。"
                    )
        with self._lock:
            paused, _ = self._load_persisted()
            self._save_persisted(paused, slots)
        return self.get_status()

    def get_status(self) -> SchedulerStatus:
        accounts = self._registry.list_accounts()
        acc_ids = [a.account_id for a in accounts]
        breakers = self._breaker.list_statuses(acc_ids)
        tripped = sum(
            1
            for b in breakers
            if b.state != CircuitBreakerStateEnum.HEALTHY or b.requires_manual_reset
        )
        with self._lock:
            paused, slots = self._load_persisted()
            last_switch = {
                dev: ts.isoformat() for dev, (_, ts, _) in self._last_release.items()
            }
            return SchedulerStatus(
                paused=paused,
                active_locks=dict(self._active_locks),
                last_platform_switch_at=last_switch,
                slots=slots,
                total_accounts=len(accounts),
                tripped_accounts=tripped,
            )

    def check_slot_availability(
        self,
        account_id: str,
        device_serial: str,
        *,
        now_hhmm: str | None = None,
        now_dt: datetime | None = None,
    ) -> SlotCheckResponse:
        cur_dt = now_dt or datetime.now(UTC)
        cur_hhmm = now_hhmm or cur_dt.astimezone().strftime("%H:%M")

        breaker_st = self._breaker.get_status(account_id)
        if breaker_st.state == CircuitBreakerStateEnum.FULL_LOCKED:
            return SlotCheckResponse(
                allowed=False,
                reason=f"账号处于全流程熔断锁死状态 ({breaker_st.trip_detail})",
            )

        with self._lock:
            paused, slots = self._load_persisted()
            if paused:
                return SlotCheckResponse(
                    allowed=False,
                    reason="全局排班守护已暂停（托盘/工作台暂停状态）。",
                )

            holder = self._active_locks.get(device_serial)
            if holder and holder != account_id:
                return SlotCheckResponse(
                    allowed=False,
                    reason=f"单机互斥锁拦截：设备 {device_serial} 当前正由账号 [{holder}] 占用。",
                    active_holder_account_id=holder,
                )

            prev = self._last_release.get(device_serial)
            if prev:
                prev_acc, rel_dt, cooldown_min = prev
                if prev_acc != account_id and cooldown_min > 0:
                    unlock_at = rel_dt + timedelta(minutes=cooldown_min)
                    if cur_dt < unlock_at:
                        rem = int((unlock_at - cur_dt).total_seconds())
                        return SlotCheckResponse(
                            allowed=False,
                            reason=(
                                f"跨平台自然冷却中：设备 {device_serial} 刚结束 [{prev_acc}] 任务，"
                                f"需冷却防频繁切 App（剩余 {rem}s）。"
                            ),
                            cooldown_remaining_seconds=rem,
                        )

            dev_slots = [s for s in slots if s.enabled and s.device_serial == device_serial]
            if dev_slots:
                cur_min = _hhmm_to_minutes(cur_hhmm)
                matching = [
                    s
                    for s in dev_slots
                    if _hhmm_to_minutes(s.start_time) <= cur_min < _hhmm_to_minutes(s.end_time)
                ]
                if not matching:
                    return SlotCheckResponse(
                        allowed=False,
                        reason=(
                            f"当前时间 ({cur_hhmm}) 不在设备 {device_serial} 的已排班活跃时间窗内。"
                        ),
                    )
                if matching[0].account_id != account_id:
                    return SlotCheckResponse(
                        allowed=False,
                        reason=(
                            f"时间片归属拦截：{cur_hhmm} 时段设备 {device_serial} "
                            f"归属账号 [{matching[0].account_id}]。"
                        ),
                        active_holder_account_id=matching[0].account_id,
                    )

        return SlotCheckResponse(allowed=True, reason="排班校验通过，允许获取设备控制权。")

    def acquire_device_slot(
        self,
        account_id: str,
        device_serial: str,
        *,
        now_hhmm: str | None = None,
        now_dt: datetime | None = None,
    ) -> SlotCheckResponse:
        res = self.check_slot_availability(
            account_id,
            device_serial,
            now_hhmm=now_hhmm,
            now_dt=now_dt,
        )
        if res.allowed:
            with self._lock:
                self._active_locks[device_serial] = account_id
        return res

    def release_device_slot(
        self,
        account_id: str,
        device_serial: str,
        *,
        cooldown_minutes: int = 20,
        now_dt: datetime | None = None,
    ) -> None:
        cur_dt = now_dt or datetime.now(UTC)
        with self._lock:
            if self._active_locks.get(device_serial) == account_id:
                del self._active_locks[device_serial]
                self._last_release[device_serial] = (account_id, cur_dt, cooldown_minutes)
