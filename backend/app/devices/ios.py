"""Reserved iOS DeviceBridge (WebDriverAgent + pymobiledevice3 probe) for V2 expansion."""

from __future__ import annotations

import base64
import importlib.util
import os
from typing import Any

import httpx

from app.devices.base import DeviceBridge
from app.schemas.device import DeviceInfo, DevicePlatform, DeviceState


class IOSDeviceBridge(DeviceBridge):
    """Lightweight iOS WebDriverAgent bridge & Windows environment readiness probe.

    Does not bundle heavy macOS/driver dependencies; activates only when `XORE_IOS_WDA_URL`
    points to a running WebDriverAgent HTTP server (e.g. forwarded via `pymobiledevice3`).
    """

    platform = DevicePlatform.IOS

    def __init__(self, wda_base_url: str | None = None, timeout: float = 4.0) -> None:
        self._wda_url = (wda_base_url or os.environ.get("XORE_IOS_WDA_URL") or "").rstrip("/")
        self._timeout = timeout

    def check_environment(self) -> dict[str, Any]:
        """Return structured Windows/iOS readiness diagnostics without raising errors."""
        pmd3_installed = importlib.util.find_spec("pymobiledevice3") is not None
        wda_configured = bool(self._wda_url)
        wda_reachable = False
        udid: str | None = None

        if wda_configured:
            try:
                resp = httpx.get(f"{self._wda_url}/status", timeout=self._timeout)
                if resp.status_code == 200:
                    wda_reachable = True
                    value = resp.json().get("value", {})
                    udid = value.get("ios", {}).get("udid") or "ios-wda-device"
            except Exception:
                wda_reachable = False

        return {
            "platform": self.platform.value,
            "pymobiledevice3_installed": pmd3_installed,
            "wda_configured": wda_configured,
            "wda_url": self._wda_url or None,
            "wda_reachable": wda_reachable,
            "detected_udid": udid,
        }

    def is_available(self) -> bool:
        diag = self.check_environment()
        return bool(diag["wda_reachable"])

    def list_devices(self, include_details: bool = False) -> list[DeviceInfo]:
        if not self._wda_url:
            return []
        diag = self.check_environment()
        if not diag["wda_reachable"]:
            return []
        serial = str(diag["detected_udid"] or "ios-wda-default")
        return [
            DeviceInfo(
                serial=serial,
                platform=DevicePlatform.IOS,
                state=DeviceState.ONLINE,
                model="iPhone (WDA)",
            )
        ]

    def get_device(self, serial: str, include_details: bool = True) -> DeviceInfo | None:
        for dev in self.list_devices(include_details=include_details):
            if dev.serial == serial:
                return dev
        return None

    def capture_screenshot_png(self, serial: str) -> bytes | None:
        if not self._wda_url:
            return None
        try:
            resp = httpx.get(f"{self._wda_url}/screenshot", timeout=self._timeout)
            if resp.status_code == 200:
                b64_str = resp.json().get("value")
                if isinstance(b64_str, str) and b64_str:
                    return base64.b64decode(b64_str)
        except Exception:
            return None
        return None

    def tap(self, serial: str, x: int, y: int) -> bool:
        if not self._wda_url:
            return False
        try:
            resp = httpx.post(
                f"{self._wda_url}/wda/tap/0",
                json={"x": x, "y": y},
                timeout=self._timeout,
            )
            return resp.status_code == 200
        except Exception:
            return False

    def swipe(
        self, serial: str, x1: int, y1: int, x2: int, y2: int, duration_ms: int = 300
    ) -> bool:
        if not self._wda_url:
            return False
        try:
            resp = httpx.post(
                f"{self._wda_url}/wda/dragfromtoforduration",
                json={
                    "fromX": x1,
                    "fromY": y1,
                    "toX": x2,
                    "toY": y2,
                    "duration": max(0.1, duration_ms / 1000.0),
                },
                timeout=self._timeout,
            )
            return resp.status_code == 200
        except Exception:
            return False
