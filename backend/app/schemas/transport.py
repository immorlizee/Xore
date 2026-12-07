"""Unified TransportAdapter and DD-Remote virtual display schemas (1A + 2B)."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, Field


class TransportChannel(StrEnum):
    AUTO = "auto"
    DD_REMOTE_VIRTUAL = "dd_remote_virtual"
    SCRCPY_ADB = "scrcpy_adb"


class VirtualDisplayInfo(BaseModel):
    display_id: int = Field(..., ge=0, description="Android displayId (>=1 for virtual display)")
    name: str | None = Field(default=None, description="Virtual display name")
    owner_package: str | None = Field(
        default=None,
        description="Owner package name, e.g. com.ybblab.ddremote",
    )
    width: int | None = Field(default=None, ge=1)
    height: int | None = Field(default=None, ge=1)
    density_dpi: int | None = Field(default=None, ge=1)
    state: str | None = Field(default=None, description="Display power/active state, e.g. ON/OFF")


class DeviceTransportConfig(BaseModel):
    """Per-device transport configuration (secrets redacted in public responses)."""

    preferred_mode: TransportChannel = Field(
        default=TransportChannel.AUTO,
        description="auto (Android 13+ virtual screen first), dd_remote_virtual, or scrcpy_adb",
    )
    host: str | None = Field(
        default=None,
        description="Optional explicit DD-Remote host IP; auto-detected from ADB/WLAN if omitted",
    )
    port: int = Field(
        default=47820, ge=1, le=65535, description="DD-Remote TLS port (default 47820)"
    )
    use_adb_forward: bool = Field(
        default=True,
        description="Use `adb forward tcp:<local> tcp:47820` tunnel when ADB is connected",
    )
    bound_display_id: int | None = Field(
        default=None,
        ge=0,
        description="Explicit virtual displayId override (None = auto-bind DD-Remote displayId)",
    )
    pinned_spki_sha256: str | None = Field(
        default=None,
        description="Pinned 64-hex SHA-256 fingerprint of DD-Remote TLS SubjectPublicKeyInfo",
    )
    has_token: bool = Field(default=False, description="Whether a pairing Bearer token is stored")
    has_unlock_grant: bool = Field(
        default=False,
        description="Whether an active X-DD-Unlock grant is cached",
    )


class DeviceTransportStatus(BaseModel):
    """Live dual-channel transport status for a connected Android device."""

    device_serial: str
    preferred_mode: TransportChannel = TransportChannel.AUTO
    active_channel: TransportChannel = TransportChannel.SCRCPY_ADB
    sdk_int: int | None = None
    android_13_plus: bool = False
    screen_locked: bool = False
    dd_remote_installed: bool = False
    dd_remote_reachable: bool = False
    dd_remote_paired: bool = False
    dd_remote_unlocked: bool = False
    dd_remote_endpoint: str | None = None
    spki_sha256: str | None = None
    active_display_id: int = Field(
        default=0,
        ge=0,
        description="0 = physical default display; >=1 = isolated virtual displayId",
    )
    active_resolution: str | None = Field(
        default=None,
        description="Effective resolution of the active display, e.g. 1080x2400",
    )
    virtual_displays: list[VirtualDisplayInfo] = Field(default_factory=list)
    fallback_active: bool = False
    fallback_reason: str | None = None
    detail: str = ""
    config: DeviceTransportConfig = Field(default_factory=DeviceTransportConfig)


class TransportConfigureRequest(BaseModel):
    preferred_mode: TransportChannel = TransportChannel.AUTO
    host: str | None = None
    port: int = Field(default=47820, ge=1, le=65535)
    use_adb_forward: bool = True
    bound_display_id: int | None = Field(default=None, ge=0)


class DDRemotePairRequest(BaseModel):
    code: str = Field(
        ..., min_length=4, max_length=16, description="6-digit DD-Remote pairing code"
    )
    host: str | None = Field(default=None, description="Optional override host IP")
    port: int = Field(default=47820, ge=1, le=65535)
    use_adb_forward: bool = Field(default=True)
    expected_spki_sha256: str | None = Field(
        default=None,
        description=(
            "Optional verified 64-hex SPKI SHA-256; auto-pinned on first local/ADB trust if omitted"
        ),
    )
    client_name: str = Field(default="Xore Desktop", max_length=64)


class DDRemoteUnlockRequest(BaseModel):
    password: str = Field(..., min_length=1, max_length=64, description="DD-Remote access password")


class VirtualDisplayLaunchRequest(BaseModel):
    component_or_package: str = Field(
        ...,
        min_length=2,
        max_length=256,
        description="Android package name or flattened ComponentName (pkg/.MainActivity)",
    )


class TransportActionResponse(BaseModel):
    success: bool
    message: str
    status: DeviceTransportStatus
