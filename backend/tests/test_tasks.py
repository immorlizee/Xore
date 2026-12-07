"""Unit tests for TaskManager memory loop, /api/v1/tasks, /api/v1/memories, and /api/v1/engines."""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path

from fastapi.testclient import TestClient

from app.api import routes
from app.devices.adb import ADBManager
from app.engines.base import ControlEngine
from app.main import app
from app.schemas.action import ActionEvent, ActionType, Point, TaskRequest, TaskStatus
from app.services.memory_store import ActionMemoryStore
from app.services.task_manager import TaskManager


class _FakeADB(ADBManager):
    def get_foreground_package(self, serial: str) -> str | None:
        return "com.android.settings"


class _FakeEngine(ControlEngine):
    name = "mobilerun"

    def __init__(self, delay_sec: float = 0.02) -> None:
        self.delay_sec = delay_sec
        self.stopped: set[str] = set()
        self.received_requests: list[TaskRequest] = []

    async def check_ready(self, device_serial: str) -> tuple[bool, str]:
        return True, "ok"

    async def run_task(self, task_id: str, request: TaskRequest) -> AsyncIterator[ActionEvent]:
        self.received_requests.append(request)
        yield ActionEvent(
            task_id=task_id,
            device_serial=request.device_serial,
            step=1,
            action_type=ActionType.CLICK,
            description=f"点击目标：{request.instruction}",
            point=Point(x=540, y=1200),
            timestamp=datetime.now(UTC),
        )
        await asyncio.sleep(self.delay_sec)
        if task_id in self.stopped:
            return
        yield ActionEvent(
            task_id=task_id,
            device_serial=request.device_serial,
            step=2,
            action_type=ActionType.DONE,
            description="完成",
            timestamp=datetime.now(UTC),
        )

    async def stop_task(self, task_id: str) -> bool:
        self.stopped.add(task_id)
        return True


def test_task_lifecycle_and_stop_does_not_record_memory(monkeypatch, tmp_path: Path) -> None:
    store = ActionMemoryStore(db_path=tmp_path / "mem_stop.db")
    fake_manager = TaskManager(
        engine=_FakeEngine(delay_sec=0.3),
        memory_store=store,
        adb=_FakeADB(),
    )
    monkeypatch.setattr(routes, "task_manager", fake_manager)
    monkeypatch.setattr(routes, "memory_store", store)

    with TestClient(app) as client:
        res = client.post(
            "/api/v1/tasks",
            json={"device_serial": "c4afe37a", "instruction": "打开设置", "engine": "mobilerun"},
        )
        assert res.status_code == 201
        created = res.json()
        task_id = created["task_id"]

        # Immediately emergency-stop before completion
        stopped = client.post(f"/api/v1/tasks/{task_id}/stop")
        assert stopped.status_code == 200
        assert stopped.json()["status"] == TaskStatus.STOPPED

    # Stopped tasks MUST NOT pollute ActionMemoryStore
    assert store.list_memories() == []


def test_task_memory_roundtrip_and_api_crud(monkeypatch, tmp_path: Path) -> None:
    store = ActionMemoryStore(db_path=tmp_path / "mem_roundtrip.db")
    engine = _FakeEngine(delay_sec=0.01)
    fake_manager = TaskManager(engine=engine, memory_store=store, adb=_FakeADB())
    monkeypatch.setattr(routes, "task_manager", fake_manager)
    monkeypatch.setattr(routes, "memory_store", store)

    with TestClient(app) as client:
        # First run completes and archives into ActionMemoryStore
        r1 = client.post(
            "/api/v1/tasks",
            json={
                "device_serial": "c4afe37a",
                "instruction": "打开设置并查看关于手机",
                "engine": "auto",
            },
        )
        assert r1.status_code == 201
        t1_id = r1.json()["task_id"]

        for _ in range(30):
            detail = client.get(f"/api/v1/tasks/{t1_id}").json()
            if detail["status"] == "completed":
                break
            time.sleep(0.02)
        assert client.get(f"/api/v1/tasks/{t1_id}").json()["status"] == "completed"

        # Verify memory REST listing
        mem_res = client.get("/api/v1/memories")
        assert mem_res.status_code == 200
        memories = mem_res.json()
        assert len(memories) == 1
        mem_id = memories[0]["memory_id"]
        assert memories[0]["app_package"] == "com.android.settings"

        # Second similar run hits memory and injects prompt_override
        r2 = client.post(
            "/api/v1/tasks",
            json={
                "device_serial": "c4afe37a",
                "instruction": "去设置里查看关于手机信息",
                "engine": "auto",
            },
        )
        assert r2.status_code == 201
        assert r2.json()["memory_hits"] == 1
        t2_id = r2.json()["task_id"]
        for _ in range(30):
            if client.get(f"/api/v1/tasks/{t2_id}").json()["status"] == "completed":
                break
            time.sleep(0.02)
        assert len(engine.received_requests) >= 2
        assert engine.received_requests[-1].prompt_override is not None
        assert "历史成功经验" in engine.received_requests[-1].prompt_override

        # Delete first memory via single-item DELETE, then clear remaining via bulk DELETE
        del_res = client.delete(f"/api/v1/memories/{mem_id}")
        assert del_res.status_code == 200
        assert del_res.json()["deleted"] is True
        assert all(m["memory_id"] != mem_id for m in client.get("/api/v1/memories").json())

        clear_res = client.delete("/api/v1/memories")
        assert clear_res.status_code == 200
        assert clear_res.json()["deleted_count"] >= 1
        assert client.get("/api/v1/memories").json() == []


def test_engines_endpoint_and_invalid_engine(monkeypatch) -> None:
    client = TestClient(app)
    eng_res = client.get("/api/v1/engines")
    assert eng_res.status_code == 200
    names = [item["engine"] for item in eng_res.json()]
    assert "auto" in names and "mobilerun" in names and "ui_tars" in names

    bad_res = client.post(
        "/api/v1/tasks",
        json={"device_serial": "c4afe37a", "instruction": "测试", "engine": "invalid_engine"},
    )
    assert bad_res.status_code == 422
