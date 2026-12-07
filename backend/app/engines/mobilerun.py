"""V1 MobilerunEngine implementation skeleton."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime

from app.devices.adb import ADBManager
from app.engines.base import ControlEngine
from app.schemas.action import ActionEvent, ActionType, TaskRequest


class MobilerunEngine(ControlEngine):
    """Mobilerun (DroidRun / Portal) control engine adapter for V1."""

    name = "mobilerun"

    def __init__(self, adb: ADBManager | None = None) -> None:
        self._adb = adb or ADBManager()
        self._stopped_tasks: set[str] = set()

    async def check_ready(self, device_serial: str) -> tuple[bool, str]:
        portal = self._adb.check_portal_status(device_serial)
        if not portal.installed:
            return False, "Mobilerun Portal App is not installed on target device."
        if not portal.accessibility_enabled:
            return False, "Mobilerun Portal accessibility service is not enabled."
        return True, "Mobilerun Portal is installed and accessibility service is enabled."

    async def run_task(self, task_id: str, request: TaskRequest) -> AsyncIterator[ActionEvent]:
        yield ActionEvent(
            task_id=task_id,
            device_serial=request.device_serial,
            step=0,
            action_type=ActionType.THINK,
            description=f"[Phase 1 Stub] Queued Mobilerun task: {request.instruction}",
            timestamp=datetime.now(UTC),
        )

    async def stop_task(self, task_id: str) -> bool:
        self._stopped_tasks.add(task_id)
        return True
