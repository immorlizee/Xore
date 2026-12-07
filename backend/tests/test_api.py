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
