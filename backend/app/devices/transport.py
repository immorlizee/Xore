"""Unified TransportAdapter & dual-channel TransportManager (1A + 2B).

Coexists two screen & input channels behind a single contract:
- `DDRemoteVirtualTransport`: Android 13+ / wireless lockscreen virtual display (`displayId >= 1`)
  powered by pure-Python `DDRemoteProtocolClient` + coordinated wireless ADB `displayId` commands.
- `ScrcpyAdbTransport`: Physical default display (`displayId = 0`) over Scrcpy/ADB for Android < 13
  (such as `c4afe37a` on Android 11) or direct fallback scenarios.
"""

from __future__ import annotations

import json
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, Field

from app.devices.adb import (
    DD_REMOTE_PACKAGE,
    ADBManager,
    normalize_wireless_endpoint,
    validate_pairing_code,
)
from app.devices.dd_remote_protocol import (
    DD_REMOTE_DEFAULT_PORT,
    DDRemoteHostStatus,
    DDRemoteProtocolClient,
    DDRemoteProtocolError,
    normalize_spki_hex,
)
from app.schemas.device import DeviceConnectionType, DeviceInfo, DeviceState
from app.schemas.transport import (
    DDRemotePairRequest,
    DDRemoteUnlockRequest,
    DeviceTransportConfig,
    DeviceTransportStatus,
    TransportActionResponse,
    TransportChannel,
    TransportConfigureRequest,
    VirtualDisplayInfo,
    VirtualDisplayLaunchRequest,
)
from app.services.tailscale_manager import extract_host_from_endpoint, is_tailscale_ip

_STANDALONE_DD_PREFIX = "ddremote:"


def is_standalone_ddremote_serial(serial: str) -> bool:
    return serial.startswith(_STANDALONE_DD_PREFIX)


def parse_standalone_ddremote_serial(serial: str) -> tuple[str, int] | None:
    if not is_standalone_ddremote_serial(serial):
        return None
    raw = serial[len(_STANDALONE_DD_PREFIX) :].strip()
    if not raw:
        return None
    try:
        _, host, port = normalize_wireless_endpoint(
            raw,
            default_port=DD_REMOTE_DEFAULT_PORT,
            require_port=False,
        )
        return host, port
    except ValueError:
        return None


_DEFAULT_TRANSPORT_CONFIG_PATH = (
    Path(__file__).resolve().parents[2] / "data" / "transport_config.json"
)
_CACHE_TTL_SEC = 2.5


class _StoredTransportRecord(BaseModel):
    preferred_mode: TransportChannel = TransportChannel.AUTO
    host: str | None = None
    port: int = Field(default=DD_REMOTE_DEFAULT_PORT, ge=1, le=65535)
    use_adb_forward: bool = True
    bound_display_id: int | None = None
    pinned_spki_sha256: str | None = None
    token: str | None = None
    unlock_grant: str | None = None

    def to_public_config(self) -> DeviceTransportConfig:
        return DeviceTransportConfig(
            preferred_mode=self.preferred_mode,
            host=self.host,
            port=self.port,
            use_adb_forward=self.use_adb_forward,
            bound_display_id=self.bound_display_id,
            pinned_spki_sha256=self.pinned_spki_sha256,
            has_token=bool(self.token),
            has_unlock_grant=bool(self.unlock_grant),
        )


@dataclass
class _ResolvedSession:
    adapter: TransportAdapter
    status: DeviceTransportStatus
    expires_at: float


class TransportAdapter(ABC):
    """Unified screen frame capture, resolution, input injection, and app launch contract."""

    channel: TransportChannel

    @abstractmethod
    def get_active_display_id(self, serial: str) -> int:
        """Return active Android `displayId` (`0` for physical screen, `>=1` for virtual screen)."""

    @abstractmethod
    def get_resolution(self, serial: str) -> tuple[int, int]:
        """Return `(width, height)` of the active display."""

    @abstractmethod
    def capture_frame(self, serial: str) -> tuple[bytes | None, str]:
        """Capture one frame as `(raw_bytes, mime_type)` (`image/png` or `image/jpeg`)."""

    @abstractmethod
    def tap(self, serial: str, x: int, y: int) -> bool:
        """Inject tap gesture into the active display."""

    @abstractmethod
    def swipe(
        self,
        serial: str,
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        duration_ms: int = 300,
    ) -> bool:
        """Inject swipe/drag gesture into the active display."""

    @abstractmethod
    def keyevent(self, serial: str, keycode: str | int) -> bool:
        """Inject Android keycode into the active display."""

    @abstractmethod
    def input_text(self, serial: str, text: str) -> bool:
        """Commit/type text into the active display."""

    @abstractmethod
    def launch_app(self, serial: str, component_or_package: str) -> tuple[bool, str]:
        """Launch an app/activity onto the active display."""


