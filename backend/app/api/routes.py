"""FastAPI HTTP routes for health checks and ADB device management."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Query

from app.devices.adb import ADBManager
from app.schemas.device import DeviceInfo, HealthResponse, PortalStatus

router = APIRouter(prefix="/api/v1", tags=["v1"])
adb_manager = ADBManager()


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
