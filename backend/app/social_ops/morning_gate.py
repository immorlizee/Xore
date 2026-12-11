"""Morning Selection Gate & Human-in-the-Loop Release Checkpoint (Phase D / D4).

Coordinates Human Decision Gate #1:
1. Picks Top 2~3 candidate topics sorted by 4D score from sandbox `sources/signals.json`;
2. Packages into an immutable `MorningGateBatch` and pushes to Feishu/DingTalk/Telegram;
3. Parses operator replies ("1", "2", "1,2", "放行1", "跳过") to approve topics for production;
4. Updates signal status to `approved_for_production` or `skipped` in sandbox;
5. Records the complete decision audit trail in `AttributionAuditLedger`.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from app.schemas.social_ops import (
    ApprovalMode,
    AuditLogCreateRequest,
    CandidateSignal,
    MorningGateBatch,
    MorningGateDecisionRequest,
    MorningGateItem,
    SignalDecisionStatus,
    SocialPlatform,
    TaskCategory,
)
from app.social_ops.audit_breaker import AttributionAuditLedger
from app.social_ops.notifiers import SocialNotifierHub, format_morning_gate_message
from app.social_ops.workspace_sandbox import AccountWorkspaceSandbox

_DEFAULT_DATA_DIR = Path(__file__).resolve().parents[2] / "data"
_DEFAULT_BATCHES_FILE = _DEFAULT_DATA_DIR / "morning_gate_batches.json"


def parse_morning_gate_reply(reply_text: str, max_options: int) -> tuple[str, list[int]]:
    """Parse operator short reply string into `(status, selected_indices)`.

    Supports:
    - `"1"` -> `("approved", [1])`
    - `"2"` -> `("approved", [2])`
    - `"1,2"` or `"1 2"` or `"1和2"` -> `("approved", [1, 2])`
    - `"放行#1"` / `"选择1"` -> `("approved", [1])`
    - `"跳过"` / `"全部跳过"` / `"skip"` / `"0"` -> `("skipped", [])`
    """
    clean = reply_text.strip().lower()
    if not clean:
        raise ValueError("拍板指令不能为空。")

    if any(k in clean for k in ("跳过", "skip", "放弃", "全部跳过", "暂不")):
        return ("skipped", [])

    digits = re.findall(r"\d+", clean)
    if not digits:
        raise ValueError(
            "无法识别的指令：请回复选题序号（如 '1'、'2'、'1,2'）或回复 '跳过' 放弃。"
        )

    matched: list[int] = []
    for d in digits:
        val = int(d)
        if 1 <= val <= max_options:
            if val not in matched:
                matched.append(val)

    if not matched:
        raise ValueError(
            f"序号超出当前选题范围（有效序号 1 ~ {max_options}，输入为 '{reply_text}'）。"
        )

    matched.sort()
    return ("approved", matched)


class MorningSelectionGate:
    """Manages Morning Gate Top 2~3 candidate batches and human release approvals."""

    def __init__(
        self,
        sandbox: AccountWorkspaceSandbox,
        ledger: AttributionAuditLedger,
        notifiers: SocialNotifierHub,
        storage_path: Path | None = None,
    ) -> None:
        self._sandbox = sandbox
        self._ledger = ledger
        self._notifiers = notifiers
        self._path = storage_path or _DEFAULT_BATCHES_FILE
        self._path.parent.mkdir(parents=True, exist_ok=True)

    def _load_all_batches(self) -> dict[str, MorningGateBatch]:
        if not self._path.is_file():
            return {}
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            return {item["batch_id"]: MorningGateBatch.model_validate(item) for item in raw}
        except (json.JSONDecodeError, ValueError):
            return {}

    def _save_all_batches(self, batches: dict[str, MorningGateBatch]) -> None:
        payload = [b.model_dump(mode="json") for b in batches.values()]
        self._path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def list_batches(self, account_id: str | None = None) -> list[MorningGateBatch]:
        batches = list(self._load_all_batches().values())
        if account_id:
            batches = [b for b in batches if b.account_id == account_id]
        batches.sort(key=lambda b: b.created_at, reverse=True)
        return batches

    def get_batch(self, batch_id: str) -> MorningGateBatch | None:
        return self._load_all_batches().get(batch_id)

    def _load_signals(self, account_id: str) -> list[CandidateSignal]:
        try:
            content = self._sandbox.read_text(account_id, "sources/signals.json")
            data = json.loads(content)
            return [CandidateSignal.model_validate(it) for it in data]
        except (FileNotFoundError, json.JSONDecodeError, ValueError):
            return []

    def _save_signals(self, account_id: str, signals: list[CandidateSignal]) -> None:
        payload = [s.model_dump(mode="json") for s in signals]
        self._sandbox.write_text(
            account_id,
            "sources/signals.json",
            json.dumps(payload, ensure_ascii=False, indent=2),
            actor="agent",
        )

    def generate_and_push_batch(
        self,
        account_id: str,
        platform: SocialPlatform,
        display_name: str,
        max_items: int = 3,
    ) -> MorningGateBatch:
        """Extract Top 2~3 high-score signals, build MorningGateBatch and push IM notification."""
        all_signals = self._load_signals(account_id)
        # Filter signals queued for gate
        candidates = [
            s
            for s in all_signals
            if s.status == SignalDecisionStatus.QUEUED_FOR_GATE and s.score_card is not None
        ]

        if not candidates:
            # Fallback 1: take signals with highest score that are not hard vetoed
            candidates = [
                s
                for s in all_signals
                if s.score_card is not None and not s.score_card.hard_vetoed
            ]

        items: list[MorningGateItem] = []
        if not candidates:
            # Fallback 2: generate from built-in hot topics so morning gate always has items
            from app.social_ops.collector import _BUILTIN_HOT_TOPICS

            hot_list = _BUILTIN_HOT_TOPICS.get(platform, [])
            for h_idx, (h_title, _h_desc, _) in enumerate(hot_list[:max_items], start=1):
                items.append(
                    MorningGateItem(
                        option_index=h_idx,
                        signal_id=f"sig_builtin_hot_{h_idx}",
                        title=h_title,
                        total_score=8.2,
                        recommend_reason="全网实时热点精选选题",
                        suggested_angles=[f"从真实使用体验与避坑切入《{h_title[:20]}》"],
                        source_name=f"{platform.value}全网趋势热榜",
                        approved=False,
                    )
                )
        else:
            # Sort descending by total score
            candidates.sort(
                key=lambda s: s.score_card.total_score if s.score_card else 0.0,
                reverse=True,
            )
            selected_sigs = candidates[: min(5, max(1, max_items))]

            for idx, sig in enumerate(selected_sigs, start=1):
                sc = sig.score_card
                items.append(
                    MorningGateItem(
                        option_index=idx,
                        signal_id=sig.signal_id,
                        title=sig.title,
                        total_score=sc.total_score if sc else 7.5,
                        recommend_reason=sc.verdict_reason if sc else "高相关性选题",
                        suggested_angles=sc.suggested_angles if sc else [],
                        source_name=sig.source_name,
                        approved=False,
                    )
                )

        batch_id = f"gate_{uuid4().hex[:8]}"
        batch = MorningGateBatch(
            batch_id=batch_id,
            account_id=account_id,
            platform=platform,
            display_name=display_name,
            items=items,
            status="waiting_human",
        )

        # Send IM notification
        msg_text = format_morning_gate_message(batch)
        results = self._notifiers.send_message(msg_text)
        channels = [r.channel for r in results if r.delivered]
        batch.notified_channels = channels

        # Save batch
        batches = self._load_all_batches()
        batches[batch_id] = batch
        self._save_all_batches(batches)

        # Record in ledger
        self._ledger.record(
            AuditLogCreateRequest(
                device_serial="unbound",
                account_id=account_id,
                platform=platform,
                task_id=f"gate_push_{batch_id}",
                task_category=TaskCategory.COLLECT_SIGNAL,
                agent_name="MorningSelectionGate",
                rule_triggered="morning_gate_pushed",
                input_summary=f"为账号 {display_name} 遴选并推送 Top {len(items)} 晨间选题",
                output_summary=(
                    f"已生成批次 {batch_id}，"
                    f"推送渠道: {', '.join(channels) or '本地工作台'}"
                ),
                confidence=1.0,
                approval_mode=ApprovalMode.MANUAL_APPROVAL,
                status="waiting_human",
            )
        )
        return batch

    def apply_decision(
        self,
        batch_id: str,
        req: MorningGateDecisionRequest,
    ) -> MorningGateBatch:
        """Apply human operator decision to release or skip candidate topics in the batch."""
        batches = self._load_all_batches()
        if batch_id not in batches:
            raise KeyError(f"晨间选题批次不存在: {batch_id}")

        batch = batches[batch_id]
        if batch.status != "waiting_human":
            raise ValueError(
                f"该批次已完成决策（状态为 {batch.status}，决策人: {batch.decided_by}）。"
            )

        status, indices = parse_morning_gate_reply(req.reply_text, len(batch.items))

        # Update items approval flag
        updated_items: list[MorningGateItem] = []
        approved_sig_ids: set[str] = set()
        skipped_sig_ids: set[str] = set()

        for it in batch.items:
            is_approved = it.option_index in indices
            updated_items.append(it.model_copy(update={"approved": is_approved}))
            if is_approved:
                approved_sig_ids.add(it.signal_id)
            else:
                skipped_sig_ids.add(it.signal_id)

        # Update underlying signals in sandbox
        all_signals = self._load_signals(batch.account_id)
        sig_map = {s.signal_id: s for s in all_signals}
        for sig_id in approved_sig_ids:
            if sig_id in sig_map:
                sig_map[sig_id] = sig_map[sig_id].model_copy(
                    update={
                        "status": SignalDecisionStatus.APPROVED_FOR_PRODUCTION,
                        "decided_by": req.operator_name,
                        "decided_at": datetime.now(UTC),
                    }
                )
        for sig_id in skipped_sig_ids:
            if sig_id in sig_map:
                sig_map[sig_id] = sig_map[sig_id].model_copy(
                    update={
                        "status": SignalDecisionStatus.SKIPPED,
                        "decided_by": req.operator_name,
                        "decided_at": datetime.now(UTC),
                    }
                )
        self._save_signals(batch.account_id, list(sig_map.values()))

        # Update batch record
        decided_batch = batch.model_copy(
            update={
                "status": status,
                "items": updated_items,
                "selected_indices": indices,
                "operator_reply": req.reply_text,
                "decided_by": req.operator_name,
                "decided_at": datetime.now(UTC),
            }
        )
        batches[batch_id] = decided_batch
        self._save_all_batches(batches)

        # Log human decision event in AttributionAuditLedger
        self._ledger.record(
            AuditLogCreateRequest(
                device_serial="unbound",
                account_id=batch.account_id,
                platform=batch.platform,
                task_id=f"gate_decide_{batch_id}",
                task_category=TaskCategory.PUBLISH,
                agent_name="MorningSelectionGate",
                rule_triggered="morning_gate_human_decision",
                input_summary=f"操作人 [{req.operator_name}] 回复拍板指令: '{req.reply_text}'",
                output_summary=(
                    f"决策状态: {status}，放行序号: {indices}，"
                    f"放行信号: {list(approved_sig_ids)}"
                ),
                confidence=1.0,
                approval_mode=ApprovalMode.MANUAL_APPROVAL,
                approved_by=req.operator_name,
                status="approved" if status == "approved" else "skipped",
            )
        )
        return decided_batch
