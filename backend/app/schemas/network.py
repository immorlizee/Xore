"""Tailscale virtual networking and wireless ADB discovery/pairing/connection schemas."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, Field


class TailscaleAuthMode(StrEnum):
    SYSTEM_CLI = "system_cli"
    EMBEDDED_TSNET = "embedded_tsnet"


class TailscaleConfig(BaseModel):
    """Tailscale networking configuration (enabled by default with soft degradation per 3A)."""

    enabled: bool = Field(
        default=True,
        description="Enable Tailscale discovery & routing by default",
    )
    prefer_lan_direct: bool = Field(
        default=True,
        description="Prefer direct LAN IP over Tailscale virtual IP when on the same subnet",
    )
    adb_over_tailscale: bool = Field(
        default=True,
        description="Allow wireless ADB connections over Tailscale 100.64.0.0/10 IPs",
    )
    auth_mode: TailscaleAuthMode = Field(
        default=TailscaleAuthMode.SYSTEM_CLI,
        description="system_cli (default, no Go sidecar) or embedded_tsnet (reserved)",
    )
    default_adb_port: int = Field(
        default=5555,
        ge=1,
        le=65535,
        description="Default TCP port for wireless ADB targets",
    )
    cli_path: str | None = Field(
        default=None,
        description="Optional explicit path to tailscale executable",
    )


class TailscalePeerInfo(BaseModel):
    hostname: str
    dns_name: str | None = None
    os: str | None = None
    tailscale_ips: list[str] = Field(default_factory=list)
    cur_addr: str | None = None
    online: bool = False
    is_android: bool = False
    recommended_adb_target: str | None = None


class TailscaleStatus(BaseModel):
    enabled: bool
    cli_installed: bool
    backend_state: str = Field(
        default="Unknown",
        description="Running, NeedsLogin, NoState, Stopped, Starting, NotInstalled, or Disabled",
    )
    ready: bool = False
    degraded: bool = False
    self_hostname: str | None = None
    self_ips: list[str] = Field(default_factory=list)
    auth_url: str | None = None
    health_warnings: list[str] = Field(default_factory=list)
    peers: list[TailscalePeerInfo] = Field(default_factory=list)
    guidance: str


class WirelessDiscoverySource(StrEnum):
    MDNS_CONNECT = "mdns_connect"
    MDNS_PAIRING = "mdns_pairing"
    TAILSCALE_PEER = "tailscale_peer"
    USB_WLAN = "usb_wlan"


class DiscoveredWirelessEndpoint(BaseModel):
    name: str
    address: str
    host: str
    port: int = Field(..., ge=1, le=65535)
    source: WirelessDiscoverySource
    requires_pairing: bool = False
    already_connected: bool = False
    usb_serial: str | None = None
    detail: str | None = None


class WirelessPairRequest(BaseModel):
    address: str = Field(
        ...,
        min_length=3,
        max_length=255,
        description="Pairing endpoint host:port shown in Android Wireless Debugging",
    )
    pairing_code: str = Field(
        ...,
        min_length=4,
        max_length=16,
        description="6-digit pairing code",
    )


class WirelessConnectRequest(BaseModel):
    address: str = Field(
        ...,
        min_length=3,
        max_length=255,
        description="Wireless ADB host or host:port (defaults to configured port 5555)",
    )


class WirelessDisconnectRequest(BaseModel):
    address: str | None = Field(
        default=None,
        max_length=255,
        description="Specific wireless host:port to disconnect, or None to disconnect all",
    )


class WirelessTcpipRequest(BaseModel):
    port: int = Field(default=5555, ge=1024, le=65535)
    auto_connect: bool = Field(
        default=True,
        description="Automatically connect to the device's detected Wi-Fi IP after tcpip switch",
    )


class WirelessActionResponse(BaseModel):
    success: bool
    address: str | None = None
    message: str
    raw_output: str | None = None
