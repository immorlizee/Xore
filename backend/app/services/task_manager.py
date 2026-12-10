"""Async task orchestrator integrating FallbackControlEngine and ActionMemoryStore."""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime

from app.api.ws import broadcast_action_event
from app.devices.adb import ADBManager
from app.devices.transport import TransportManager
from app.engines.base import ControlEngine
from app.engines.fallback import FallbackControlEngine
from app.engines.fast_planner import FastTreePlannerEngine
from app.engines.mobilerun import MobilerunEngine
from app.engines.uitars import UITarsEngine
from app.schemas.action import (
    ActionEvent,
    ActionType,
    EngineMode,
    TaskRequest,
    TaskResponse,
    TaskStatus,
)
from app.services.memory_store import ActionMemoryStore


@dataclass
class ManagedTask:
    task_id: str
    request: TaskRequest
    effective_request: TaskRequest
    status: TaskStatus
    created_at: datetime
    updated_at: datetime
    app_package: str = "global"
    memory_hits: int = 0
    events: list[ActionEvent] = field(default_factory=list)
    error: str | None = None
    asyncio_task: asyncio.Task[None] | None = None

    def to_response(self) -> TaskResponse:
        return TaskResponse(
            task_id=self.task_id,
            device_serial=self.request.device_serial,
            instruction=self.request.instruction,
            engine=str(self.request.engine),
            status=self.status,
            memory_hits=self.memory_hits,
            created_at=self.created_at,
        )


