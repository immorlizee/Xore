"""Abstract ControlEngine interface.

V1 implements MobilerunEngine (accessibility-tree-first + vision supplement).
V2 reserves UI-TARS as a serial fallback behind this same interface.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator

from app.schemas.action import ActionEvent, TaskRequest


class ControlEngine(ABC):
    """Base contract for AI device control engines."""

    name: str = "base"

    @abstractmethod
    async def check_ready(self, device_serial: str) -> tuple[bool, str]:
        """Verify engine prerequisites on the target device (e.g. Portal App)."""

    @abstractmethod
    async def run_task(self, task_id: str, request: TaskRequest) -> AsyncIterator[ActionEvent]:
        """Execute a natural-language task and yield real-time ActionEvent items."""
        if False:  # pragma: no cover
            yield

    @abstractmethod
    async def stop_task(self, task_id: str) -> bool:
        """Request graceful termination of a running task."""

    async def send_hint(self, task_id: str, hint: str) -> bool:
        """Inject a live human hint into a currently running task (optional override)."""
        return False
