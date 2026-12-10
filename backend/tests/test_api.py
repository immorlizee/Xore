"""Unit and integration tests for Phase 1 backend API and ADB parsing."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.devices.adb import ADBManager
from app.main import app
from app.schemas.device import DeviceState

client = TestClient(app)


def test_parse_devices_output() -> None:
    sample = (
        "List of devices attached\n"
        "c4afe37a               device product:lmi model:Redmi_K30_Pro device:lmi transport_id:1\n"
        "emulator-5554          offline\n"
    )
    devices = ADBManager.parse_devices_output(sample)
    assert len(devices) == 2
    assert devices[0].serial == "c4afe37a"
    assert devices[0].state == DeviceState.ONLINE
    assert devices[0].model == "Redmi_K30_Pro"
    assert devices[0].product == "lmi"
    assert devices[1].serial == "emulator-5554"
    assert devices[1].state == DeviceState.OFFLINE


def test_health_endpoint() -> None:
    resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["service"] == "ai-phone-controller-backend"
    assert "adb_available" in data
    assert "connected_devices" in data


def test_devices_endpoint_finds_primary_device() -> None:
    resp = client.get("/api/v1/devices", params={"details": "true"})
    assert resp.status_code == 200
    devices = resp.json()
    serials = [d["serial"] for d in devices]
    assert "c4afe37a" in serials
    target = next(d for d in devices if d["serial"] == "c4afe37a")
    assert target["model"] == "Redmi_K30_Pro"
    assert target["resolution"] is not None


def test_adb_input_text_quotes_shell_metacharacters(monkeypatch) -> None:
    import subprocess

    captured: list[list[str]] = []

    def fake_run(args: list[str]) -> subprocess.CompletedProcess[str]:
        captured.append(args)
        return subprocess.CompletedProcess(args=args, returncode=0, stdout="", stderr="")

    adb = ADBManager(adb_path="adb")
    monkeypatch.setattr(adb, "_run", fake_run)

    ok = adb.input_text("c4afe37a", "hello; id & $(whoami)\nworld")
    assert ok is True
    assert len(captured) == 1
    text_arg = captured[0][-1]
    assert text_arg.startswith("'") and text_arg.endswith("'")
    assert "\n" not in text_arg
    assert "%s" in text_arg


def test_adb_power_or_wake_unlock(monkeypatch) -> None:
    import subprocess

    adb = ADBManager(adb_path="adb")
    commands: list[list[str]] = []

    def fake_run(args: list[str]) -> subprocess.CompletedProcess[str]:
        commands.append(args)
        return subprocess.CompletedProcess(args=args, returncode=0, stdout="", stderr="")

    monkeypatch.setattr(adb, "_run", fake_run)
    monkeypatch.setattr("app.devices.adb.time.sleep", lambda _: None)

    # Case 1: Screen OFF -> KEYCODE_WAKEUP (224) + wm dismiss-keyguard
    monkeypatch.setattr(adb, "is_screen_awake", lambda _: False)
    monkeypatch.setattr(adb, "is_keyguard_showing", lambda _: True)
    assert adb.power_or_wake_unlock("c4afe37a") is True
    assert commands[0][-2:] == ["keyevent", "224"]
    assert commands[1][-2:] == ["wm", "dismiss-keyguard"]

    # Case 2: Screen ON and unlocked -> KEYCODE_POWER (26)
    commands.clear()
    monkeypatch.setattr(adb, "is_screen_awake", lambda _: True)
    monkeypatch.setattr(adb, "is_keyguard_showing", lambda _: False)
    assert adb.power_or_wake_unlock("c4afe37a") is True
    assert len(commands) == 1
    assert commands[0][-2:] == ["keyevent", "26"]
