"""External LLM Wiki bridge client for nashsu/llm_wiki (http://127.0.0.1:19828).

Supports:
- Health & project discovery (`GET /api/v1/health`, `GET /api/v1/projects`)
- Project file tree listing (`GET /api/v1/projects/{id}/files`)
- Hybrid search (keyword + LanceDB vector + 1-hop knowledge graph) (`POST /api/v1/projects/{id}/search`)
- Read-only local markdown reading strictly bounded to the selected project root
- Automatic soft-degradation when the external service is offline or disabled
"""

from __future__ import annotations

import hashlib
import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.schemas.social_ops import (
    WikiDocDetail,
    WikiDocSummary,
    WikiDocumentType,
    WikiSearchHit,
)

EXTERNAL_PATH_PREFIX = "external:"


@dataclass
class ExternalWikiConfig:
    enabled: bool = False
    base_url: str = "http://127.0.0.1:19828"
    api_token: str = ""
    project_id: str = ""
    timeout_sec: float = 4.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "base_url": self.base_url,
            "api_token": self.api_token,
            "project_id": self.project_id,
            "timeout_sec": self.timeout_sec,
        }

    def to_public_dict(self) -> dict[str, Any]:
        masked = ""
        if self.api_token:
            if len(self.api_token) <= 8:
                masked = "****"
            else:
                masked = f"{self.api_token[:4]}...{self.api_token[-4:]}"
        return {
            "enabled": self.enabled,
            "base_url": self.base_url,
            "has_token": bool(self.api_token),
            "token_masked": masked,
            "project_id": self.project_id,
            "timeout_sec": self.timeout_sec,
        }


@dataclass
class ExternalWikiHealth:
    reachable: bool = False
    version: str = ""
    status: str = "disconnected"
    mcp_enabled: bool = False
    current_project_id: str = ""
    current_project_name: str = ""
    current_project_path: str = ""
    projects: list[dict[str, Any]] = field(default_factory=list)
    error: str | None = None


def _strip_win_verbatim_prefix(raw_path: str) -> str:
    """Normalize Windows verbatim prefixes like `//?/D:/...` or `\\\\?\\D:\\...`."""
    cleaned = raw_path.strip()
    for prefix in ("//?/", "\\\\?\\", "//./", "\\\\.\\"):
        if cleaned.startswith(prefix):
            cleaned = cleaned[len(prefix) :]
            break
    return cleaned


