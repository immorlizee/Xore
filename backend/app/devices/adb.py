"""ADB device discovery and Mobilerun Portal App health checks."""

from __future__ import annotations

import re
import shutil
import subprocess

from app.devices.base import DeviceBridge
from app.schemas.device import DeviceInfo, DevicePlatform, DeviceState, PortalStatus

PORTAL_PACKAGE_CANDIDATES = (
    "com.mobilerun.portal",
    "com.droidrun.portal",
    "ai.mobilerun.portal",
)

_FOREGROUND_PKG_RE = re.compile(
    r"(?:mCurrentFocus|mFocusedApp|topResumedActivity|mResumedActivity)"
    r"[^\n]*?\s([a-zA-Z0-9_]+(?:\.[a-zA-Z0-9_]+)+)/"
)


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

    def capture_screenshot_png(self, serial: str) -> bytes | None:
        """Capture PNG screenshot bytes directly from `adb exec-out screencap -p`."""
        try:
            proc = subprocess.run(
                [self._adb_path, "-s", serial, "exec-out", "screencap", "-p"],
                capture_output=True,
                timeout=self._timeout,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout.startswith(b"\x89PNG"):
                return proc.stdout
        except OSError:
            return None
        except subprocess.TimeoutExpired:
            return None
        return None

    def tap(self, serial: str, x: int, y: int) -> bool:
        proc = self._run(["-s", serial, "shell", "input", "tap", str(x), str(y)])
        return proc.returncode == 0

    def swipe(
        self, serial: str, x1: int, y1: int, x2: int, y2: int, duration_ms: int = 300
    ) -> bool:
        proc = self._run(
            [
                "-s",
                serial,
                "shell",
                "input",
                "swipe",
                str(x1),
                str(y1),
                str(x2),
                str(y2),
                str(duration_ms),
            ]
        )
        return proc.returncode == 0

    def input_text(self, serial: str, text: str) -> bool:
        sanitized = text.replace("\r", "").replace("\n", " ").replace(" ", "%s")
        quoted = "'" + sanitized.replace("'", "'\"'\"'") + "'"
        proc = self._run(["-s", serial, "shell", "input", "text", quoted])
        return proc.returncode == 0

    def keyevent(self, serial: str, keycode: str | int) -> bool:
        proc = self._run(["-s", serial, "shell", "input", "keyevent", str(keycode)])
        return proc.returncode == 0
