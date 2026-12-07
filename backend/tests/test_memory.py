"""Unit tests for ActionMemoryStore, Chinese 2-gram similarity, and foreground package parsing."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from app.devices.adb import ADBManager
from app.schemas.action import ActionEvent, ActionType, Bounds, Point
from app.services.memory_store import ActionMemoryStore


def _make_event(
    step: int,
    action_type: ActionType,
    description: str,
    point: Point | None = None,
    bounds: Bounds | None = None,
    text: str | None = None,
) -> ActionEvent:
    return ActionEvent(
        task_id="task-mem01",
        device_serial="c4afe37a",
        step=step,
        action_type=action_type,
        description=description,
        point=point,
        bounds=bounds,
        text=text,
        timestamp=datetime.now(UTC),
    )


def test_record_upsert_and_chinese_search(tmp_path: Path) -> None:
    store = ActionMemoryStore(db_path=tmp_path / "memory.db")
    events = [
        _make_event(0, ActionType.THINK, "正在检查设备..."),
        _make_event(
            1,
            ActionType.CLICK,
            "点击系统设置图标",
            point=Point(x=240, y=600),
            bounds=Bounds(x1=180, y1=540, x2=300, y2=660),
        ),
        _make_event(
            2,
            ActionType.HINT,
            "人工提示（已注入引擎）：先点击顶部的我的设备",
            text="先点击顶部的我的设备",
        ),
        _make_event(3, ActionType.CLICK, "点击我的设备入口", point=Point(x=540, y=380)),
        _make_event(4, ActionType.DONE, "已打开关于手机页面"),
    ]

    saved = store.record_success(
        instruction="打开设置并查看关于手机",
        events=events,
        app_package="com.android.settings",
        engine_used="mobilerun",
    )
    assert saved is not None
    assert saved.app_package == "com.android.settings"
    assert saved.success_count == 1
    assert saved.hit_count == 0
    assert len(saved.steps_summary) >= 2
    assert "先点击顶部的我的设备" in saved.human_hints

    # Second success on same (app_package, normalized instruction) increments success_count
    updated = store.record_success(
        instruction="打开设置并查看关于手机！",
        events=events,
        app_package="com.android.settings",
        engine_used="mobilerun",
    )
    assert updated is not None
    assert updated.memory_id == saved.memory_id
    assert updated.success_count == 2

    # Offline Chinese 2-gram similarity search matches paraphrased instruction
    matches = store.search_relevant(
        instruction="去设置里查看关于手机信息",
        app_package="com.android.settings",
    )
    assert len(matches) == 1
    assert matches[0].memory_id == saved.memory_id

    # Record hits increments hit_count
    store.record_hits([saved.memory_id])
    listed = store.list_memories(query="关于手机")
    assert len(listed) == 1
    assert listed[0].hit_count == 1

    # Prompt context formatting includes both steps and human hint corrections
    ctx = store.format_prompt_context(listed)
    assert "历史成功经验" in ctx
    assert "先点击顶部的我的设备" in ctx
    assert "点击系统设置图标" in ctx


def test_skip_empty_or_failed_events(tmp_path: Path) -> None:
    store = ActionMemoryStore(db_path=tmp_path / "memory.db")
    only_error = [
        _make_event(0, ActionType.THINK, "初始化中..."),
        _make_event(1, ActionType.ERROR, "Portal 未安装"),
    ]
    assert store.record_success("打开微信", only_error, app_package="com.tencent.mm") is None
    assert store.list_memories() == []


def test_delete_and_clear_memories(tmp_path: Path) -> None:
    store = ActionMemoryStore(db_path=tmp_path / "memory.db")
    ev = [_make_event(1, ActionType.CLICK, "点击搜索框", point=Point(x=500, y=200))]
    m1 = store.record_success("搜索蓝牙", ev, app_package="com.android.settings")
    m2 = store.record_success("搜索WiFi", ev, app_package="com.android.settings")
    assert m1 is not None and m2 is not None

    assert store.delete_memory(m1.memory_id) is True
    assert store.delete_memory("mem-nonexistent") is False
    assert len(store.list_memories()) == 1

    cleared = store.clear_memories(app_package="com.android.settings")
    assert cleared == 1
    assert store.list_memories() == []


def test_parse_foreground_package_from_dumpsys() -> None:
    miui_sample = (
        "  mCurrentFocus=Window{981a2c3 u0 "
        "com.android.settings/com.android.settings.MiuiSettings}\n"
        "  mFocusedApp=ActivityRecord{12a3b u0 com.android.settings/.MiuiSettings t42}\n"
    )
    assert ADBManager.parse_foreground_package(miui_sample) == "com.android.settings"

    resumed_sample = "topResumedActivity=ActivityRecord{abc u0 com.miui.home/.launcher.Launcher t1}"
    assert ADBManager.parse_foreground_package(resumed_sample) == "com.miui.home"
    assert ADBManager.parse_foreground_package("no activity info here") is None


def test_sqlite_connection_closed_after_operations(tmp_path: Path) -> None:
    db_file = tmp_path / "handle_check.db"
    store = ActionMemoryStore(db_path=db_file)
    ev = [_make_event(1, ActionType.CLICK, "点击按钮", point=Point(x=100, y=200))]
    store.record_success("测试句柄释放", ev, app_package="com.android.settings")
    assert len(store.list_memories()) == 1
    # On Windows, unlinking an open SQLite WAL database raises PermissionError (WinError 32)
    db_file.unlink()
    assert not db_file.exists()