class ExternalLLMWikiClient:
    """HTTP client bridging Xore's LLMWikiEngine to a local `nashsu/llm_wiki` instance."""

    def __init__(self, storage_path: Path | None = None) -> None:
        default_dir = Path(__file__).resolve().parents[2] / "data" / "social_ops"
        self._storage_path = storage_path or (default_dir / "external_wiki_config.json")
        self._config = self._load_config()
        self._cached_project_root: Path | None = None

    def _load_config(self) -> ExternalWikiConfig:
        cfg = ExternalWikiConfig(
            enabled=os.getenv("XORE_EXTERNAL_WIKI_ENABLED", "").lower() in ("1", "true", "yes"),
            base_url=os.getenv("XORE_EXTERNAL_WIKI_URL", "http://127.0.0.1:19828").rstrip("/"),
            api_token=os.getenv("XORE_EXTERNAL_WIKI_TOKEN", ""),
            project_id=os.getenv("XORE_EXTERNAL_WIKI_PROJECT_ID", ""),
        )
        if self._storage_path.is_file():
            try:
                raw = json.loads(self._storage_path.read_text(encoding="utf-8"))
                cfg.enabled = bool(raw.get("enabled", cfg.enabled))
                cfg.base_url = str(raw.get("base_url") or cfg.base_url).rstrip("/")
                cfg.api_token = str(raw.get("api_token") or cfg.api_token)
                cfg.project_id = str(raw.get("project_id") or cfg.project_id)
                cfg.timeout_sec = float(raw.get("timeout_sec") or cfg.timeout_sec)
            except Exception:
                pass
        return cfg

    def _save_config(self) -> None:
        self._storage_path.parent.mkdir(parents=True, exist_ok=True)
        self._storage_path.write_text(
            json.dumps(self._config.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    @property
    def config(self) -> ExternalWikiConfig:
        return self._config

    @property
    def is_enabled(self) -> bool:
        return bool(self._config.enabled and self._config.base_url)

    def update_config(
        self,
        *,
        enabled: bool | None = None,
        base_url: str | None = None,
        api_token: str | None = None,
        project_id: str | None = None,
        timeout_sec: float | None = None,
    ) -> ExternalWikiConfig:
        if enabled is not None:
            self._config.enabled = enabled
        if base_url is not None:
            self._config.base_url = base_url.strip().rstrip("/")
        if api_token is not None and api_token.strip():
            self._config.api_token = api_token.strip()
        if project_id is not None:
            self._config.project_id = project_id.strip()
        if timeout_sec is not None:
            self._config.timeout_sec = max(1.0, min(30.0, float(timeout_sec)))
        self._cached_project_root = None
        self._save_config()
        return self._config

    def _request_json(
        self,
        method: str,
        path: str,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        url = f"{self._config.base_url}{path}"
        headers: dict[str, str] = {"Accept": "application/json"}
        if self._config.api_token:
            headers["Authorization"] = f"Bearer {self._config.api_token}"
        data: bytes | None = None
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"

        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        with urllib.request.urlopen(req, timeout=self._config.timeout_sec) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            parsed = json.loads(raw) if raw else {}
            return parsed if isinstance(parsed, dict) else {"data": parsed}

    def check_health(self) -> ExternalWikiHealth:
        if not self._config.base_url:
            return ExternalWikiHealth(reachable=False, error="未配置外部 LLM Wiki 地址")
        try:
            health = self._request_json("GET", "/api/v1/health")
            projects_resp = self._request_json("GET", "/api/v1/projects")
            projects = projects_resp.get("projects") or []
            current = projects_resp.get("currentProject") or {}

            # Auto-select current project if project_id not explicitly set
            active_pid = self._config.project_id or str(current.get("id") or "")
            active_proj = next(
                (p for p in projects if str(p.get("id")) == active_pid),
                current if isinstance(current, dict) else {},
            )
            proj_path = _strip_win_verbatim_prefix(str(active_proj.get("path") or ""))
            if proj_path:
                self._cached_project_root = Path(proj_path).resolve()

            return ExternalWikiHealth(
                reachable=bool(health.get("ok", True)),
                version=str(health.get("version") or ""),
                status=str(health.get("status") or "running"),
                mcp_enabled=bool(health.get("mcpEnabled", False)),
                current_project_id=active_pid,
                current_project_name=str(active_proj.get("name") or ""),
                current_project_path=proj_path,
                projects=projects if isinstance(projects, list) else [],
                error=None,
            )
        except urllib.error.HTTPError as exc:
            return ExternalWikiHealth(
                reachable=False,
                status="auth_error" if exc.code in (401, 403) else "http_error",
                error=f"HTTP {exc.code}: {exc.reason}",
            )
        except Exception as exc:
            return ExternalWikiHealth(
                reachable=False,
                status="offline",
                error=str(exc),
            )

    def _resolve_project_id(self) -> str:
        if self._config.project_id:
            return self._config.project_id
        health = self.check_health()
        return health.current_project_id

    def _ensure_project_root(self) -> Path | None:
        if self._cached_project_root is not None:
            return self._cached_project_root
        health = self.check_health()
        if health.current_project_path:
            self._cached_project_root = Path(health.current_project_path).resolve()
        return self._cached_project_root

    def list_documents(self, limit: int = 80) -> list[WikiDocSummary]:
        """List markdown files from `nashsu/llm_wiki` project as read-only summaries."""
        if not self.is_enabled:
            return []
        try:
            pid = self._resolve_project_id()
            if not pid:
                return []
            resp = self._request_json("GET", f"/api/v1/projects/{pid}/files")
            tree = resp.get("files") or []
            root = self._ensure_project_root()

            docs: list[WikiDocSummary] = []

            def _walk(nodes: list[dict[str, Any]]) -> None:
                for node in nodes:
                    if len(docs) >= limit:
                        return
                    if node.get("isDir"):
                        children = node.get("children") or []
                        if isinstance(children, list):
                            _walk(children)
                        continue
                    name = str(node.get("name") or "")
                    if not name.lower().endswith(".md"):
                        continue
                    raw_path = _strip_win_verbatim_prefix(str(node.get("path") or ""))
                    rel_display = name
                    if root is not None and raw_path:
                        try:
                            rel_display = Path(raw_path).resolve().relative_to(root).as_posix()
                        except Exception:
                            rel_display = raw_path
                    doc_id = "ext_" + hashlib.sha1(rel_display.encode("utf-8")).hexdigest()[:10]
                    docs.append(
                        WikiDocSummary(
                            doc_id=doc_id,
                            doc_type=WikiDocumentType.FACT,
                            relative_path=f"{EXTERNAL_PATH_PREFIX}{rel_display}",
                            title=Path(name).stem,
                            tags=["external-llm-wiki"],
                            linked_docs=[],
                            updated_at=datetime.now(UTC),
                            byte_size=int(node.get("size") or 0),
                            read_only=True,
                        )
                    )

            if isinstance(tree, list):
                _walk(tree)
            return docs
        except Exception:
            return []

    def get_document(self, relative_path: str) -> WikiDocDetail:
        """Read a markdown file from the external `nashsu/llm_wiki` project (strictly read-only)."""
        if not relative_path.startswith(EXTERNAL_PATH_PREFIX):
            raise FileNotFoundError(f"Not an external wiki path: {relative_path}")
        inner_rel = relative_path[len(EXTERNAL_PATH_PREFIX) :].lstrip("/")
        root = self._ensure_project_root()
        if root is None:
            raise FileNotFoundError("外部 LLM Wiki 项目根目录不可用")

        target = (root / inner_rel).resolve()
        # Path traversal guard: must remain strictly inside the project root
        try:
            target.relative_to(root)
        except ValueError as exc:
            raise PermissionError("禁止越界访问外部 LLM Wiki 项目目录之外的文件") from exc

        if not target.is_file():
            raise FileNotFoundError(f"外部 LLM Wiki 文档不存在: {inner_rel}")

        text = target.read_text(encoding="utf-8", errors="replace")
        doc_id = "ext_" + hashlib.sha1(inner_rel.encode("utf-8")).hexdigest()[:10]
        return WikiDocDetail(
            doc_id=doc_id,
            doc_type=WikiDocumentType.FACT,
            relative_path=relative_path,
            title=target.stem,
            tags=["external-llm-wiki"],
            linked_docs=[],
            updated_at=datetime.fromtimestamp(target.stat().st_mtime, tz=UTC),
            byte_size=target.stat().st_size,
            read_only=True,
            content=text,
            metadata={"source": "nashsu/llm_wiki", "project_id": self._config.project_id},
        )

    def search(self, query: str, limit: int = 5) -> list[WikiSearchHit]:
        """Run hybrid search (keyword + LanceDB vector + 1-hop graph) via `nashsu/llm_wiki`."""
        if not self.is_enabled or not query.strip():
            return []
        try:
            pid = self._resolve_project_id()
            if not pid:
                return []
            resp = self._request_json(
                "POST",
                f"/api/v1/projects/{pid}/search",
                payload={"query": query.strip(), "topK": limit, "includeContent": True},
            )
            raw_results = resp.get("results") or []
            root = self._ensure_project_root()
            hits: list[WikiSearchHit] = []
            for idx, item in enumerate(raw_results[:limit]):
                if not isinstance(item, dict):
                    continue
                raw_path = _strip_win_verbatim_prefix(
                    str(item.get("path") or item.get("filePath") or item.get("file") or "")
                )
                rel_display = raw_path or str(item.get("title") or f"doc_{idx}")
                if root is not None and raw_path:
                    try:
                        rel_display = Path(raw_path).resolve().relative_to(root).as_posix()
                    except Exception:
                        pass
                content = str(item.get("content") or item.get("snippet") or "")
                snippet = content.replace("\n", " ").strip()[:180]
                title = str(item.get("title") or Path(rel_display).stem)
                score = float(item.get("score") or (1.0 / (idx + 1)))
                doc_id = "ext_" + hashlib.sha1(rel_display.encode("utf-8")).hexdigest()[:10]
                hits.append(
                    WikiSearchHit(
                        doc_id=doc_id,
                        doc_type=WikiDocumentType.FACT,
                        title=f"[外部Wiki] {title}",
                        relative_path=f"{EXTERNAL_PATH_PREFIX}{rel_display}",
                        snippet=snippet,
                        rank=-score * 100.0,
                    )
                )
            return hits
        except Exception:
            return []
