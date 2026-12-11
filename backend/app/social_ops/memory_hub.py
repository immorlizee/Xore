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
    """Lightweight SQLite + JSON backed implementation with seamless Mem0 fallback."""

    def __init__(self, storage_path: Path | None = None) -> None:
        self._path = storage_path or _DEFAULT_MEMORY_HUB_FILE
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._mem0_instance: Any = None
        self._init_mem0_if_available()

    @staticmethod
    def is_mem0_installed() -> bool:
        return importlib.util.find_spec("mem0") is not None

    def _init_mem0_if_available(self) -> None:
        if self.is_mem0_installed():
            try:
                from mem0 import Memory  # type: ignore

                # Use local embedded SQLite vector/store if configured
                self._mem0_instance = Memory()
            except Exception:
                self._mem0_instance = None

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
        meta = metadata or {}
        now_str = datetime.now(UTC).isoformat()
        memory_id = str(uuid4())[:12]

        item = {
            "memory_id": memory_id,
            "account_id": account_id,
            "subject_id": subject_id,
            "category": meta.get("category", "preference"),
            "content": content,
            "metadata": meta,
            "created_at": now_str,
        }

        # If mem0 instance is initialized, sync to mem0
        if self._mem0_instance is not None:
            try:
                self._mem0_instance.add(
                    content,
                    user_id=f"{account_id}:{subject_id}",
                    metadata=meta,
                )
            except Exception:
                pass

        items = self._load()
        items.insert(0, item)
        self._save(items)
        return item

    def search_memories(
        self,
        account_id: str,
        query: str,
        limit: int = 5,
    ) -> list[dict[str, Any]]:
        # If mem0 instance is initialized, try searching via mem0 first
        if self._mem0_instance is not None:
            try:
                m_results = self._mem0_instance.search(query, limit=limit)
                if m_results and isinstance(m_results, list):
                    mapped: list[dict[str, Any]] = []
                    for mr in m_results:
                        mapped.append(
                            {
                                "memory_id": str(mr.get("id", uuid4())),
                                "account_id": account_id,
                                "subject_id": str(mr.get("user_id", "")).split(":")[-1],
                                "category": "mem0_hybrid",
                                "content": mr.get("memory", mr.get("text", "")),
                                "metadata": mr.get("metadata", {}),
                                "created_at": datetime.now(UTC).isoformat(),
                            }
                        )
                    return mapped
            except Exception:
                pass

        # Native lightweight token-matching fallback
        items = self._load()
        matched: list[dict[str, Any]] = []
        tokens = [t.lower() for t in query.split() if t]

        for item in items:
            if item.get("account_id") != account_id:
                continue
            content = str(item.get("content", "")).lower()
            subject = str(item.get("subject_id", "")).lower()
            score = 0
            for t in tokens:
                if t in content:
                    score += 2
                if t in subject:
                    score += 1
            if not tokens or score > 0:
                matched.append((score, item))

        matched.sort(key=lambda x: x[0], reverse=True)
        return [m[1] for m in matched[:limit]]

    def list_account_memories(
        self, account_id: str, limit: int = 50
    ) -> list[dict[str, Any]]:
        items = self._load()
        return [i for i in items if i.get("account_id") == account_id][:limit]

    def delete_memory(self, memory_id: str) -> bool:
        items = self._load()
        remaining = [i for i in items if i.get("memory_id") != memory_id]
        if len(remaining) < len(items):
            self._save(remaining)
            return True
        return False
