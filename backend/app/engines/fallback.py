"""Serial fallback orchestrator: Mobilerun primary -> UI-TARS fallback on failure only."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime

from app.engines.base import ControlEngine
from app.engines.mobilerun import MobilerunEngine
from app.engines.uitars import UITarsEngine
from app.schemas.action import ActionEvent, ActionType, EngineMode, TaskRequest


class FallbackControlEngine(ControlEngine):
    """Routes `mobilerun`, `ui_tars`, and `auto` (strictly serial fallback, NEVER parallel)."""

    name = "auto"

    def __init__(
        self,
        primary: ControlEngine | None = None,
        fallback: ControlEngine | None = None,
        fast_planner: ControlEngine | None = None,
    ) -> None:
        self._primary = primary or MobilerunEngine()
        self._fallback = fallback or UITarsEngine()
        self._fast_planner = fast_planner
        self._stopped_tasks: set[str] = set()
        self._active_engine_by_task: dict[str, ControlEngine] = {}

    @property
    def primary(self) -> ControlEngine:
        return self._primary

    @property
    def fallback(self) -> ControlEngine:
        return self._fallback

    async def check_ready(self, device_serial: str) -> tuple[bool, str]:
        p_ok, p_msg = await self._primary.check_ready(device_serial)
        if p_ok:
            return True, p_msg
        f_ok, f_msg = await self._fallback.check_ready(device_serial)
        if f_ok:
            return True, f"Mobilerun 未就绪 ({p_msg})，可由 UI-TARS 兜底 ({f_msg})"
        return False, f"主引擎与兜底引擎均未就绪: {p_msg} | {f_msg}"

    async def run_task(self, task_id: str, request: TaskRequest) -> AsyncIterator[ActionEvent]:
        mode = EngineMode(request.engine)

        if task_id in self._stopped_tasks:
            self._stopped_tasks.discard(task_id)
            yield ActionEvent(
                task_id=task_id,
                device_serial=request.device_serial,
                step=0,
                action_type=ActionType.DONE,
                description="任务启动前已收到急停指令。",
                timestamp=datetime.now(UTC),
            )
            return

        try:
            if mode == EngineMode.MOBILERUN:
                self._active_engine_by_task[task_id] = self._primary
                async for ev in self._primary.run_task(task_id, request):
                    yield ev
                return

            if mode == EngineMode.UI_TARS:
                self._active_engine_by_task[task_id] = self._fallback
                async for ev in self._fallback.run_task(task_id, request):
                    yield ev
                return

            # EngineMode.AUTO: run fast pruned-tree planner (or primary) first;
            # escalate to UI-TARS on dynamic threshold / stagnation / primary ERROR.
            auto_primary = self._fast_planner or self._primary
            self._active_engine_by_task[task_id] = auto_primary
            last_step = 0
            primary_error_reason: str | None = None

            try:
                async for ev in auto_primary.run_task(task_id, request):
                    last_step = max(last_step, ev.step)
                    if ev.action_type == ActionType.ERROR:
                        primary_error_reason = ev.description
                        break
                    yield ev
            except Exception as exc:
                primary_error_reason = str(exc)

            if primary_error_reason is None or task_id in self._stopped_tasks:
                if task_id in self._stopped_tasks and primary_error_reason is not None:
                    yield ActionEvent(
                        task_id=task_id,
                        device_serial=request.device_serial,
                        step=last_step + 1,
                        action_type=ActionType.DONE,
                        description="任务已急停。",
                        timestamp=datetime.now(UTC),
                    )
                return

            # Suppress raw primary ERROR so frontend does not prematurely reset aiRunning=false
            last_step += 1
            yield ActionEvent(
                task_id=task_id,
                device_serial=request.device_serial,
                step=last_step,
                action_type=ActionType.THINK,
                description=(
                    f"[视觉兜底接管] {primary_error_reason} → "
                    "正在串行兜底切换至视觉引擎 (768px 极速流)..."
                ),
                timestamp=datetime.now(UTC),
            )

            if task_id in self._stopped_tasks:
                yield ActionEvent(
                    task_id=task_id,
                    device_serial=request.device_serial,
                    step=last_step + 1,
                    action_type=ActionType.DONE,
                    description="任务已急停。",
                    timestamp=datetime.now(UTC),
                )
                return

            self._active_engine_by_task[task_id] = self._fallback
            remaining_steps = max(5, request.max_steps - last_step)
            fallback_req = request.model_copy(
                update={"engine": EngineMode.UI_TARS, "max_steps": remaining_steps}
            )
            async for fb_ev in self._fallback.run_task(task_id, fallback_req):
                yield fb_ev.model_copy(update={"step": last_step + max(1, fb_ev.step)})
        finally:
            self._active_engine_by_task.pop(task_id, None)
            self._stopped_tasks.discard(task_id)

    async def stop_task(self, task_id: str) -> bool:
        self._stopped_tasks.add(task_id)
        active = self._active_engine_by_task.get(task_id)
        if active is not None:
            await active.stop_task(task_id)
        else:
            if self._fast_planner is not None:
                await self._fast_planner.stop_task(task_id)
            await self._primary.stop_task(task_id)
            await self._fallback.stop_task(task_id)
        return True

    async def send_hint(self, task_id: str, hint: str) -> bool:
        active = self._active_engine_by_task.get(task_id)
        if active is None:
            return False
        return await active.send_hint(task_id, hint)
