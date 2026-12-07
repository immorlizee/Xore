"""FastAPI HTTP routes for health, ADB devices, AI tasks, engines, and Action Memory."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Query

from app.devices.adb import ADBManager
from app.engines.mobilerun import _detect_llm_env
from app.engines.uitars import detect_uitars_env
from app.schemas.action import (
    ActionEvent,
    EngineStatusInfo,
    TaskHintRequest,
    TaskRequest,
    TaskResponse,
    TaskStatus,
)
from app.schemas.device import DeviceInfo, HealthResponse, PortalStatus
from app.schemas.memory import ActionMemoryEntry, MemoryClearResponse, MemoryDeleteResponse
from app.services.memory_store import ActionMemoryStore
from app.services.task_manager import TaskManager

router = APIRouter(prefix="/api/v1", tags=["v1"])
adb_manager = ADBManager()
memory_store = ActionMemoryStore()
task_manager = TaskManager(memory_store=memory_store, adb=adb_manager)


@router.get("/health", response_model=HealthResponse)
def get_health() -> HealthResponse:
    available = adb_manager.is_available()
    devices = adb_manager.list_devices(include_details=False) if available else []
    return HealthResponse(
        status="ok",
        adb_available=available,
        connected_devices=len(devices),
        timestamp=datetime.now(UTC),
    )


@router.get("/engines", response_model=list[EngineStatusInfo])
def list_engines() -> list[EngineStatusInfo]:
    llm_cfg = _detect_llm_env()
    mr_ready = bool(llm_cfg["provider"])
    ut_cfg = detect_uitars_env()
    ut_ready = bool(ut_cfg["api_base"])

    return [
        EngineStatusInfo(
            engine="auto",
            available=mr_ready or ut_ready,
            provider=llm_cfg["provider"] or ("OpenAI-Vision" if ut_ready else None),
            model=llm_cfg["model"] or ut_cfg["model"],
            detail="主引擎 Mobilerun 优先，失败时自动串行切换至 UI-TARS 纯视觉兜底（禁止并行投票）",
        ),
        EngineStatusInfo(
            engine="mobilerun",
            available=mr_ready,
            provider=llm_cfg["provider"],
            model=llm_cfg["model"],
            detail=(
                f"已配置 {llm_cfg['provider']} / {llm_cfg['model']}"
                if mr_ready
                else "待配置 XORE_LLM_PROVIDER / GEMINI_API_KEY / OPENAI_API_KEY"
            ),
        ),
        EngineStatusInfo(
            engine="ui_tars",
            available=ut_ready,
            provider="OpenAI-Vision" if ut_ready else None,
            model=ut_cfg["model"],
            detail=(
                f"已配置视觉端点 ({ut_cfg['model']})"
                if ut_ready
                else "待配置 XORE_UITARS_API_BASE（仅在无障碍树失效场景作串行兜底）"
            ),
        ),
    ]


@router.get("/devices", response_model=list[DeviceInfo])
def list_devices(
    details: bool = Query(
        default=False,
        description="Fetch resolution, Android version, and Portal status",
    ),
) -> list[DeviceInfo]:
    return adb_manager.list_devices(include_details=details)


@router.get("/devices/{serial}", response_model=DeviceInfo)
def get_device(serial: str) -> DeviceInfo:
    device = adb_manager.get_device(serial, include_details=True)
    if device is None:
        raise HTTPException(status_code=404, detail=f"Device '{serial}' not found.")
    return device


@router.get("/devices/{serial}/portal", response_model=PortalStatus)
def get_device_portal(serial: str) -> PortalStatus:
    device = adb_manager.get_device(serial, include_details=False)
    if device is None:
        raise HTTPException(status_code=404, detail=f"Device '{serial}' not found.")
    return adb_manager.check_portal_status(serial)


@router.post("/tasks", response_model=TaskResponse, status_code=201)
async def create_task(request: TaskRequest) -> TaskResponse:
    try:
        return await task_manager.start_task(request)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/tasks", response_model=list[TaskResponse])
def list_tasks(
    device_serial: str | None = Query(default=None, description="Filter by device serial"),
) -> list[TaskResponse]:
    return task_manager.list_tasks(device_serial=device_serial)


@router.get("/tasks/{task_id}", response_model=TaskResponse)
def get_task(task_id: str) -> TaskResponse:
    managed = task_manager.get_task(task_id)
    if managed is None:
        raise HTTPException(status_code=404, detail=f"Task '{task_id}' not found.")
    return managed.to_response()


@router.get("/tasks/{task_id}/events", response_model=list[ActionEvent])
def get_task_events(task_id: str) -> list[ActionEvent]:
    managed = task_manager.get_task(task_id)
    if managed is None:
        raise HTTPException(status_code=404, detail=f"Task '{task_id}' not found.")
    return managed.events


@router.post("/tasks/{task_id}/hint", response_model=ActionEvent)
async def send_task_hint(task_id: str, payload: TaskHintRequest) -> ActionEvent:
    event = await task_manager.send_hint(task_id, payload.hint)
    if event is None:
        raise HTTPException(
            status_code=404,
            detail=f"Running task '{task_id}' not found.",
        )
    return event


@router.post("/tasks/{task_id}/stop", response_model=TaskResponse)
async def stop_task(task_id: str) -> TaskResponse:
    stopped = await task_manager.stop_task(task_id)
    if stopped is None:
        raise HTTPException(status_code=404, detail=f"Task '{task_id}' not found.")
    return stopped


@router.post("/devices/{serial}/stop", response_model=list[TaskResponse])
async def stop_device_tasks(serial: str) -> list[TaskResponse]:
    stopped: list[TaskResponse] = []
    for task in task_manager.list_tasks(device_serial=serial):
        if task.status == TaskStatus.RUNNING:
            res = await task_manager.stop_task(task.task_id)
            if res is not None:
                stopped.append(res)
    return stopped


@router.get("/memories", response_model=list[ActionMemoryEntry])
def list_memories(
    q: str | None = Query(default=None, description="Keyword search across instructions & steps"),
    app_package: str | None = Query(default=None, description="Filter by Android package name"),
    limit: int = Query(default=50, ge=1, le=200),
) -> list[ActionMemoryEntry]:
    return memory_store.list_memories(query=q, app_package=app_package, limit=limit)


@router.delete("/memories/{memory_id}", response_model=MemoryDeleteResponse)
def delete_memory(memory_id: str) -> MemoryDeleteResponse:
    ok = memory_store.delete_memory(memory_id)
    if not ok:
        raise HTTPException(status_code=404, detail=f"Memory '{memory_id}' not found.")
    return MemoryDeleteResponse(deleted=True, memory_id=memory_id)


@router.delete("/memories", response_model=MemoryClearResponse)
def clear_memories(
    app_package: str | None = Query(default=None, description="Optional package filter"),
) -> MemoryClearResponse:
    count = memory_store.clear_memories(app_package=app_package)
    return MemoryClearResponse(deleted_count=count)
