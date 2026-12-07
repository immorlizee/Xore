"""Platform-agnostic DeviceBridge contract shared by Android ADB and reserved iOS WDA bridges."""

from __future__ import annotations

from abc import ABC, abstractmethod

from app.schemas.device import DeviceInfo, DevicePlatform


class DeviceBridge(ABC):
    """Common device discovery, screenshot, and input contract across mobile platforms."""

    platform: DevicePlatform = DevicePlatform.ANDROID

    @abstractmethod
    def is_available(self) -> bool:
        """Return whether the underlying host bridge tool/service is reachable."""

    @abstractmethod
    def list_devices(self, include_details: bool = False) -> list[DeviceInfo]:
        """List connected physical or virtual devices for this platform."""

    @abstractmethod
    def get_device(self, serial: str, include_details: bool = True) -> DeviceInfo | None:
        """Inspect a single device by serial / UDID."""

    @abstractmethod
    def capture_screenshot_png(self, serial: str) -> bytes | None:
        """Capture a PNG frame in memory without shell redirection."""

    @abstractmethod
    def tap(self, serial: str, x: int, y: int) -> bool:
        """Send a single tap gesture in screen pixel coordinates."""

    @abstractmethod
    def swipe(
        self, serial: str, x1: int, y1: int, x2: int, y2: int, duration_ms: int = 300
    ) -> bool:
        """Send a swipe/drag gesture in screen pixel coordinates."""
