"""ADB device discovery, wireless ADB pairing/connection, and Mobilerun Portal health checks."""

from __future__ import annotations

import ipaddress
import re
import shutil
import subprocess
import time

from app.devices.base import DeviceBridge
from app.schemas.device import (
    DeviceConnectionType,
    DeviceInfo,
    DevicePlatform,
    DeviceState,
    PortalStatus,
)
from app.schemas.network import (
    DiscoveredWirelessEndpoint,
    WirelessActionResponse,
    WirelessDiscoverySource,
)
from app.schemas.transport import VirtualDisplayInfo
from app.services.tailscale_manager import extract_host_from_endpoint, is_tailscale_ip

DD_REMOTE_PACKAGE = "com.ybblab.ddremote"
_SAFE_COMPONENT_RE = re.compile(
    r"^[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)+(?:\/\.?[A-Za-z0-9_$]+(?:\.[A-Za-z0-9_$]+)*)?$"
)

PORTAL_PACKAGE_CANDIDATES = (
    "com.mobilerun.portal",
    "com.droidrun.portal",
    "ai.mobilerun.portal",
)

_FOREGROUND_PKG_RE = re.compile(
    r"(?:mCurrentFocus|mFocusedApp|topResumedActivity|mResumedActivity)"
    r"[^\n]*?\s([a-zA-Z0-9_]+(?:\.[a-zA-Z0-9_]+)+)/"
)
_SAFE_HOSTNAME_RE = re.compile(r"^[a-zA-Z0-9](?:[a-zA-Z0-9._-]{0,251}[a-zA-Z0-9])?$")
_PAIRING_CODE_RE = re.compile(r"^[0-9A-Za-z-]{4,16}$")
_WLAN_INET_RE = re.compile(r"\binet\s+(\d{1,3}(?:\.\d{1,3}){3})(?:/\d+)?\b")
_WLAN_ROUTE_SRC_RE = re.compile(r"\bdev\s+wlan\d+\b[^\n]*?\bsrc\s+(\d{1,3}(?:\.\d{1,3}){3})\b")
_MDNS_LINE_RE = re.compile(r"^(\S+)\s+(_adb[a-zA-Z0-9._-]*)\s+(\S+)\s*$")


def normalize_wireless_endpoint(
    raw_address: str,
    default_port: int = 5555,
    require_port: bool = False,
) -> tuple[str, str, int]:
    """Validate and normalize `host` / `host:port` / `[ipv6]:port` into `(address, host, port)`.

    Raises `ValueError` on malformed hosts, invalid ports, or CLI flag injection attempts.
    """
    cleaned = raw_address.strip()
    if not cleaned or cleaned.startswith("-") or any(ch.isspace() for ch in cleaned):
        raise ValueError("无效的无线 ADB 地址格式（禁止空白字符或连字符开头）")

    host_part: str
    port_str: str | None = None

    if cleaned.startswith("["):
        end_idx = cleaned.find("]")
        if end_idx == -1:
            raise ValueError("IPv6 地址缺少右括号 `]`")
        host_part = cleaned[1:end_idx].strip()
        rest = cleaned[end_idx + 1 :].strip()
        if rest:
            if not rest.startswith(":"):
                raise ValueError("IPv6 地址端口格式错误，应为 `[ipv6]:port`")
            port_str = rest[1:]
        try:
            ipaddress.IPv6Address(host_part)
        except ValueError as exc:
            raise ValueError(f"无效的 IPv6 地址: {host_part}") from exc
        formatted_host = f"[{host_part}]"
    else:
        if cleaned.count(":") > 1:
            # Bare IPv6 without port
            try:
                ipaddress.IPv6Address(cleaned)
            except ValueError as exc:
                raise ValueError("IPv6 带端口时请使用 `[ipv6]:port` 格式") from exc
            host_part = cleaned
            formatted_host = f"[{host_part}]"
        elif ":" in cleaned:
            host_part, port_str = cleaned.rsplit(":", 1)
            host_part = host_part.strip()
            formatted_host = host_part
        else:
            host_part = cleaned
            formatted_host = host_part

        if not formatted_host.startswith("["):
            if not host_part or host_part.startswith("-"):
                raise ValueError("无效的主机名或 IP 地址")
            try:
                ipaddress.IPv4Address(host_part)
            except ValueError:
                if not _SAFE_HOSTNAME_RE.match(host_part):
                    raise ValueError(f"无效的 IPv4 或主机名: {host_part}") from None

    if port_str is None or port_str == "":
        if require_port:
            raise ValueError("无线配对必须显式包含端口号（格式：`IP:配对端口`）")
        port = default_port
    else:
        if not port_str.isdigit():
            raise ValueError(f"端口号必须为数字: {port_str}")
        port = int(port_str)

    if not (1 <= port <= 65535):
        raise ValueError(f"端口号超出有效范围 (1~65535): {port}")

    return f"{formatted_host}:{port}", host_part, port