class TaskManager:
    """Manages AI control task lifecycle, memory retrieval/archiving, and WS broadcasts."""

    def __init__(
        self,
        engine: ControlEngine | None = None,
        memory_store: ActionMemoryStore | None = None,
        adb: ADBManager | None = None,
        transport: TransportManager | None = None,
    ) -> None:
        self._adb = adb or ADBManager()
        self._transport = transport
        self._memory_store = memory_store or ActionMemoryStore()
        self._engine: ControlEngine = engine or FallbackControlEngine(
            primary=MobilerunEngine(adb=self._adb),
            fallback=UITarsEngine(adb=self._adb, transport=self._transport),
            fast_planner=FastTreePlannerEngine(
                adb=self._adb,
                transport=self._transport,
                memory_store=self._memory_store,
            ),
        )
        self._tasks: dict[str, ManagedTask] = {}

    @property
    def engine(self) -> ControlEngine:
        return self._engine

    @property
    def memory_store(self) -> ActionMemoryStore:
        return self._memory_store

    def list_tasks(self, device_serial: str | None = None) -> list[TaskResponse]:
        items = list(self._tasks.values())
        if device_serial:
            items = [t for t in items if t.request.device_serial == device_serial]
        items.sort(key=lambda t: t.created_at, reverse=True)
        return [t.to_response() for t in items]

    def get_task(self, task_id: str) -> ManagedTask | None:
        return self._tasks.get(task_id)

    async def start_task(self, request: TaskRequest) -> TaskResponse:
        # Stop any currently running task on the same device to avoid conflicting inputs
        for existing in list(self._tasks.values()):
            if (
                existing.request.device_serial == request.device_serial
                and existing.status == TaskStatus.RUNNING
            ):
                await self.stop_task(existing.task_id)

        app_pkg = (
            await asyncio.to_thread(self._adb.get_foreground_package, request.device_serial)
            or "global"
        )
        effective_request = request
        memory_hits = 0

        if request.use_memory:
            matched = await asyncio.to_thread(
                self._memory_store.search_relevant,
                request.instruction,
                app_pkg,
            )
            if matched:
                memory_hits = len(matched)
                await asyncio.to_thread(
                    self._memory_store.record_hits, [m.memory_id for m in matched]
                )
                context_block = self._memory_store.format_prompt_context(matched)
                effective_request = request.model_copy(
                    update={"prompt_override": f"{request.instruction}\n\n{context_block}"}
                )

        now = datetime.now(UTC)
        task_id = f"task-{uuid.uuid4().hex[:8]}"
        managed = ManagedTask(
            task_id=task_id,
            request=request,
            effective_request=effective_request,
            status=TaskStatus.RUNNING,
            created_at=now,
            updated_at=now,
            app_package=app_pkg,
            memory_hits=memory_hits,
        )
        self._tasks[task_id] = managed
        managed.asyncio_task = asyncio.create_task(self._execute(managed))
        return managed.to_response()

    async def _execute(self, managed: ManagedTask) -> None:
        try:
            if managed.memory_hits > 0:
                mem_event = ActionEvent(
                    task_id=managed.task_id,
                    device_serial=managed.request.device_serial,
                    step=0,
                    action_type=ActionType.THINK,
                    description=(
                        f"[记忆命中] 已检索并注入 {managed.memory_hits} 条历史成功操作经验 "
                        f"(应用: {managed.app_package})"
                    ),
                    timestamp=datetime.now(UTC),
                )
                managed.events.append(mem_event)
                await broadcast_action_event(mem_event)

            saw_error = False
            async for event in self._engine.run_task(managed.task_id, managed.effective_request):
                if managed.status == TaskStatus.STOPPED:
                    break
                managed.events.append(event)
                managed.updated_at = datetime.now(UTC)
                await broadcast_action_event(event)
                if event.action_type == ActionType.ERROR:
                    saw_error = True
                    managed.status = TaskStatus.FAILED
                    managed.error = event.description

            if not saw_error and managed.status == TaskStatus.RUNNING:
                used_uitars = managed.request.engine == EngineMode.UI_TARS or any(
                    ev.description.startswith("[UI-TARS]") for ev in managed.events
                )
                engine_used = "ui_tars" if used_uitars else "mobilerun"
                await asyncio.to_thread(
                    self._memory_store.record_success,
                    managed.request.instruction,
                    managed.events,
                    managed.app_package,
                    engine_used,
                )
                if managed.status == TaskStatus.RUNNING:
                    managed.status = TaskStatus.COMPLETED
                    managed.updated_at = datetime.now(UTC)
        except asyncio.CancelledError:
            managed.status = TaskStatus.STOPPED
            managed.updated_at = datetime.now(UTC)
            stop_event = ActionEvent(
                task_id=managed.task_id,
                device_serial=managed.request.device_serial,
                step=len(managed.events),
                action_type=ActionType.DONE,
                description="任务已急停",
                timestamp=managed.updated_at,
            )
            managed.events.append(stop_event)
            await broadcast_action_event(stop_event)
        except Exception as exc:
            managed.status = TaskStatus.FAILED
            managed.error = str(exc)
            managed.updated_at = datetime.now(UTC)
            err_event = ActionEvent(
                task_id=managed.task_id,
                device_serial=managed.request.device_serial,
                step=len(managed.events),
                action_type=ActionType.ERROR,
                description=f"任务执行异常: {exc}",
                timestamp=managed.updated_at,
            )
            managed.events.append(err_event)
            await broadcast_action_event(err_event)

    async def stop_task(self, task_id: str) -> TaskResponse | None:
        managed = self._tasks.get(task_id)
        if managed is None:
            return None

        if managed.status == TaskStatus.RUNNING:
            managed.status = TaskStatus.STOPPED
            managed.updated_at = datetime.now(UTC)

        await self._engine.stop_task(task_id)
        if managed.asyncio_task and not managed.asyncio_task.done():
            managed.asyncio_task.cancel()
            try:
                await managed.asyncio_task
            except asyncio.CancelledError:
                pass
        return managed.to_response()

    async def send_hint(self, task_id: str, hint: str) -> ActionEvent | None:
        """Send a live human hint to a running task and broadcast it to the action stream."""
        managed = self._tasks.get(task_id)
        if managed is None or managed.status != TaskStatus.RUNNING:
            return None

        delivered = await self._engine.send_hint(task_id, hint)
        now = datetime.now(UTC)
        hint_event = ActionEvent(
            task_id=managed.task_id,
            device_serial=managed.request.device_serial,
            step=len(managed.events),
            action_type=ActionType.HINT,
            description=f"人工提示{'（已注入引擎）' if delivered else '（已记录）'}：{hint}",
            text=hint,
            timestamp=now,
        )
        managed.events.append(hint_event)
        managed.updated_at = now
        await broadcast_action_event(hint_event)
        return hint_event
