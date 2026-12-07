"""AI task and real-time action event schemas for Canvas/SVG overlay & UI logs."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field


class ActionType(StrEnum):
    CLICK = "click"
    LONG_PRESS = "long_press"
    SWIPE = "swipe"
    INPUT = "input"
    KEYEVENT = "keyevent"
    WAIT = "wait"
    THINK = "think"
    DONE = "done"
    ERROR = "error"


class Bounds(BaseModel):
    x1: int
    y1: int
    x2: int
    y2: int


class Point(BaseModel):
    x: int
    y: int


class ActionEvent(BaseModel):
    task_id: str
    device_serial: str
    step: int = Field(ge=0)
    action_type: ActionType
    description: str = ""
    point: Point | None = None
    end_point: Point | None = Field(default=None, description="Target point for swipe actions")
    bounds: Bounds | None = Field(default=None, description="UI element bounding box")
    text: str | None = Field(default=None, description="Input text or keycode")
    duration_ms: int | None = None
    timestamp: datetime


class TaskStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    STOPPED = "stopped"


class TaskRequest(BaseModel):
    device_serial: str
    instruction: str = Field(..., min_length=1, description="Natural language task instruction")
    engine: str = Field(default="mobilerun", description="V1 only supports 'mobilerun'")
    max_steps: int = Field(default=30, ge=1, le=200)


class TaskResponse(BaseModel):
    task_id: str
    device_serial: str
    instruction: str
    engine: str
    status: TaskStatus
    created_at: datetime
