"""Schemas for persistent Action Memory entries and management responses."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class ActionMemoryEntry(BaseModel):
    memory_id: str
    app_package: str = Field(default="global", description="Foreground Android package or 'global'")
    instruction: str
    steps_summary: list[str] = Field(default_factory=list)
    human_hints: list[str] = Field(default_factory=list)
    engine_used: str = "mobilerun"
    hit_count: int = Field(default=0, ge=0)
    success_count: int = Field(default=1, ge=1)
    created_at: datetime
    updated_at: datetime


class MemoryDeleteResponse(BaseModel):
    deleted: bool
    memory_id: str


class MemoryClearResponse(BaseModel):
    deleted_count: int
