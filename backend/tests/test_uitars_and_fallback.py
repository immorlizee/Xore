"""Unit tests for UITarsEngine coordinate mapping, VLM loop, and FallbackControlEngine."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime

import httpx

from app.devices.adb import ADBManager
from app.engines.base import ControlEngine
from app.engines.fallback import FallbackControlEngine
from app.engines.uitars import UITarsEngine, parse_uitars_response, resolve_coordinates
from app.schemas.action import ActionEvent, ActionType, EngineMode, Point, TaskRequest
from app.schemas.device import DeviceInfo, DeviceState


def test_uitars_coordinate_scaling_and_clamping() -> None:
    # 1000-normalized (UI-TARS standard) on 1080x2400
    p1 = resolve_coordinates(500, 500, 1080, 2400, scale_mode="1000")
    assert p1 == Point(x=540, y=1200)

    # [0, 1] float ratio under auto mode
    p2 = resolve_coordinates(0.25, 0.5, 1080, 2400, scale_mode="auto")
    assert p2 == Point(x=270, y=1200)

    # Pixel mode with out-of-bounds clamping
    p3 = resolve_coordinates(1500, -25, 1080, 2400, scale_mode="pixel")
    assert p3 == Point(x=1079, y=0)


def test_uitars_action_parser() -> None:
    click_act = parse_uitars_response(
        "Thought: 点击设置入口\nAction: click(start_box='(500, 500)')",
        width=1080,
        height=2400,
    )
    assert click_act.action_type == ActionType.CLICK
    assert click_act.point == Point(x=540, y=1200)
    assert "点击设置入口" in click_act.thought

    scroll_act = parse_uitars_response(
        "Thought: 向下滑动查看更多选项\nAction: scroll(start_box='(500,600)', direction='down')",
        width=1080,
        height=2400,
    )
    assert scroll_act.action_type == ActionType.SWIPE
    assert scroll_act.point is not None and scroll_act.end_point is not None
    assert scroll_act.end_point.y < scroll_act.point.y  # swipe up finger to scroll content down

    drag_act = parse_uitars_response(
        "Action: drag(start_box='(200,800)', end_box='(200,300)')",
        width=1080,
        height=2400,
    )
    assert drag_act.action_type == ActionType.SWIPE
    assert drag_act.point == Point(x=216, y=1920)
    assert drag_act.end_point == Point(x=216, y=720)

    type_act = parse_uitars_response(
        "Thought: 输入蓝牙关键字\nAction: type(content='Bluetooth')",
        width=1080,
        height=2400,
    )
    assert type_act.action_type == ActionType.INPUT
    assert type_act.text == "Bluetooth"

    back_act = parse_uitars_response("Action: press_back()", width=1080, height=2400)
    assert back_act.action_type == ActionType.KEYEVENT
    assert back_act.text == "4"

    done_act = parse_uitars_response(
        "Thought: 已经进入关于本机页面\nAction: finished(content='成功打开关于手机')",
        width=1080,
        height=2400,
    )
    assert done_act.action_type == ActionType.DONE
    assert "成功打开关于手机" in done_act.thought


class _FakeADB(ADBManager):
    def __init__(self) -> None:
        super().__init__(adb_path="adb")
        self.taps: list[tuple[int, int]] = []

    def get_device(self, serial: str, include_details: bool = True) -> DeviceInfo | None:
        return DeviceInfo(serial=serial, state=DeviceState.ONLINE, resolution="1080x2400")

    def get_screen_size(self, serial: str) -> tuple[int, int]:
        return 1080, 2400

    def capture_screenshot_png(self, serial: str) -> bytes | None:
        return b"\x89PNG\r\n\x1a\nfakepngbytes"

    def tap(self, serial: str, x: int, y: int) -> bool:
        self.taps.append((x, y))
        return True


def test_uitars_engine_end_to_end_with_mock_vlm(monkeypatch) -> None:
    monkeypatch.setenv("XORE_UITARS_API_BASE", "http://mock-uitars.local/v1")
    monkeypatch.setenv("XORE_UITARS_API_KEY", "test-key")
    monkeypatch.setenv("XORE_UITARS_MODEL", "UI-TARS-1.5-7B")

    responses = [
        "Thought: 点击桌面设置图标\nAction: click(start_box='(500,500)')",
        "Thought: 任务目标已完成\nAction: finished(content='已打开设置')",
    ]
    call_idx = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_idx
        content = responses[min(call_idx, len(responses) - 1)]
        call_idx += 1
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": content}}]},
        )

    fake_adb = _FakeADB()
    transport = httpx.MockTransport(handler)

    async def _run() -> list[ActionEvent]:
        async with httpx.AsyncClient(transport=transport) as client:
            engine = UITarsEngine(adb=fake_adb, http_client=client, step_delay_sec=0.0)
            req = TaskRequest(
                device_serial="c4afe37a",
                instruction="打开设置",
                engine=EngineMode.UI_TARS,
                max_steps=5,
            )
            return [ev async for ev in engine.run_task("task-ut1", req)]

    events = asyncio.run(_run())
    assert fake_adb.taps == [(540, 1200)]
    assert any(
        e.action_type == ActionType.CLICK and e.point == Point(x=540, y=1200) for e in events
    )
    assert events[-1].action_type == ActionType.DONE


class _StubPrimaryFailEngine(ControlEngine):
    name = "mobilerun"

    def __init__(self, fail: bool = True) -> None:
        self.fail = fail
        self.calls = 0

    async def check_ready(self, device_serial: str) -> tuple[bool, str]:
        return (not self.fail), ("ok" if not self.fail else "Portal 异常")

    async def run_task(self, task_id: str, request: TaskRequest) -> AsyncIterator[ActionEvent]:
        self.calls += 1
        if self.fail:
            yield ActionEvent(
                task_id=task_id,
                device_serial=request.device_serial,
                step=1,
                action_type=ActionType.ERROR,
                description="无障碍树为空，无法定位 Canvas 控件",
                timestamp=datetime.now(UTC),
            )
        else:
            yield ActionEvent(
                task_id=task_id,
                device_serial=request.device_serial,
                step=1,
                action_type=ActionType.CLICK,
                description="Mobilerun 点击成功",
                point=Point(x=100, y=200),
                timestamp=datetime.now(UTC),
            )
            yield ActionEvent(
                task_id=task_id,
                device_serial=request.device_serial,
                step=2,
                action_type=ActionType.DONE,
                description="Mobilerun 完成",
                timestamp=datetime.now(UTC),
            )

    async def stop_task(self, task_id: str) -> bool:
        return True


class _StubFallbackEngine(ControlEngine):
    name = "ui_tars"

    def __init__(self) -> None:
        self.calls = 0

    async def check_ready(self, device_serial: str) -> tuple[bool, str]:
        return True, "UI-TARS ready"

    async def run_task(self, task_id: str, request: TaskRequest) -> AsyncIterator[ActionEvent]:
        self.calls += 1
        yield ActionEvent(
            task_id=task_id,
            device_serial=request.device_serial,
            step=1,
            action_type=ActionType.CLICK,
            description="UI-TARS 视觉点击",
            point=Point(x=540, y=1200),
            timestamp=datetime.now(UTC),
        )
        yield ActionEvent(
            task_id=task_id,
            device_serial=request.device_serial,
            step=2,
            action_type=ActionType.DONE,
            description="UI-TARS 串行兜底完成",
            timestamp=datetime.now(UTC),
        )

    async def stop_task(self, task_id: str) -> bool:
        return True


def test_fallback_primary_success_skips_uitars() -> None:
    primary = _StubPrimaryFailEngine(fail=False)
    fallback = _StubFallbackEngine()
    orchestrator = FallbackControlEngine(primary=primary, fallback=fallback)

    async def _run() -> list[ActionEvent]:
        req = TaskRequest(
            device_serial="c4afe37a",
            instruction="打开设置",
            engine=EngineMode.AUTO,
        )
        return [ev async for ev in orchestrator.run_task("t-ok", req)]

    events = asyncio.run(_run())
    assert primary.calls == 1
    assert fallback.calls == 0  # Strictly NO parallel invocation!
    assert events[-1].action_type == ActionType.DONE


def test_fallback_serial_handoff_suppresses_intermediate_error() -> None:
    primary = _StubPrimaryFailEngine(fail=True)
    fallback = _StubFallbackEngine()
    orchestrator = FallbackControlEngine(primary=primary, fallback=fallback)

    async def _run() -> list[ActionEvent]:
        req = TaskRequest(
            device_serial="c4afe37a",
            instruction="点击游戏开始按钮",
            engine=EngineMode.AUTO,
        )
        return [ev async for ev in orchestrator.run_task("t-fb", req)]

    events = asyncio.run(_run())
    assert primary.calls == 1
    assert fallback.calls == 1
    # Crucial Review Focus #1: zero intermediate ERROR events emitted during serial handoff
    assert not any(e.action_type == ActionType.ERROR for e in events)
    assert any("串行兜底" in e.description and e.action_type == ActionType.THINK for e in events)
    assert events[-1].action_type == ActionType.DONE


def test_fallback_stop_does_not_trigger_uitars() -> None:
    primary = _StubPrimaryFailEngine(fail=True)
    fallback = _StubFallbackEngine()
    orchestrator = FallbackControlEngine(primary=primary, fallback=fallback)

    async def _run() -> list[ActionEvent]:
        await orchestrator.stop_task("t-stopped")
        req = TaskRequest(
            device_serial="c4afe37a",
            instruction="测试急停防穿透",
            engine=EngineMode.AUTO,
        )
        return [ev async for ev in orchestrator.run_task("t-stopped", req)]

    events = asyncio.run(_run())
    assert fallback.calls == 0
    assert events[-1].action_type == ActionType.DONE


def test_uitars_1000_scale_overshoot_and_quad_box() -> None:
    # Overshoot on X in 1000-mode must still scale Y by /1000 (500 -> 1200)
    p_over = resolve_coordinates(1005, 500, 1080, 2400, scale_mode="1000")
    assert p_over == Point(x=1079, y=1200)

    # 4-tuple bounding box [x1, y1, x2, y2] in [0,1000] space -> center point + Bounds
    quad_act = parse_uitars_response(
        "Thought: 点击卡片中心\nAction: click(start_box='[400, 400, 600, 600]')",
        width=1080,
        height=2400,
    )
    assert quad_act.action_type == ActionType.CLICK
    assert quad_act.point == Point(x=540, y=1200)
    assert quad_act.bounds is not None
    assert quad_act.bounds.x1 == 432 and quad_act.bounds.x2 == 648


def test_fallback_catches_primary_runtime_exception_and_falls_back() -> None:
    class _CrashingPrimary(ControlEngine):
        name = "mobilerun"

        async def check_ready(self, device_serial: str) -> tuple[bool, str]:
            return True, "ok"

        async def run_task(self, task_id: str, request: TaskRequest) -> AsyncIterator[ActionEvent]:
            if False:
                yield
            raise RuntimeError("Portal socket disconnected unexpectedly")

        async def stop_task(self, task_id: str) -> bool:
            return True

    fallback = _StubFallbackEngine()
    orchestrator = FallbackControlEngine(primary=_CrashingPrimary(), fallback=fallback)

    async def _run() -> list[ActionEvent]:
        req = TaskRequest(
            device_serial="c4afe37a",
            instruction="异常兜底测试",
            engine=EngineMode.AUTO,
        )
        return [ev async for ev in orchestrator.run_task("t-crash", req)]

    events = asyncio.run(_run())
    assert fallback.calls == 1
    assert any("串行兜底" in e.description and "Portal socket" in e.description for e in events)
    assert events[-1].action_type == ActionType.DONE


def test_uitars_respects_pre_stop_without_leaking_task_id(monkeypatch) -> None:
    monkeypatch.setenv("XORE_UITARS_API_BASE", "http://mock-uitars.local/v1")
    fake_adb = _FakeADB()
    engine = UITarsEngine(adb=fake_adb, step_delay_sec=0.0)

    async def _run() -> list[ActionEvent]:
        await engine.stop_task("t-prestop")
        req = TaskRequest(
            device_serial="c4afe37a",
            instruction="测试急停生命周期",
            engine=EngineMode.UI_TARS,
        )
        return [ev async for ev in engine.run_task("t-prestop", req)]

    events = asyncio.run(_run())
    assert fake_adb.taps == []
    assert "t-prestop" not in engine._stopped_tasks
    assert events[-1].action_type == ActionType.DONE
