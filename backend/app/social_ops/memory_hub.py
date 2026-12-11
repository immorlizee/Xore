"""Unified MemoryHub contract reserved for embedded Mem0 integration in Phase E."""

from __future__ import annotations

import importlib.util
import json
from abc import ABC, abstractmethod
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

_DEFAULT_MEMORY_HUB_FILE = Path(__file__).resolve().parents[2] / "data" / "social_memory_hub.json"


class MemoryHubBase(ABC):
    """Contract for operator draft preferences and buyer/lead interaction history."""

    @abstractmethod
    def add_memory(
        self,
        account_id: str,
        subject_id: str,
        content: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        raise NotImplementedError

    @abstractmethod
    def search_memories(
        self,
        account_id: str,
        query: str,
        limit: int = 5,
    ) -> list[dict[str, Any]]:
        raise NotImplementedError


class LocalEmbeddedMemoryHub(MemoryHubBase):
    """Lightweight JSON-backed implementation used in Phase C before Phase E Mem0 activation."""

    def __init__(self, storage_path: Path | None = None) -> None:
        self._path = storage_path or _DEFAULT_MEMORY_HUB_FILE
        self._path.parent.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def is_mem0_installed() -> bool:
        return importlib.util.find_spec("mem0") is not None

    def _load(self) -> list[dict[str, Any]]:
        if not self._path.is_file():
            return []
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except json.JSONDecodeError:
            return []

    def _save(self, items: list[dict[str, Any]]) -> None:
        self._path.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")

    def add_memory(
        self,
        account_id: str,
        subject_id: str,
        content: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        items = self._load()
        record: dict[str, Any] = {
            "memory_id": f"mem_{uuid4().hex[:12]}",
            "account_id": account_id,
            "subject_id": subject_id,
            "content": content.strip(),
            "metadata": metadata or {},
            "created_at": datetime.now(UTC).isoformat(),
        }
        items.append(record)
        self._save(items)
        return record

    def search_memories(
        self,
        account_id: str,
        query: str,
        limit: int = 5,
    ) -> list[dict[str, Any]]:
        keyword = query.strip().lower()
        matched = [
            item
            for item in reversed(self._load())
            if item.get("account_id") == account_id
            and (not keyword or keyword in str(item.get("content", "")).lower())
        ]
        return matched[: max(1, limit)]