class ScrcpyAdbTransport(TransportAdapter):
    """Physical screen (`displayId = 0`) adapter using Scrcpy / standard ADB."""

    channel = TransportChannel.SCRCPY_ADB

    def __init__(self, adb: ADBManager) -> None:
        self._adb = adb

    def get_active_display_id(self, serial: str) -> int:
        return 0

    def get_resolution(self, serial: str) -> tuple[int, int]:
        return self._adb.get_screen_size(serial)

    def capture_frame(self, serial: str) -> tuple[bytes | None, str]:
        return self._adb.capture_screenshot_png(serial), "image/png"

    def tap(self, serial: str, x: int, y: int) -> bool:
        return self._adb.tap(serial, x, y)

    def swipe(
        self,
        serial: str,
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        duration_ms: int = 300,
    ) -> bool:
        return self._adb.swipe(serial, x1, y1, x2, y2, duration_ms=duration_ms)

    def keyevent(self, serial: str, keycode: str | int) -> bool:
        return self._adb.keyevent(serial, keycode)

    def input_text(self, serial: str, text: str) -> bool:
        return self._adb.input_text(serial, text)

    def launch_app(self, serial: str, component_or_package: str) -> tuple[bool, str]:
        return self._adb.launch_on_display(serial, component_or_package, display_id=0)


class DDRemoteVirtualTransport(TransportAdapter):
    """Android 13+ isolated virtual screen (`displayId >= 1`) adapter.

    Combines pure-Python DD-Remote protocol (`/api/frame`, `/ws`, `/api/{tap,swipe,key,launch}`)
    with wireless/USB ADB `displayId`-targeted commands (`-d <displayId>`, `--display <displayId>`).
    """

    channel = TransportChannel.DD_REMOTE_VIRTUAL

    def __init__(
        self,
        adb: ADBManager,
        dd_client: DDRemoteProtocolClient,
        *,
        display_id: int,
        resolution: tuple[int, int],
        host: str | None = None,
        port: int = DD_REMOTE_DEFAULT_PORT,
        token: str | None = None,
        unlock_grant: str | None = None,
        pinned_spki_sha256: str | None = None,
    ) -> None:
        self._adb = adb
        self._dd = dd_client
        self._display_id = max(1, display_id)
        self._resolution = resolution
        self._host = host
        self._port = port
        self._token = token
        self._unlock_grant = unlock_grant
        self._pinned_spki = pinned_spki_sha256

    @property
    def _has_dd_session(self) -> bool:
        return bool(self._host and self._token and self._unlock_grant)

    def get_active_display_id(self, serial: str) -> int:
        return self._display_id

    def get_resolution(self, serial: str) -> tuple[int, int]:
        return self._resolution

    def capture_frame(self, serial: str) -> tuple[bytes | None, str]:
        if self._has_dd_session and self._host and self._token and self._unlock_grant:
            try:
                jpeg = self._dd.fetch_jpeg_frame(
                    self._host,
                    self._port,
                    self._token,
                    self._unlock_grant,
                    pinned_spki_sha256=self._pinned_spki,
                )
                if jpeg:
                    return jpeg, "image/jpeg"
            except DDRemoteProtocolError:
                pass
            try:
                ws_jpeg = self._dd.read_ws_jpeg_frame_once(
                    self._host,
                    self._port,
                    self._token,
                    self._unlock_grant,
                    pinned_spki_sha256=self._pinned_spki,
                )
                if ws_jpeg:
                    return ws_jpeg, "image/jpeg"
            except (DDRemoteProtocolError, OSError):
                pass

        if is_standalone_ddremote_serial(serial):
            return None, "image/jpeg"

        # Coordinated ADB virtual display capture (`screencap -d <displayId> -p`)
        png = self._adb.capture_screenshot_png(serial, display_id=self._display_id)
        return png, "image/png"

    def tap(self, serial: str, x: int, y: int) -> bool:
        if self._has_dd_session and self._host and self._token and self._unlock_grant:
            try:
                ok, _ = self._dd.send_action(
                    self._host,
                    self._port,
                    self._token,
                    self._unlock_grant,
                    "tap",
                    {"x": int(x), "y": int(y)},
                    pinned_spki_sha256=self._pinned_spki,
                )
                if ok:
                    return True
            except DDRemoteProtocolError:
                pass
        if is_standalone_ddremote_serial(serial):
            return False
        return self._adb.tap(serial, x, y, display_id=self._display_id)

    def swipe(
        self,
        serial: str,
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        duration_ms: int = 300,
    ) -> bool:
        if self._has_dd_session and self._host and self._token and self._unlock_grant:
            try:
                ok, _ = self._dd.send_action(
                    self._host,
                    self._port,
                    self._token,
                    self._unlock_grant,
                    "swipe",
                    {
                        "x1": int(x1),
                        "y1": int(y1),
                        "x2": int(x2),
                        "y2": int(y2),
                        "durationMs": int(duration_ms),
                        "duration": int(duration_ms),
                    },
                    pinned_spki_sha256=self._pinned_spki,
                )
                if ok:
                    return True
            except DDRemoteProtocolError:
                pass
        if is_standalone_ddremote_serial(serial):
            return False
        return self._adb.swipe(
            serial,
            x1,
            y1,
            x2,
            y2,
            duration_ms=duration_ms,
            display_id=self._display_id,
        )

    def keyevent(self, serial: str, keycode: str | int) -> bool:
        if self._has_dd_session and self._host and self._token and self._unlock_grant:
            code_val: int | str = (
                int(keycode) if isinstance(keycode, str) and keycode.isdigit() else keycode
            )
            try:
                ok, _ = self._dd.send_action(
                    self._host,
                    self._port,
                    self._token,
                    self._unlock_grant,
                    "key",
                    {"keyCode": code_val, "keycode": code_val},
                    pinned_spki_sha256=self._pinned_spki,
                )
                if ok:
                    return True
            except DDRemoteProtocolError:
                pass
        if is_standalone_ddremote_serial(serial):
            return False
        return self._adb.keyevent(serial, keycode, display_id=self._display_id)

    def input_text(self, serial: str, text: str) -> bool:
        if self._has_dd_session and self._host and self._token and self._unlock_grant:
            try:
                ok, _ = self._dd.send_action(
                    self._host,
                    self._port,
                    self._token,
                    self._unlock_grant,
                    "text",
                    {"text": text},
                    pinned_spki_sha256=self._pinned_spki,
                )
                if ok:
                    return True
            except DDRemoteProtocolError:
                pass
        if is_standalone_ddremote_serial(serial):
            return False
        return self._adb.input_text(serial, text, display_id=self._display_id)

    def launch_app(self, serial: str, component_or_package: str) -> tuple[bool, str]:
        cleaned = component_or_package.strip()
        standalone = is_standalone_ddremote_serial(serial)
        if (
            (standalone or "/" in cleaned)
            and self._has_dd_session
            and self._host
            and self._token
            and self._unlock_grant
        ):
            try:
                ok, data = self._dd.send_action(
                    self._host,
                    self._port,
                    self._token,
                    self._unlock_grant,
                    "launch",
                    {"component": cleaned, "package": cleaned},
                    pinned_spki_sha256=self._pinned_spki,
                )
                if ok:
                    return (
                        True,
                        f"已通过 DD-Remote 协议将 {cleaned} 启动至虚拟屏 #{self._display_id}",
                    )
                err = data.get("error")
                if err:
                    return False, f"DD-Remote 拒绝启动 {cleaned}: {err}"
            except DDRemoteProtocolError as exc:
                if standalone:
                    return False, str(exc)
        if standalone:
            return (
                False,
                "独立 DD-Remote 模式请先完成配对与解锁，且确认手机端虚拟屏引擎已运行",
            )
        return self._adb.launch_on_display(serial, cleaned, display_id=self._display_id)


