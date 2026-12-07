"""ADB device discovery and Mobilerun Portal App health checks."""

from __future__ import annotations

import re
import shutil
import subprocess

from app.schemas.device import DeviceInfo, DeviceState, PortalStatus

PORTAL_PACKAGE_CANDIDATES = (
    "com.droidrun.portal",
    "ai.mobilerun.portal",
)


class ADBManager:
    """Thin wrapper around the local `adb` CLI."""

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

            devices.append(
                DeviceInfo(
                    serial=serial,
                    state=state,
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

        android_ver = self._run_device_shell(
            dev.serial, ["getprop", "ro.build.version.release"]
        )
        if android_ver:
            dev.android_version = android_ver

        dev.portal = self.check_portal_status(dev.serial)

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