def validate_pairing_code(raw_code: str) -> str:
    code = raw_code.strip()
    if not code or code.startswith("-") or not _PAIRING_CODE_RE.match(code):
        raise ValueError("无效的无线调试配对码（请输入手机显示的 6 位数字/字母配对码）")
    return code


def classify_device_serial(serial: str) -> tuple[DeviceConnectionType, str | None]:
    """Classify an ADB serial into USB, LAN wireless, or Tailscale wireless."""
    cleaned = serial.strip()
    if not cleaned or cleaned.startswith("emulator-"):
        return DeviceConnectionType.USB, None

    lower = cleaned.lower()
    if "._adb-tls-connect._tcp" in lower or "._adb._tcp" in lower:
        return DeviceConnectionType.LAN_WIRELESS, cleaned

    host = extract_host_from_endpoint(cleaned)
    if host:
        _, _, port_part = cleaned.rpartition(":")
        if port_part.isdigit():
            if is_tailscale_ip(host):
                return DeviceConnectionType.TAILSCALE_WIRELESS, cleaned
            return DeviceConnectionType.LAN_WIRELESS, cleaned

    return DeviceConnectionType.USB, None


class ADBManager(DeviceBridge):
    """Thin wrapper around the local `adb` CLI for Android devices."""

    platform = DevicePlatform.ANDROID

    def __init__(self, adb_path: str | None = None, timeout: float = 8.0) -> None:
        self._adb_path = adb_path or shutil.which("adb") or "adb"
        self._timeout = timeout

    def is_available(self) -> bool:
        try:
            proc = self._run(["version"])
            return proc.returncode == 0
        except OSError:
            return False

    def _run(self, args: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [self._adb_path, *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=self._timeout,
            check=False,
        )

    def _run_device_shell(self, serial: str, shell_args: list[str]) -> str:
        proc = self._run(["-s", serial, "shell", *shell_args])
        if proc.returncode != 0:
            return ""
        return proc.stdout.strip()

    @staticmethod
    def parse_devices_output(raw_output: str) -> list[DeviceInfo]:
        devices: list[DeviceInfo] = []
        for line in raw_output.splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("List of devices") or stripped.startswith("*"):
                continue
            parts = stripped.split()
            if len(parts) < 2:
                continue
            serial, raw_state = parts[0], parts[1]
            try:
                state = DeviceState(raw_state)
            except ValueError:
                state = DeviceState.UNKNOWN

            kv: dict[str, str] = {}
            for token in parts[2:]:
                if ":" in token:
                    key, val = token.split(":", 1)
                    kv[key] = val

            conn_type, remote_addr = classify_device_serial(serial)
            devices.append(
                DeviceInfo(
                    serial=serial,
                    state=state,
                    connection_type=conn_type,
                    remote_addr=remote_addr,
                    model=kv.get("model"),
                    product=kv.get("product"),
                    device=kv.get("device"),
                    transport_id=kv.get("transport_id"),
                )
            )
        return devices

    def list_devices(self, include_details: bool = False) -> list[DeviceInfo]:
        try:
            proc = self._run(["devices", "-l"])
        except OSError:
            return []
        if proc.returncode != 0:
            return []

        devices = self.parse_devices_output(proc.stdout)
        if include_details:
            for dev in devices:
                if dev.state == DeviceState.ONLINE:
                    self._enrich_device(dev)
        return devices

    def get_device(self, serial: str, include_details: bool = True) -> DeviceInfo | None:
        for dev in self.list_devices(include_details=False):
            if dev.serial == serial:
                if include_details and dev.state == DeviceState.ONLINE:
                    self._enrich_device(dev)
                return dev
        return None

    def _enrich_device(self, dev: DeviceInfo) -> None:
        size_out = self._run_device_shell(dev.serial, ["wm", "size"])
        match = re.search(r"(\d+x\d+)", size_out)
        if match:
            dev.resolution = match.group(1)

        android_ver = self._run_device_shell(dev.serial, ["getprop", "ro.build.version.release"])
        if android_ver:
            dev.android_version = android_ver

        if dev.connection_type == DeviceConnectionType.USB and not dev.remote_addr:
            wlan_ip = self.get_device_wlan_ip(dev.serial)
            if wlan_ip:
                dev.remote_addr = wlan_ip

        dev.portal = self.check_portal_status(dev.serial)

    def get_device_wlan_ip(self, serial: str) -> str | None:
        """Detect the active Wi-Fi IPv4 address (`wlan0`) of a connected device."""
        try:
            addr_out = self._run_device_shell(serial, ["ip", "-f", "inet", "addr", "show", "wlan0"])
        except subprocess.TimeoutExpired:
            return None
        match = _WLAN_INET_RE.search(addr_out)
        if match:
            return match.group(1)

        try:
            route_out = self._run_device_shell(serial, ["ip", "route"])
        except subprocess.TimeoutExpired:
            return None
        route_match = _WLAN_ROUTE_SRC_RE.search(route_out)
        return route_match.group(1) if route_match else None

    @staticmethod
    def parse_mdns_services(
        raw_output: str,
        connected_serials: set[str] | None = None,
    ) -> list[DiscoveredWirelessEndpoint]:
        """Parse `adb mdns services` stdout into structured wireless endpoints."""
        active = connected_serials or set()
        results: list[DiscoveredWirelessEndpoint] = []
        seen: set[tuple[str, str]] = set()

        for line in raw_output.splitlines():
            stripped = line.strip()
            if not stripped or stripped.lower().startswith("list of discovered"):
                continue
            match = _MDNS_LINE_RE.match(stripped)
            if not match:
                continue
            instance_name, service_type, raw_endpoint = match.groups()
            try:
                norm_addr, host, port = normalize_wireless_endpoint(
                    raw_endpoint,
                    require_port=True,
                )
            except ValueError:
                continue

            svc_clean = service_type.rstrip(".")
            if "_adb-tls-pairing" in svc_clean:
                source = WirelessDiscoverySource.MDNS_PAIRING
                requires_pairing = True
                detail = f"mDNS 无线调试配对端口 ({svc_clean})"
            else:
                source = WirelessDiscoverySource.MDNS_CONNECT
                requires_pairing = False
                detail = f"mDNS 无线调试直连端口 ({svc_clean})"

            dedup_key = (norm_addr, source.value)
            if dedup_key in seen:
                continue
            seen.add(dedup_key)

            already = norm_addr in active or any(instance_name in s for s in active)
            results.append(
                DiscoveredWirelessEndpoint(
                    name=instance_name,
                    address=norm_addr,
                    host=host,
                    port=port,
                    source=source,
                    requires_pairing=requires_pairing,
                    already_connected=already,
                    detail=detail,
                )
            )
        return results

    def list_mdns_services(
        self,
        connected_serials: set[str] | None = None,
    ) -> list[DiscoveredWirelessEndpoint]:
        try:
            proc = self._run(["mdns", "services"])
        except (OSError, subprocess.TimeoutExpired):
            return []
        if proc.returncode != 0:
            return []
        return self.parse_mdns_services(proc.stdout, connected_serials=connected_serials)

    def pair_wireless(self, address: str, pairing_code: str) -> WirelessActionResponse:
        """Pair with an Android 11+ Wireless Debugging endpoint using a pairing code."""
        norm_addr, _, _ = normalize_wireless_endpoint(address, require_port=True)
        code = validate_pairing_code(pairing_code)
        try:
            proc = self._run(["pair", norm_addr, code])
        except subprocess.TimeoutExpired:
            return WirelessActionResponse(
                success=False,
                address=norm_addr,
                message=(
                    f"配对 {norm_addr} 超时，请确认电脑与手机在同一网络且配对弹窗仍处于打开状态"
                ),
            )
        except OSError as exc:
            return WirelessActionResponse(
                success=False,
                address=norm_addr,
                message=f"无法调用 ADB 执行配对: {exc}",
            )

        combined = "\n".join(
            part.strip() for part in (proc.stdout, proc.stderr) if part and part.strip()
        )
        lower = combined.lower()
        ok = proc.returncode == 0 and (
            "successfully paired" in lower
            or ("failed" not in lower and "error" not in lower and "cannot" not in lower)
        )
        return WirelessActionResponse(
            success=ok,
            address=norm_addr,
            message=(
                f"已成功与 {norm_addr} 完成无线配对，现在可使用无线调试连接端口直连"
                if ok
                else f"无线配对失败：{combined or '请检查配对端口与 6 位配对码是否已刷新'}"
            ),
            raw_output=combined or None,
        )

    def connect_wireless(
        self,
        address: str,
        default_port: int = 5555,
    ) -> WirelessActionResponse:
        """Connect to a wireless ADB target (`host` or `host:port`)."""
        norm_addr, _, _ = normalize_wireless_endpoint(
            address,
            default_port=default_port,
            require_port=False,
        )
        try:
            proc = self._run(["connect", norm_addr])
        except subprocess.TimeoutExpired:
            return WirelessActionResponse(
                success=False,
                address=norm_addr,
                message=f"连接 {norm_addr} 超时，请检查目标 IP、网络组网连通性及手机无线调试开关",
            )
        except OSError as exc:
            return WirelessActionResponse(
                success=False,
                address=norm_addr,
                message=f"无法调用 ADB 执行无线连接: {exc}",
            )

        combined = "\n".join(
            part.strip() for part in (proc.stdout, proc.stderr) if part and part.strip()
        )
        lower = combined.lower()

        if "already connected to" in lower:
            return WirelessActionResponse(
                success=True,
                address=norm_addr,
                message=f"设备 {norm_addr} 已处于无线连接状态",
                raw_output=combined or None,
            )
        if "failed to authenticate" in lower:
            return WirelessActionResponse(
                success=True,
                address=norm_addr,
                message=f"已连接至 {norm_addr}，请在手机屏幕弹窗上勾选并点击「允许调试」完成授权",
                raw_output=combined or None,
            )
        if (
            proc.returncode == 0
            and "connected to" in lower
            and "cannot connect" not in lower
            and "failed to connect" not in lower
            and "unable to connect" not in lower
        ):
            return WirelessActionResponse(
                success=True,
                address=norm_addr,
                message=f"已成功无线连接至 {norm_addr}",
                raw_output=combined or None,
            )

        return WirelessActionResponse(
            success=False,
            address=norm_addr,
            message=f"无线连接 {norm_addr} 失败：{combined or '目标拒绝连接或未开启无线调试'}",
            raw_output=combined or None,
        )

    def disconnect_wireless(
        self,
        address: str | None = None,
        default_port: int = 5555,
    ) -> WirelessActionResponse:
        """Disconnect a specific wireless ADB endpoint or all wireless devices."""
        args = ["disconnect"]
        norm_addr: str | None = None
        if address and address.strip():
            raw = address.strip()
            if raw.startswith("-") or any(ch.isspace() for ch in raw):
                raise ValueError("无效的断开连接目标地址")
            if "._adb-tls-connect._tcp" in raw.lower() or "._adb._tcp" in raw.lower():
                norm_addr = raw
            else:
                norm_addr, _, _ = normalize_wireless_endpoint(
                    raw,
                    default_port=default_port,
                    require_port=False,
                )
            args.append(norm_addr)

        try:
            proc = self._run(args)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return WirelessActionResponse(
                success=False,
                address=norm_addr,
                message=f"断开无线连接失败: {exc}",
            )

        combined = "\n".join(
            part.strip() for part in (proc.stdout, proc.stderr) if part and part.strip()
        )
        ok = proc.returncode == 0 and "error:" not in combined.lower()
        target_label = norm_addr or "全部无线设备"
        return WirelessActionResponse(
            success=ok,
            address=norm_addr,
            message=(f"已断开 {target_label}" if ok else f"断开 {target_label} 失败：{combined}"),
            raw_output=combined or None,
        )

    def enable_tcpip(
        self,
        serial: str,
        port: int = 5555,
        auto_connect: bool = True,
    ) -> WirelessActionResponse:
        """Switch a USB-connected device to wireless TCP/IP mode and optionally connect."""
        if not (1024 <= port <= 65535):
            raise ValueError("TCP/IP 端口号需在 1024 ~ 65535 之间")

        wlan_ip = self.get_device_wlan_ip(serial)
        try:
            proc = self._run(["-s", serial, "tcpip", str(port)])
        except (OSError, subprocess.TimeoutExpired) as exc:
            return WirelessActionResponse(
                success=False,
                message=f"切换设备 {serial} 至 TCP/IP {port} 失败: {exc}",
            )

        combined = "\n".join(
            part.strip() for part in (proc.stdout, proc.stderr) if part and part.strip()
        )
        if proc.returncode != 0 or "error:" in combined.lower():
            return WirelessActionResponse(
                success=False,
                message=f"开启无线 TCP/IP 端口失败：{combined or '请确认 USB 设备在线'}",
                raw_output=combined or None,
            )

        target_addr = f"{wlan_ip}:{port}" if wlan_ip else None
        if auto_connect and target_addr:
            time.sleep(0.5)
            conn_res = self.connect_wireless(target_addr, default_port=port)
            if conn_res.success:
                return WirelessActionResponse(
                    success=True,
                    address=target_addr,
                    message=(
                        f"已开启 TCP/IP {port} 并自动无线连接至 {target_addr}（现在可拔除 USB 线）"
                    ),
                    raw_output=f"{combined}\n{conn_res.raw_output or ''}".strip(),
                )
            return WirelessActionResponse(
                success=True,
                address=target_addr,
                message=(
                    f"已开启 TCP/IP {port}（手机 Wi-Fi 地址 {target_addr}），"
                    f"自动回连未就绪：{conn_res.message}"
                ),
                raw_output=f"{combined}\n{conn_res.raw_output or ''}".strip(),
            )

        hint = (
            f"目标地址 {target_addr}"
            if target_addr
            else "请确认手机已接入 Wi-Fi 或 Tailscale 后手动连接"
        )
        return WirelessActionResponse(
            success=True,
            address=target_addr,
            message=f"设备 {serial} 已开启无线 TCP/IP 端口 {port}（{hint}）",
            raw_output=combined or None,
        )

    def check_portal_status(self, serial: str) -> PortalStatus:
        packages_out = self._run_device_shell(serial, ["pm", "list", "packages"])
        installed_pkg: str | None = None
        for candidate in PORTAL_PACKAGE_CANDIDATES:
            if f"package:{candidate}" in packages_out:
                installed_pkg = candidate
                break

        if not installed_pkg:
            return PortalStatus(
                installed=False,
                detail="Portal package not found (com.droidrun.portal / ai.mobilerun.portal).",
            )

        enabled_services = self._run_device_shell(
            serial, ["settings", "get", "secure", "enabled_accessibility_services"]
        )
        accessibility_enabled = installed_pkg in enabled_services

        pid_out = self._run_device_shell(serial, ["pidof", installed_pkg])
        running = bool(pid_out.strip())

        return PortalStatus(
            installed=True,
            package_name=installed_pkg,
            accessibility_enabled=accessibility_enabled,
            running=running,
            detail="OK" if accessibility_enabled else "Accessibility service disabled",
        )

    @staticmethod
    def parse_major_android_version(android_version: str | None) -> int | None:
        """Extract major Android release number (e.g. `'11'` -> `11`, `'14.0'` -> `14`)."""
        if not android_version:
            return None
        match = re.match(r"^\s*(\d+)", android_version)
        return int(match.group(1)) if match else None

    def get_sdk_int(self, serial: str) -> int | None:
        """Read `ro.build.version.sdk` (e.g. 30 for Android 11, 33+ for Android 13+)."""
        out = self._run_device_shell(serial, ["getprop", "ro.build.version.sdk"])
        cleaned = out.strip()
        return int(cleaned) if cleaned.isdigit() else None

    @staticmethod
    def parse_screen_locked(dumpsys_output: str) -> bool:
        """Determine whether the physical screen is locked or powered off from `dumpsys` output."""
        if not dumpsys_output:
            return False
        lower = dumpsys_output.lower()
        lock_markers = (
            "mdreaminglockscreen=true",
            "isstatusbarKeyguard=true".lower(),
            "mkeyguardshowing=true",
            "showing=true",
            "display power: state=off",
            "mholdingdisplaysuspendblocker=false",
        )
        if "mshowinglockscreen=true" in lower:
            return True
        if "mshowinglockscreen=false" in lower and "display power: state=on" in lower:
            return False
        return any(marker in lower for marker in lock_markers)

    def is_screen_locked(self, serial: str) -> bool:
        out_policy = self._run_device_shell(serial, ["dumpsys", "window", "policy"])
        if out_policy and self.parse_screen_locked(out_policy):
            return True
        out_power = self._run_device_shell(serial, ["dumpsys", "power"])
        return self.parse_screen_locked(out_power)

    def is_package_installed(self, serial: str, package_name: str = DD_REMOTE_PACKAGE) -> bool:
        if not re.match(r"^[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)+$", package_name):
            return False
        out = self._run_device_shell(serial, ["pm", "path", package_name])
        return "package:" in out

    @staticmethod
    def parse_virtual_displays(dumpsys_output: str) -> list[VirtualDisplayInfo]:
        """Parse non-default (`displayId >= 1`) virtual displays from `dumpsys display`."""
        if not dumpsys_output:
            return []

        displays: dict[int, VirtualDisplayInfo] = {}
        header_re = re.compile(
            r"(?:\bDisplay\s+(?:id\s+)?(\d+)\b|\bmDisplayId=(\d+)\b|\bdisplayId=(\d+)\b)"
        )
        info_block_re = re.compile(
            r"DisplayDeviceInfo\{\"([^\"]+)\"[^\n}]*?"
            r"(\d+)\s*x\s*(\d+)[^\n}]*?"
            r"density\s+(\d+)",
            re.IGNORECASE,
        )

        current_id: int | None = None
        for line in dumpsys_output.splitlines():
            id_match = header_re.search(line)
            if id_match:
                raw_id = next((g for g in id_match.groups() if g is not None), None)
                if raw_id is not None:
                    current_id = int(raw_id)

            if current_id is None or current_id <= 0:
                continue

            existing = displays.get(current_id) or VirtualDisplayInfo(display_id=current_id)
            info_m = info_block_re.search(line)
            if info_m:
                name, w_str, h_str, dpi_str = info_m.groups()
                existing.name = existing.name or name
                existing.width = existing.width or int(w_str)
                existing.height = existing.height or int(h_str)
                existing.density_dpi = existing.density_dpi or int(dpi_str)

            if not existing.owner_package:
                owner_m = re.search(
                    r"(?:ownerPackageName=|owner\s+)([A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)+)",
                    line,
                )
                if owner_m:
                    existing.owner_package = owner_m.group(1)

            if not existing.width or not existing.height:
                wh_m = re.search(
                    r"(?:real\s+|width=)(\d+)\s*(?:x|,?\s*height=)\s*(\d+)",
                    line,
                )
                if wh_m:
                    existing.width = int(wh_m.group(1))
                    existing.height = int(wh_m.group(2))

            if not existing.name:
                name_m = re.search(r'name="([^"]+)"', line)
                if name_m:
                    existing.name = name_m.group(1)

            if not existing.state:
                st_m = re.search(
                    r"\bstate(?:=|\s+)(ON|OFF|DOZE|DOZE_SUSPEND|VR)\b",
                    line,
                    re.IGNORECASE,
                )
                if st_m:
                    existing.state = st_m.group(1).upper()

            displays[current_id] = existing

        return sorted(displays.values(), key=lambda d: d.display_id)

    def list_virtual_displays(self, serial: str) -> list[VirtualDisplayInfo]:
        out = self._run_device_shell(serial, ["dumpsys", "display"])
        return self.parse_virtual_displays(out)

    def ensure_port_forward(
        self,
        serial: str,
        remote_port: int = 47820,
        local_port: int = 0,
    ) -> int | None:
        """Create or reuse `adb -s <serial> forward tcp:<local> tcp:<remote_port>`."""
        if not (1 <= remote_port <= 65535) or not (0 <= local_port <= 65535):
            raise ValueError("无效的 ADB 端口转发参数")
        try:
            listed = self._run(["-s", serial, "forward", "--list"])
            if listed.returncode == 0:
                target_suffix = f"tcp:{remote_port}"
                for line in listed.stdout.splitlines():
                    parts = line.split()
                    if (
                        len(parts) >= 3
                        and parts[0] == serial
                        and parts[1].startswith("tcp:")
                        and parts[2] == target_suffix
                    ):
                        existing_port = parts[1].split(":", 1)[1]
                        if existing_port.isdigit():
                            port_num = int(existing_port)
                            if local_port in (0, port_num):
                                return port_num

            proc = self._run(["-s", serial, "forward", f"tcp:{local_port}", f"tcp:{remote_port}"])
            if proc.returncode != 0:
                return None
            if local_port > 0:
                return local_port
            out_port = proc.stdout.strip()
            return int(out_port) if out_port.isdigit() else None
        except (OSError, subprocess.TimeoutExpired):
            return None

    def launch_on_display(
        self,
        serial: str,
        component_or_package: str,
        display_id: int,
    ) -> tuple[bool, str]:
        """Launch an app/activity onto a specific Android `displayId` via wireless/USB ADB."""
        cleaned = component_or_package.strip()
        if not _SAFE_COMPONENT_RE.match(cleaned):
            raise ValueError(f"无效的应用包名或组件名: {cleaned}")
        if display_id < 0:
            raise ValueError("displayId 不能为负数")

        component = cleaned
        if "/" not in cleaned:
            resolved = self._run_device_shell(
                serial,
                ["cmd", "package", "resolve-activity", "--brief", cleaned],
            )
            lines = [ln.strip() for ln in resolved.splitlines() if ln.strip() and "/" in ln]
            if lines:
                component = lines[-1]

        if "/" in component:
            args = [
                "-s",
                serial,
                "shell",
                "am",
                "start",
                "--display",
                str(display_id),
                "-n",
                component,
            ]
        else:
            args = [
                "-s",
                serial,
                "shell",
                "monkey",
                "-p",
                cleaned,
                "-c",
                "android.intent.category.LAUNCHER",
                "1",
            ]
        proc = self._run(args)
        combined = "\n".join(p.strip() for p in (proc.stdout, proc.stderr) if p and p.strip())
        ok = (
            proc.returncode == 0
            and "error:" not in combined.lower()
            and "exception" not in combined.lower()
        )
        return ok, combined or (
            f"已将 {component} 启动至 displayId={display_id}" if ok else "启动失败"
        )

    @staticmethod
    def parse_foreground_package(dumpsys_output: str) -> str | None:
        """Extract foreground Android package name from `dumpsys window` / `activity` output."""
        match = _FOREGROUND_PKG_RE.search(dumpsys_output)
        return match.group(1) if match else None

    def get_foreground_package(self, serial: str) -> str | None:
        out = self._run_device_shell(serial, ["dumpsys", "window", "windows"])
        pkg = self.parse_foreground_package(out)
        if pkg:
            return pkg
        act_out = self._run_device_shell(serial, ["dumpsys", "activity", "activities"])
        return self.parse_foreground_package(act_out)

    def get_screen_size(self, serial: str) -> tuple[int, int]:
        """Return `(width, height)` for the device, defaulting to `(1080, 2400)` if unknown."""
        size_out = self._run_device_shell(serial, ["wm", "size"])
        match = re.search(r"(\d+)x(\d+)", size_out)
        if match:
            return int(match.group(1)), int(match.group(2))
        return 1080, 2400

    def dump_ui_hierarchy_xml(self, serial: str) -> str | None:
        """Dump UI hierarchy XML via `uiautomator dump` (works even on FLAG_SECURE windows)."""
        remote_tmp = "/data/local/tmp/_xore_ui_dump.xml"
        shell_cmd = (
            f"uiautomator dump {remote_tmp} >/dev/null 2>&1 && "
            f"cat {remote_tmp}; rm -f {remote_tmp}"
        )
        out = self._run_device_shell(serial, [shell_cmd])
        if "<hierarchy" in out:
            return out
        return None

    def capture_wireframe_fallback(
        self,
        serial: str,
    ) -> tuple[bytes | None, list[str]]:
        """Synthesize a 1:1 PNG wireframe + element summary when FLAG_SECURE blocks screencap."""
        xml_text = self.dump_ui_hierarchy_xml(serial)
        if not xml_text:
            return None, []
        width, height = self.get_screen_size(serial)
        from app.devices.ui_wireframe import synthesize_wireframe_from_xml

        return synthesize_wireframe_from_xml(xml_text, width=width, height=height)

    def get_last_wireframe_summary(self, serial: str) -> list[str]:
        """Return UI element summary when the latest capture used FLAG_SECURE fallback."""
        store: dict[str, list[str]] = getattr(self, "_wireframe_summaries", {})
        return store.get(serial, [])

    def _set_wireframe_summary(self, serial: str, lines: list[str]) -> None:
        if not hasattr(self, "_wireframe_summaries"):
            self._wireframe_summaries: dict[str, list[str]] = {}
        self._wireframe_summaries[serial] = lines

    def capture_screenshot_png(
        self,
        serial: str,
        display_id: int | None = None,
    ) -> bytes | None:
        """Capture PNG screenshot bytes with temp-file and FLAG_SECURE wireframe fallbacks."""
        cmd = [self._adb_path, "-s", serial, "exec-out", "screencap"]
        if display_id is not None and display_id > 0:
            cmd.extend(["-d", str(display_id)])
        cmd.append("-p")
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                timeout=self._timeout,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout.startswith(b"\x89PNG"):
                self._set_wireframe_summary(serial, [])
                return proc.stdout
        except (OSError, subprocess.TimeoutExpired):
            pass

        # Fallback 1: stage via /data/local/tmp in case exec-out pipe was interrupted
        remote_png = "/data/local/tmp/_xore_cap.png"
        disp_arg = f"-d {display_id} " if (display_id is not None and display_id > 0) else ""
        stage_cmd = (
            f"screencap {disp_arg}-p {remote_png} 2>/dev/null && "
            f"cat {remote_png}; rm -f {remote_png}"
        )
        try:
            proc2 = subprocess.run(
                [self._adb_path, "-s", serial, "exec-out", "sh", "-c", stage_cmd],
                capture_output=True,
                timeout=self._timeout,
                check=False,
            )
            if proc2.returncode == 0 and proc2.stdout.startswith(b"\x89PNG"):
                self._set_wireframe_summary(serial, [])
                return proc2.stdout
        except (OSError, subprocess.TimeoutExpired):
            pass

        # Fallback 2: FLAG_SECURE window blocks pixel capture -> synthesize 1:1 UI wireframe PNG
        wire_png, summary = self.capture_wireframe_fallback(serial)
        self._set_wireframe_summary(serial, summary if wire_png else [])
        return wire_png

    @staticmethod
    def _input_prefix(serial: str, display_id: int | None = None) -> list[str]:
        prefix = ["-s", serial, "shell", "input"]
        if display_id is not None and display_id > 0:
            prefix.extend(["-d", str(display_id)])
        return prefix

    def tap(self, serial: str, x: int, y: int, display_id: int | None = None) -> bool:
        proc = self._run([*self._input_prefix(serial, display_id), "tap", str(x), str(y)])
        return proc.returncode == 0

    def swipe(
        self,
        serial: str,
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        duration_ms: int = 300,
        display_id: int | None = None,
    ) -> bool:
        proc = self._run(
            [
                *self._input_prefix(serial, display_id),
                "swipe",
                str(x1),
                str(y1),
                str(x2),
                str(y2),
                str(duration_ms),
            ]
        )
        return proc.returncode == 0

    def input_text(self, serial: str, text: str, display_id: int | None = None) -> bool:
        """Input Unicode/Chinese/ASCII text via Mobilerun Portal IME first, fallback to ADB."""
        import base64

        encoded = base64.b64encode(text.encode("utf-8")).decode("ascii")
        portal_ime = "com.mobilerun.portal/.input.MobilerunKeyboardIME"
        # Ensure MobilerunKeyboardIME is enabled & active when typing via Portal
        cur_ime = self._run_device_shell(
            serial, ["settings", "get", "secure", "default_input_method"]
        ).strip()
        if cur_ime != portal_ime:
            self._run_device_shell(serial, ["ime", "enable", portal_ime])
            self._run_device_shell(serial, ["ime", "set", portal_ime])

        portal_cmd = (
            'content insert --uri "content://com.mobilerun.portal/keyboard/input" '
            f'--bind base64_text:s:"{encoded}" --bind clear:b:false'
        )
        proc_portal = self._run(["-s", serial, "shell", portal_cmd])
        if proc_portal.returncode == 0 and "error" not in proc_portal.stderr.lower():
            return True

        # Fallback to native ADB `input text` (ASCII only)
        sanitized = text.replace("\r", "").replace("\n", " ").replace(" ", "%s")
        quoted = "'" + sanitized.replace("'", "'\"'\"'") + "'"
        proc = self._run([*self._input_prefix(serial, display_id), "text", quoted])
        return proc.returncode == 0

    def keyevent(
        self,
        serial: str,
        keycode: str | int,
        display_id: int | None = None,
    ) -> bool:
        proc = self._run([*self._input_prefix(serial, display_id), "keyevent", str(keycode)])
        return proc.returncode == 0

    def is_screen_awake(self, serial: str) -> bool:
        """Return True if the physical display is awake/ON."""
        out = self._run_device_shell(serial, ["dumpsys", "power"])
        if "mWakefulness=Awake" in out or "Display Power: state=ON" in out:
            return True
        return False

    def is_keyguard_showing(self, serial: str) -> bool:
        """Return True if Android/MIUI lockscreen keyguard is currently active."""
        out = self._run_device_shell(serial, ["dumpsys", "window"])
        return "isKeyguardShowing=true" in out or "mDreamingLockscreen=true" in out

    def power_or_wake_unlock(self, serial: str) -> bool:
        """Smart Power button: wake + open password unlock bouncer when off/locked, else sleep."""
        if not self.is_screen_awake(serial) or self.is_keyguard_showing(serial):
            self.keyevent(serial, 224)  # KEYCODE_WAKEUP
            time.sleep(0.35)
            proc = self._run(["-s", serial, "shell", "wm", "dismiss-keyguard"])
            return proc.returncode == 0
        return self.keyevent(serial, 26)  # KEYCODE_POWER
