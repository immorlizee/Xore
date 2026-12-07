"""Device, Scrcpy, and health schemas shared between backend and frontend."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field

from app.schemas.transport import DeviceTransportStatus


class DevicePlatform(StrEnum):
    ANDROID = "android"
    IOS = "ios"


class DeviceState(StrEnum):
    ONLINE = "device"
    OFFLINE = "offline"
    UNAUTHORIZED = "unauthorized"
    UNKNOWN = "unknown"


class DeviceConnectionType(StrEnum):
    USB = "usb"
    LAN_WIRELESS = "lan_wireless"
    TAILSCALE_WIRELESS = "tailscale_wireless"


class PortalStatus(BaseModel):
    installed: bool = False
    package_name: str | None = None
    accessibility_enabled: bool = False
    running: bool = False
    detail: str | None = None


class DeviceInfo(BaseModel):
    serial: str = Field(..., description="Device serial / UDID, e.g. c4afe37a or 192.168.1.50:5555")
    platform: DevicePlatform = Field(default=DevicePlatform.ANDROID)
    state: DeviceState = Field(default=DeviceState.UNKNOWN)
    connection_type: DeviceConnectionType = Field(
        default=DeviceConnectionType.USB,
        description="usb, lan_wireless, or tailscale_wireless",
    )
    remote_addr: str | None = Field(
        default=None,
        description="Wireless endpoint host:port or detected WLAN IPv4 on USB device",
    )
    model: str | None = Field(default=None, description="e.g. Redmi_K30_Pro")
    product: str | None = Field(default=None, description="e.g. lmi")
    device: str | None = Field(default=None, description="Device codename")
    transport_id: str | None = None
    resolution: str | None = Field(default=None, description="e.g. 1080x2400")
    android_version: str | None = None
    alias: str | None = None
    portal: PortalStatus | None = None
    transport: DeviceTransportStatus | None = None


class ScrcpyConfig(BaseModel):
    max_size: int = Field(default=1080, ge=0, le=4096, description="0 means original/auto")
    max_fps: int = Field(default=30, ge=0, le=120, description="0 means follow device")
    bit_rate: str = Field(default="4M", description="Video bit rate, e.g. 2M, 4M, 8M")
    video_codec: str = Field(default="h264", description="h264 or h265")


class HealthResponse(BaseModel):
    status: str = "ok"
    service: str = "ai-phone-controller-backend"
    version: str = "0.1.0"
    adb_available: bool
    connected_devices: int
    timestamp: datetime