class TransportManager:
    """Orchestrates 1A dual-channel transport selection, DD-Remote pairing/unlock, and fallback."""

    def __init__(
        self,
        adb: ADBManager | None = None,
        dd_client: DDRemoteProtocolClient | None = None,
        config_path: Path | None = None,
        cache_ttl_sec: float = _CACHE_TTL_SEC,
    ) -> None:
        self._adb = adb or ADBManager()
        self._dd = dd_client or DDRemoteProtocolClient()
        self._config_path = config_path or _DEFAULT_TRANSPORT_CONFIG_PATH
        self._cache_ttl_sec = cache_ttl_sec
        self._scrcpy_adapter = ScrcpyAdbTransport(self._adb)
        self._records: dict[str, _StoredTransportRecord] = self._load_records()
        self._cache: dict[str, _ResolvedSession] = {}
        self._sdk_cache: dict[str, int] = {}

    def _load_records(self) -> dict[str, _StoredTransportRecord]:
        if not self._config_path.is_file():
            return {}
        try:
            raw = json.loads(self._config_path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                return {}
            out: dict[str, _StoredTransportRecord] = {}
            for serial, val in raw.items():
                if isinstance(serial, str) and isinstance(val, dict):
                    try:
                        out[serial] = _StoredTransportRecord.model_validate(val)
                    except Exception:
                        continue
            return out
        except (OSError, json.JSONDecodeError):
            return {}

    def _save_records(self) -> None:
        try:
            self._config_path.parent.mkdir(parents=True, exist_ok=True)
            serialized = {
                serial: rec.model_dump(mode="json") for serial, rec in self._records.items()
            }
            self._config_path.write_text(
                json.dumps(serialized, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except OSError:
            pass

    def _get_record(self, serial: str) -> _StoredTransportRecord:
        return self._records.get(serial) or _StoredTransportRecord()

    def invalidate_cache(self, serial: str | None = None) -> None:
        if serial is None:
            self._cache.clear()
        else:
            self._cache.pop(serial, None)

    def _resolve_sdk_and_android13(
        self,
        serial: str,
        device: DeviceInfo | None = None,
    ) -> tuple[int | None, bool, str]:
        sdk_int = self._sdk_cache.get(serial)
        if sdk_int is None:
            sdk_int = self._adb.get_sdk_int(serial)
            if sdk_int is not None:
                self._sdk_cache[serial] = sdk_int

        ver_label = (device.android_version if device else None) or ""
        major = self._adb.parse_major_android_version(ver_label)
        if sdk_int is not None:
            is_13_plus = sdk_int >= 33
        elif major is not None:
            is_13_plus = major >= 13
        else:
            is_13_plus = False

        display_ver = ver_label or (f"SDK {sdk_int}" if sdk_int else "未知版本")
        return sdk_int, is_13_plus, display_ver

    def _resolve_endpoint(
        self,
        serial: str,
        record: _StoredTransportRecord,
        device: DeviceInfo | None = None,
        *,
        allow_adb_forward: bool = True,
    ) -> tuple[str, int] | None:
        if record.host and record.host.strip():
            _, host, port = normalize_wireless_endpoint(
                record.host.strip(),
                default_port=record.port,
                require_port=False,
            )
            return host, port

        standalone = parse_standalone_ddremote_serial(serial)
        if standalone:
            return standalone

        is_usb_device = (
            device.connection_type == DeviceConnectionType.USB
            if device is not None
            else extract_host_from_endpoint(serial) is None
        )
        if allow_adb_forward and record.use_adb_forward and is_usb_device:
            forwarded = self._adb.ensure_port_forward(serial, remote_port=record.port)
            if forwarded:
                return "127.0.0.1", forwarded

        host_from_serial = extract_host_from_endpoint(serial)
        if host_from_serial:
            return host_from_serial, record.port

        if device and device.remote_addr:
            host_from_remote = extract_host_from_endpoint(device.remote_addr) or device.remote_addr
            if host_from_remote and ":" not in host_from_remote:
                return host_from_remote, record.port

        wlan_ip = self._adb.get_device_wlan_ip(serial)
        if wlan_ip:
            return wlan_ip, record.port
        return None

    @staticmethod
    def _parse_res_tuple(res: str | None) -> tuple[int, int]:
        if res and "x" in res.lower():
            parts = res.lower().split("x", 1)
            if parts[0].isdigit() and parts[1].isdigit():
                w, h = int(parts[0]), int(parts[1])
                if w > 0 and h > 0:
                    return w, h
        return 1080, 2400

    def list_standalone_devices(self, existing_hosts: set[str] | None = None) -> list[DeviceInfo]:
        """Return standalone DD-Remote devices (`ddremote:<host>:<port>`) that need no ADB."""
        skip = existing_hosts or set()
        devices: list[DeviceInfo] = []
        for serial, rec in self._records.items():
            if not is_standalone_ddremote_serial(serial):
                continue
            ep = self._resolve_endpoint(serial, rec, allow_adb_forward=False)
            if not ep:
                continue
            host, port = ep
            if host in skip:
                continue
            conn_type = (
                DeviceConnectionType.TAILSCALE_WIRELESS
                if is_tailscale_ip(host)
                else DeviceConnectionType.LAN_WIRELESS
            )
            devices.append(
                DeviceInfo(
                    serial=serial,
                    state=DeviceState.ONLINE,
                    connection_type=conn_type,
                    remote_addr=f"{host}:{port}",
                    model=f"DD-Remote ({host})",
                    android_version="13+",
                    resolution="1080x2400",
                )
            )
        return devices

    def get_standalone_device(self, serial: str) -> DeviceInfo | None:
        if not is_standalone_ddremote_serial(serial):
            return None
        for dev in self.list_standalone_devices():
            if dev.serial == serial:
                return dev
        parsed = parse_standalone_ddremote_serial(serial)
        if not parsed:
            return None
        host, port = parsed
        conn_type = (
            DeviceConnectionType.TAILSCALE_WIRELESS
            if is_tailscale_ip(host)
            else DeviceConnectionType.LAN_WIRELESS
        )
        return DeviceInfo(
            serial=serial,
            state=DeviceState.ONLINE,
            connection_type=conn_type,
            remote_addr=f"{host}:{port}",
            model=f"DD-Remote ({host})",
            android_version="13+",
            resolution="1080x2400",
        )

    def remove_standalone_device(self, serial: str) -> bool:
        if serial in self._records:
            del self._records[serial]
            self._save_records()
            self.invalidate_cache(serial)
            return True
        return False

    def _resolve_standalone_session(
        self,
        serial: str,
        record: _StoredTransportRecord,
        *,
        probe_network: bool = False,
    ) -> _ResolvedSession:
        ep = self._resolve_endpoint(serial, record, allow_adb_forward=False)
        if not ep:
            st = DeviceTransportStatus(
                device_serial=serial,
                preferred_mode=TransportChannel.DD_REMOTE_VIRTUAL,
                active_channel=TransportChannel.DD_REMOTE_VIRTUAL,
                android_13_plus=True,
                active_display_id=record.bound_display_id or 1,
                active_resolution="1080x2400",
                detail="独立 DD-Remote 地址无效，请检查主机 IP 与端口",
                config=record.to_public_config(),
            )
            return _ResolvedSession(
                adapter=self._scrcpy_adapter,
                status=st,
                expires_at=time.monotonic() + self._cache_ttl_sec,
            )

        ep_host, ep_port = ep
        endpoint_str = f"{ep_host}:{ep_port}"
        dd_reachable = False
        dd_unlocked = False
        spki_hex = record.pinned_spki_sha256
        dd_status: DDRemoteHostStatus | None = None
        probe_note: str | None = None

        if record.token and record.unlock_grant:
            try:
                dd_status = self._dd.get_status(
                    ep_host,
                    ep_port,
                    record.token,
                    record.unlock_grant,
                    pinned_spki_sha256=record.pinned_spki_sha256,
                )
                dd_reachable = True
                dd_unlocked = True
                if dd_status.spki_sha256:
                    spki_hex = dd_status.spki_sha256
            except DDRemoteProtocolError as exc:
                if exc.status_code == 403 and exc.error_code == "locked":
                    dd_reachable = True
                    probe_note = "DD-Remote 会话已锁定，请输入访问密码解锁虚拟屏"
                elif exc.status_code == 401:
                    dd_reachable = True
                    probe_note = "DD-Remote 配对令牌已失效，请重新输入 6 位配对码配对"
                else:
                    probe_note = str(exc)
        elif probe_network or record.token:
            try:
                spki_hex = self._dd.probe_spki_sha256(ep_host, ep_port)
                dd_reachable = True
            except DDRemoteProtocolError as exc:
                probe_note = str(exc)

        display_id = (
            dd_status.display_id
            if dd_status and dd_status.display_id >= 1
            else (record.bound_display_id or 1)
        )
        res_w = dd_status.width if dd_status and dd_status.width else 1080
        res_h = dd_status.height if dd_status and dd_status.height else 2400
        res_str = f"{res_w}x{res_h}"

        detail = (
            f"独立 DD-Remote 虚拟屏已就绪（{endpoint_str}，displayId={display_id}，无需 ADB）"
            if dd_unlocked
            else (
                probe_note
                or (
                    "已完成 DD-Remote 配对，请输入访问密码解锁虚拟屏"
                    if record.token
                    else f"独立 DD-Remote 直连待配对（{endpoint_str}），请输入 6 位配对码"
                )
            )
        )
        st = DeviceTransportStatus(
            device_serial=serial,
            preferred_mode=TransportChannel.DD_REMOTE_VIRTUAL,
            active_channel=TransportChannel.DD_REMOTE_VIRTUAL,
            android_13_plus=True,
            dd_remote_installed=True,
            dd_remote_reachable=dd_reachable,
            dd_remote_paired=bool(record.token),
            dd_remote_unlocked=dd_unlocked,
            dd_remote_endpoint=endpoint_str,
            spki_sha256=spki_hex,
            active_display_id=display_id,
            active_resolution=res_str,
            detail=detail,
            config=record.to_public_config(),
        )
        adapter = DDRemoteVirtualTransport(
            self._adb,
            self._dd,
            display_id=display_id,
            resolution=(res_w, res_h),
            host=ep_host,
            port=ep_port,
            token=record.token,
            unlock_grant=record.unlock_grant,
            pinned_spki_sha256=spki_hex,
        )
        return _ResolvedSession(
            adapter=adapter,
            status=st,
            expires_at=time.monotonic() + self._cache_ttl_sec,
        )

    def _resolve_session(
        self,
        serial: str,
        *,
        device: DeviceInfo | None = None,
        probe_network: bool = False,
    ) -> _ResolvedSession:
        record = self._get_record(serial)
        if is_standalone_ddremote_serial(serial):
            return self._resolve_standalone_session(serial, record, probe_network=probe_network)
        dev = device or self._adb.get_device(serial, include_details=True)
        phys_w, phys_h = (
            self._parse_res_tuple(dev.resolution)
            if dev and dev.resolution
            else self._adb.get_screen_size(serial)
        )
        phys_res_str = f"{phys_w}x{phys_h}"

        if dev is None or dev.state != DeviceState.ONLINE:
            st = DeviceTransportStatus(
                device_serial=serial,
                preferred_mode=record.preferred_mode,
                active_channel=TransportChannel.SCRCPY_ADB,
                active_display_id=0,
                active_resolution=phys_res_str,
                dd_remote_paired=bool(record.token),
                dd_remote_unlocked=bool(record.unlock_grant),
                spki_sha256=record.pinned_spki_sha256,
                detail="设备未在线，默认待命于 Scrcpy/ADB 通道",
                config=record.to_public_config(),
            )
            return _ResolvedSession(
                adapter=self._scrcpy_adapter,
                status=st,
                expires_at=time.monotonic() + self._cache_ttl_sec,
            )

        sdk_int, is_13_plus, ver_label = self._resolve_sdk_and_android13(serial, dev)

        # 1A Rule 1: Explicit Scrcpy/ADB mode always stays on physical display 0
        if record.preferred_mode == TransportChannel.SCRCPY_ADB:
            st = DeviceTransportStatus(
                device_serial=serial,
                preferred_mode=record.preferred_mode,
                active_channel=TransportChannel.SCRCPY_ADB,
                sdk_int=sdk_int,
                android_13_plus=is_13_plus,
                dd_remote_paired=bool(record.token),
                dd_remote_unlocked=bool(record.unlock_grant),
                spki_sha256=record.pinned_spki_sha256,
                active_display_id=0,
                active_resolution=phys_res_str,
                fallback_active=False,
                detail="已手动指定 Scrcpy/ADB 物理屏直连通道 (displayId=0)",
                config=record.to_public_config(),
            )
            return _ResolvedSession(
                adapter=self._scrcpy_adapter,
                status=st,
                expires_at=time.monotonic() + self._cache_ttl_sec,
            )

        # 1A Rule 2: Android < 13 (e.g. c4afe37a on Android 11) -> auto-fallback to Scrcpy/ADB
        if not is_13_plus:
            reason = (
                f"DD-Remote 独立虚拟屏需 Android 13+ (SDK 33+)，当前设备为 Android {ver_label}"
                f"{f' (SDK {sdk_int})' if sdk_int else ''}，已自动回退 Scrcpy/ADB 通道"
            )
            st = DeviceTransportStatus(
                device_serial=serial,
                preferred_mode=record.preferred_mode,
                active_channel=TransportChannel.SCRCPY_ADB,
                sdk_int=sdk_int,
                android_13_plus=False,
                dd_remote_paired=bool(record.token),
                dd_remote_unlocked=bool(record.unlock_grant),
                spki_sha256=record.pinned_spki_sha256,
                active_display_id=0,
                active_resolution=phys_res_str,
                fallback_active=True,
                fallback_reason=reason,
                detail=reason,
                config=record.to_public_config(),
            )
            return _ResolvedSession(
                adapter=self._scrcpy_adapter,
                status=st,
                expires_at=time.monotonic() + self._cache_ttl_sec,
            )

        # Android 13+ path: check lockscreen, DD-Remote host, and virtual displays
        screen_locked = self._adb.is_screen_locked(serial)
        dd_installed = self._adb.is_package_installed(serial, DD_REMOTE_PACKAGE)
        vdisplays: list[VirtualDisplayInfo] = self._adb.list_virtual_displays(serial)

        should_probe_dd = (
            probe_network
            or bool(record.token)
            or bool(record.host)
            or dd_installed
            or record.preferred_mode == TransportChannel.DD_REMOTE_VIRTUAL
        )

        endpoint_tuple: tuple[str, int] | None = None
        endpoint_str: str | None = None
        dd_reachable = False
        spki_hex = record.pinned_spki_sha256
        dd_unlocked = False
        dd_status: DDRemoteHostStatus | None = None
        probe_note: str | None = None

        if should_probe_dd:
            try:
                endpoint_tuple = self._resolve_endpoint(
                    serial,
                    record,
                    dev,
                    allow_adb_forward=dd_installed or bool(record.token) or probe_network,
                )
            except ValueError as exc:
                probe_note = str(exc)

            if endpoint_tuple:
                ep_host, ep_port = endpoint_tuple
                endpoint_str = f"{ep_host}:{ep_port}"
                if record.token and record.unlock_grant:
                    try:
                        dd_status = self._dd.get_status(
                            ep_host,
                            ep_port,
                            record.token,
                            record.unlock_grant,
                            pinned_spki_sha256=record.pinned_spki_sha256,
                        )
                        dd_reachable = True
                        dd_unlocked = True
                        if dd_status.spki_sha256:
                            spki_hex = dd_status.spki_sha256
                    except DDRemoteProtocolError as exc:
                        if exc.status_code == 403 and exc.error_code == "locked":
                            dd_reachable = True
                            dd_unlocked = False
                            probe_note = "DD-Remote 会话已锁定，请输入访问密码解锁虚拟屏"
                        elif exc.status_code == 401:
                            dd_reachable = True
                            dd_unlocked = False
                            probe_note = "DD-Remote 配对令牌已失效，请重新输入 6 位配对码配对"
                        else:
                            probe_note = str(exc)
                elif probe_network or record.token:
                    try:
                        spki_hex = self._dd.probe_spki_sha256(ep_host, ep_port)
                        dd_reachable = True
                    except DDRemoteProtocolError as exc:
                        probe_note = str(exc)

        # Determine target virtual displayId (>= 1)
        chosen_vdisplay: VirtualDisplayInfo | None = None
        chosen_display_id = 0

        if record.bound_display_id and record.bound_display_id >= 1:
            chosen_display_id = record.bound_display_id
            chosen_vdisplay = next(
                (vd for vd in vdisplays if vd.display_id == chosen_display_id),
                None,
            )
        elif dd_status and dd_status.display_id >= 1:
            chosen_display_id = dd_status.display_id
            chosen_vdisplay = next(
                (vd for vd in vdisplays if vd.display_id == chosen_display_id),
                None,
            )
        else:
            dd_owned = next(
                (
                    vd
                    for vd in vdisplays
                    if vd.owner_package == DD_REMOTE_PACKAGE and vd.display_id >= 1
                ),
                None,
            )
            if dd_owned:
                chosen_vdisplay = dd_owned
                chosen_display_id = dd_owned.display_id
            elif (
                record.preferred_mode == TransportChannel.DD_REMOTE_VIRTUAL
                and vdisplays
                and vdisplays[0].display_id >= 1
            ):
                chosen_vdisplay = vdisplays[0]
                chosen_display_id = vdisplays[0].display_id

        is_wireless = dev.connection_type in (
            DeviceConnectionType.LAN_WIRELESS,
            DeviceConnectionType.TAILSCALE_WIRELESS,
        )
        wants_virtual = (
            record.preferred_mode == TransportChannel.DD_REMOTE_VIRTUAL
            or dd_unlocked
            or chosen_display_id >= 1
            or (record.preferred_mode == TransportChannel.AUTO and (is_wireless or screen_locked))
        )

        # Activate DDRemoteVirtualTransport when DD-Remote is unlocked or displayId >= 1 is bound
        if wants_virtual and (dd_unlocked or chosen_display_id >= 1):
            eff_display_id = chosen_display_id if chosen_display_id >= 1 else 1
            vw = (
                (dd_status.width if dd_status and dd_status.width else None)
                or (chosen_vdisplay.width if chosen_vdisplay and chosen_vdisplay.width else None)
                or phys_w
            )
            vh = (
                (dd_status.height if dd_status and dd_status.height else None)
                or (chosen_vdisplay.height if chosen_vdisplay and chosen_vdisplay.height else None)
                or phys_h
            )
            vres_str = f"{vw}x{vh}"
            ep_host = endpoint_tuple[0] if endpoint_tuple else None
            ep_port = endpoint_tuple[1] if endpoint_tuple else record.port
            adapter = DDRemoteVirtualTransport(
                adb=self._adb,
                dd_client=self._dd,
                display_id=eff_display_id,
                resolution=(vw, vh),
                host=ep_host if dd_unlocked else None,
                port=ep_port,
                token=record.token if dd_unlocked else None,
                unlock_grant=record.unlock_grant if dd_unlocked else None,
                pinned_spki_sha256=spki_hex,
            )
            mode_note = (
                f"DD-Remote 虚拟屏协议已直连 ({endpoint_str}, displayId={eff_display_id})"
                if dd_unlocked
                else f"无线 ADB 虚拟屏桥接已启用 (displayId={eff_display_id})"
            )
            if screen_locked:
                mode_note += " · 物理屏锁屏独立运行中"

            st = DeviceTransportStatus(
                device_serial=serial,
                preferred_mode=record.preferred_mode,
                active_channel=TransportChannel.DD_REMOTE_VIRTUAL,
                sdk_int=sdk_int,
                android_13_plus=True,
                screen_locked=screen_locked,
                dd_remote_installed=dd_installed,
                dd_remote_reachable=dd_reachable,
                dd_remote_paired=bool(record.token),
                dd_remote_unlocked=dd_unlocked,
                dd_remote_endpoint=endpoint_str,
                spki_sha256=spki_hex,
                active_display_id=eff_display_id,
                active_resolution=vres_str,
                virtual_displays=vdisplays,
                fallback_active=False,
                fallback_reason=None,
                detail=mode_note,
                config=record.to_public_config(),
            )
            return _ResolvedSession(
                adapter=adapter,
                status=st,
                expires_at=time.monotonic() + self._cache_ttl_sec,
            )

        # Android 13+ fallback to Scrcpy/ADB when virtual screen is not yet paired/unlocked
        fallback_needed = (
            record.preferred_mode == TransportChannel.DD_REMOTE_VIRTUAL
            or screen_locked
            or is_wireless
        )
        if not dd_installed:
            fb_reason = (
                "Android 13+ 设备未安装 DD-Remote 被控端 (com.ybblab.ddremote) 且无活动虚拟屏，"
                "当前使用 Scrcpy/ADB 物理屏通道"
            )
        elif not record.token:
            fb_reason = (
                "已检测到 DD-Remote 被控端，完成 6 位配对码配对与密码解锁后即可启用锁屏虚拟屏"
            )
        elif not dd_unlocked:
            fb_reason = (
                probe_note or "DD-Remote 已配对但尚未解锁访问密码，当前回退 Scrcpy/ADB 物理屏通道"
            )
        else:
            fb_reason = probe_note or "当前使用 Scrcpy/ADB 物理屏通道 (displayId=0)"

        st = DeviceTransportStatus(
            device_serial=serial,
            preferred_mode=record.preferred_mode,
            active_channel=TransportChannel.SCRCPY_ADB,
            sdk_int=sdk_int,
            android_13_plus=True,
            screen_locked=screen_locked,
            dd_remote_installed=dd_installed,
            dd_remote_reachable=dd_reachable,
            dd_remote_paired=bool(record.token),
            dd_remote_unlocked=dd_unlocked,
            dd_remote_endpoint=endpoint_str,
            spki_sha256=spki_hex,
            active_display_id=0,
            active_resolution=phys_res_str,
            virtual_displays=vdisplays,
            fallback_active=fallback_needed,
            fallback_reason=fb_reason if fallback_needed else None,
            detail=fb_reason,
            config=record.to_public_config(),
        )
        return _ResolvedSession(
            adapter=self._scrcpy_adapter,
            status=st,
            expires_at=time.monotonic() + self._cache_ttl_sec,
        )

    def _get_cached_or_resolve(
        self,
        serial: str,
        *,
        device: DeviceInfo | None = None,
        probe_network: bool = False,
    ) -> _ResolvedSession:
        now = time.monotonic()
        cached = self._cache.get(serial)
        if not probe_network and cached is not None and cached.expires_at > now:
            return cached
        resolved = self._resolve_session(serial, device=device, probe_network=probe_network)
        self._cache[serial] = resolved
        return resolved

    def get_status(
        self,
        serial: str,
        *,
        device: DeviceInfo | None = None,
        probe_network: bool = False,
    ) -> DeviceTransportStatus:
        return self._get_cached_or_resolve(
            serial,
            device=device,
            probe_network=probe_network,
        ).status

    def get_adapter(self, serial: str) -> TransportAdapter:
        return self._get_cached_or_resolve(serial).adapter

    # Convenience proxy methods matching TransportAdapter for WS & AI Engines
    def capture_frame(self, serial: str) -> tuple[bytes | None, str]:
        return self.get_adapter(serial).capture_frame(serial)

    def get_resolution(self, serial: str) -> tuple[int, int]:
        return self.get_adapter(serial).get_resolution(serial)

    def get_active_display_id(self, serial: str) -> int:
        return self.get_adapter(serial).get_active_display_id(serial)

    def tap(self, serial: str, x: int, y: int) -> bool:
        return self.get_adapter(serial).tap(serial, x, y)

    def swipe(
        self,
        serial: str,
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        duration_ms: int = 300,
    ) -> bool:
        return self.get_adapter(serial).swipe(serial, x1, y1, x2, y2, duration_ms=duration_ms)

    def keyevent(self, serial: str, keycode: str | int) -> bool:
        return self.get_adapter(serial).keyevent(serial, keycode)

    def input_text(self, serial: str, text: str) -> bool:
        return self.get_adapter(serial).input_text(serial, text)

    def configure_device(
        self,
        serial: str,
        payload: TransportConfigureRequest,
    ) -> TransportActionResponse:
        rec = self._get_record(serial)
        clean_host: str | None = None
        if payload.host and payload.host.strip():
            _, clean_host, _ = normalize_wireless_endpoint(
                payload.host.strip(),
                default_port=payload.port,
                require_port=False,
            )

        rec.preferred_mode = payload.preferred_mode
        rec.host = clean_host
        rec.port = payload.port
        rec.use_adb_forward = payload.use_adb_forward
        rec.bound_display_id = (
            payload.bound_display_id
            if payload.bound_display_id is not None and payload.bound_display_id > 0
            else None
        )
        self._records[serial] = rec
        self._save_records()
        self.invalidate_cache(serial)

        status = self.get_status(serial, probe_network=False)
        return TransportActionResponse(
            success=True,
            message=(
                f"已更新设备 {serial} 传输通道配置"
                f"（当前生效：{status.active_channel}，displayId={status.active_display_id}）"
            ),
            status=status,
        )

    def pair_dd_remote(
        self,
        serial: str,
        payload: DDRemotePairRequest,
    ) -> TransportActionResponse:
        code = validate_pairing_code(payload.code)
        rec = self._get_record(serial)
        if payload.host is not None:
            if payload.host.strip():
                _, rec.host, _ = normalize_wireless_endpoint(
                    payload.host.strip(),
                    default_port=payload.port,
                    require_port=False,
                )
            else:
                rec.host = None
        rec.port = payload.port
        rec.use_adb_forward = payload.use_adb_forward

        expected_spki = normalize_spki_hex(payload.expected_spki_sha256)
        endpoint = self._resolve_endpoint(serial, rec, allow_adb_forward=True)
        if endpoint is None:
            status = self.get_status(serial, probe_network=False)
            return TransportActionResponse(
                success=False,
                message="未能解析 DD-Remote 目标地址，请确认无线/USB ADB 在线或手动填写手机 IP",
                status=status,
            )

        ep_host, ep_port = endpoint
        try:
            paired = self._dd.pair(
                ep_host,
                ep_port,
                code,
                expected_spki_sha256=expected_spki,
                client_name=payload.client_name,
            )
        except DDRemoteProtocolError as exc:
            status = self.get_status(serial, probe_network=False)
            return TransportActionResponse(
                success=False,
                message=str(exc),
                status=status,
            )

        rec.token = paired["token"]
        rec.pinned_spki_sha256 = paired["spki_sha256"]
        rec.unlock_grant = None
        self._records[serial] = rec
        self._save_records()
        self.invalidate_cache(serial)

        status = self.get_status(serial, probe_network=True)
        return TransportActionResponse(
            success=True,
            message=(
                f"已成功与 DD-Remote ({ep_host}:{ep_port}) 完成安全配对并固定公钥指纹，"
                "请继续输入访问密码解锁虚拟屏会话"
            ),
            status=status,
        )

    def unlock_dd_remote(
        self,
        serial: str,
        payload: DDRemoteUnlockRequest,
    ) -> TransportActionResponse:
        rec = self._get_record(serial)
        if not rec.token:
            status = self.get_status(serial, probe_network=False)
            return TransportActionResponse(
                success=False,
                message="该设备尚未完成 DD-Remote 配对，请先输入 6 位配对码完成配对",
                status=status,
            )

        endpoint = self._resolve_endpoint(serial, rec, allow_adb_forward=True)
        if endpoint is None:
            status = self.get_status(serial, probe_network=False)
            return TransportActionResponse(
                success=False,
                message="未能解析 DD-Remote 连接端点，请检查无线 ADB 或目标 IP 配置",
                status=status,
            )

        ep_host, ep_port = endpoint
        try:
            grant = self._dd.unlock(
                ep_host,
                ep_port,
                rec.token,
                payload.password,
                pinned_spki_sha256=rec.pinned_spki_sha256,
            )
        except DDRemoteProtocolError as exc:
            status = self.get_status(serial, probe_network=False)
            return TransportActionResponse(
                success=False,
                message=str(exc),
                status=status,
            )

        rec.unlock_grant = grant
        self._records[serial] = rec
        self._save_records()
        self.invalidate_cache(serial)

        status = self.get_status(serial, probe_network=True)
        return TransportActionResponse(
            success=True,
            message=(
                f"DD-Remote 虚拟屏解锁成功（当前通道：{status.active_channel}，"
                f"displayId={status.active_display_id}）"
            ),
            status=status,
        )

    def launch_on_active_display(
        self,
        serial: str,
        payload: VirtualDisplayLaunchRequest,
    ) -> TransportActionResponse:
        resolved = self._get_cached_or_resolve(serial)
        ok, msg = resolved.adapter.launch_app(serial, payload.component_or_package)
        self.invalidate_cache(serial)
        next_status = self.get_status(serial, probe_network=False)
        return TransportActionResponse(
            success=ok,
            message=msg,
            status=next_status,
        )

    def power_action(self, serial: str) -> bool:
        """Smart Power button: wake into password unlock screen when off/locked, else sleep."""
        if is_standalone_ddremote_serial(serial):
            return self.keyevent(serial, 26)
        return self._adb.power_or_wake_unlock(serial)
