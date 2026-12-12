"""LLM Wiki Markdown Knowledge Base with SQLite FTS5 index (Phase E).

Design invariants:
1. Two-tier isolation:
   - wiki/facts/: Human-maintained single source of truth (products, prices, specs), strictly read-only for agents.
   - wiki/insights/: Agent-synthesized evolving topics (viral hooks, FAQ, pain-point digests).
2. SQLite FTS5 full-text indexing + bi-directional [[WikiLink]] extraction.
3. Path traversal protection via AccountWorkspaceSandbox.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import yaml

from app.schemas.social_ops import (
    WikiDocDetail,
    WikiDocSaveRequest,
    WikiDocSummary,
    WikiDocumentType,
    WikiSearchHit,
)
from app.social_ops.external_wiki_client import (
    EXTERNAL_PATH_PREFIX,
    ExternalLLMWikiClient,
)
from app.social_ops.workspace_sandbox import AccountWorkspaceSandbox

_WIKILINK_PATTERN = re.compile(r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]")
_FRONTMATTER_PATTERN = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.DOTALL)


class LLMWikiEngine:
    """Manages markdown wiki docs and SQLite FTS5 fulltext search per workspace."""

    def __init__(
        self,
        sandbox: AccountWorkspaceSandbox,
        external_client: ExternalLLMWikiClient | None = None,
    ) -> None:
        self._sandbox = sandbox
        self._external_client = external_client
        self._db_file = self._sandbox.base_dir.parent / "wiki_fts5.sqlite3"
        self._init_fts5()

    def _get_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_file)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_fts5(self) -> None:
        self._db_file.parent.mkdir(parents=True, exist_ok=True)
        with self._get_connection() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS wiki_docs_meta (
                    doc_id TEXT PRIMARY KEY,
                    account_id TEXT NOT NULL,
                    doc_type TEXT NOT NULL,
                    relative_path TEXT NOT NULL,
                    title TEXT NOT NULL,
                    tags TEXT NOT NULL,
                    linked_docs TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    byte_size INTEGER NOT NULL,
                    UNIQUE(account_id, relative_path)
                );
                """
            )
            # Create FTS5 virtual table for content search
            conn.execute(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS wiki_docs_fts USING fts5(
                    doc_id UNINDEXED,
                    account_id UNINDEXED,
                    doc_type UNINDEXED,
                    title,
                    content,
                    tags,
                    tokenize = 'unicode61'
                );
                """
            )
            conn.commit()

    def _parse_frontmatter(self, text: str) -> tuple[dict[str, Any], str]:
        match = _FRONTMATTER_PATTERN.match(text)
        if not match:
            return {}, text
        fm_text = match.group(1)
        body = text[match.end() :]
        try:
            parsed = yaml.safe_load(fm_text)
            return (parsed if isinstance(parsed, dict) else {}), body
        except Exception:
            return {}, body

    def _extract_wikilinks(self, content: str) -> list[str]:
        links: list[str] = []
        for m in _WIKILINK_PATTERN.finditer(content):
            target = m.group(1).strip()
            if target and target not in links:
                links.append(target)
        return links

    def _get_doc_dir(self, account_id: str, doc_type: WikiDocumentType) -> Path:
        base = self._sandbox.get_dir(account_id, "wiki")
        subdir = "facts" if doc_type == WikiDocumentType.FACT else "insights"
        p = base / subdir
        p.mkdir(parents=True, exist_ok=True)
        return p

    def index_workspace_docs(self, account_id: str) -> int:
        """Scan and re-index all markdown documents in account's wiki dir."""
        wiki_root = self._sandbox.get_dir(account_id, "wiki")
        indexed_count = 0

        for doc_type in (WikiDocumentType.FACT, WikiDocumentType.INSIGHT):
            subdir = self._get_doc_dir(account_id, doc_type)
            for file_path in subdir.glob("*.md"):
                try:
                    text = file_path.read_text(encoding="utf-8")
                    rel_path = file_path.relative_to(wiki_root).as_posix()
                    metadata, body = self._parse_frontmatter(text)
                    title = metadata.get("title") or file_path.stem
                    raw_tags = metadata.get("tags") or []
                    tags = [str(t) for t in raw_tags] if isinstance(raw_tags, list) else []
                    links = self._extract_wikilinks(body)
                    doc_id = metadata.get("doc_id") or str(uuid4())[:12]

                    self._upsert_index(
                        doc_id=doc_id,
                        account_id=account_id,
                        doc_type=doc_type,
                        relative_path=rel_path,
                        title=title,
                        tags=tags,
                        linked_docs=links,
                        updated_at=datetime.now(UTC).isoformat(),
                        byte_size=len(text.encode("utf-8")),
                        content=body,
                    )
                    indexed_count += 1
                except Exception:
                    continue

        return indexed_count

    def _upsert_index(
        self,
        doc_id: str,
        account_id: str,
        doc_type: WikiDocumentType,
        relative_path: str,
        title: str,
        tags: list[str],
        linked_docs: list[str],
        updated_at: str,
        byte_size: int,
        content: str,
    ) -> None:
        import json

        with self._get_connection() as conn:
            conn.execute(
                """
                INSERT INTO wiki_docs_meta (
                    doc_id, account_id, doc_type, relative_path, title, tags, linked_docs, updated_at, byte_size
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(account_id, relative_path) DO UPDATE SET
                    doc_id=excluded.doc_id,
                    doc_type=excluded.doc_type,
                    title=excluded.title,
                    tags=excluded.tags,
                    linked_docs=excluded.linked_docs,
                    updated_at=excluded.updated_at,
                    byte_size=excluded.byte_size
                ;
                """,
                (
                    doc_id,
                    account_id,
                    doc_type.value,
                    relative_path,
                    title,
                    json.dumps(tags, ensure_ascii=False),
                    json.dumps(linked_docs, ensure_ascii=False),
                    updated_at,
                    byte_size,
                ),
            )
            # Remove old FTS entry if exists
            conn.execute("DELETE FROM wiki_docs_fts WHERE doc_id = ?", (doc_id,))
            conn.execute(
                """
                INSERT INTO wiki_docs_fts (doc_id, account_id, doc_type, title, content, tags)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    doc_id,
                    account_id,
                    doc_type.value,
                    title,
                    content,
                    " ".join(tags),
                ),
            )
            conn.commit()

    def list_documents(
        self, account_id: str, doc_type: WikiDocumentType | None = None
    ) -> list[WikiDocSummary]:
        import json

        self.index_workspace_docs(account_id)
        query = "SELECT * FROM wiki_docs_meta WHERE account_id = ?"
        params: list[Any] = [account_id]
        if doc_type:
            query += " AND doc_type = ?"
            params.append(doc_type.value)
        query += " ORDER BY updated_at DESC"

        with self._get_connection() as conn:
            rows = conn.execute(query, params).fetchall()

        results: list[WikiDocSummary] = []
        for r in rows:
            results.append(
                WikiDocSummary(
                    doc_id=r["doc_id"],
                    doc_type=WikiDocumentType(r["doc_type"]),
                    relative_path=r["relative_path"],
                    title=r["title"],
                    tags=json.loads(r["tags"]),
                    linked_docs=json.loads(r["linked_docs"]),
                    updated_at=datetime.fromisoformat(r["updated_at"]),
                    byte_size=r["byte_size"],
                    read_only=r["doc_type"] == WikiDocumentType.FACT.value,
                )
            )
        if self._external_client is not None and self._external_client.is_enabled:
            if doc_type in (None, WikiDocumentType.FACT):
                results.extend(self._external_client.list_documents())

        return results

    def get_document(self, account_id: str, relative_path: str) -> WikiDocDetail:
        if relative_path.startswith(EXTERNAL_PATH_PREFIX) and self._external_client is not None:
            return self._external_client.get_document(relative_path)

        wiki_root = self._sandbox.get_dir(account_id, "wiki")
        full_path = (wiki_root / relative_path).resolve()
        self._sandbox.ensure_safe_path(full_path)

        if not full_path.is_file():
            raise FileNotFoundError(f"Wiki document {relative_path} not found")

        text = full_path.read_text(encoding="utf-8")
        metadata, body = self._parse_frontmatter(text)
        links = self._extract_wikilinks(body)
        raw_tags = metadata.get("tags") or []
        tags = [str(t) for t in raw_tags] if isinstance(raw_tags, list) else []

        doc_type = (
            WikiDocumentType.FACT
            if relative_path.startswith("facts/")
            else WikiDocumentType.INSIGHT
        )

        return WikiDocDetail(
            doc_id=str(metadata.get("doc_id") or full_path.stem),
            doc_type=doc_type,
            relative_path=relative_path,
            title=str(metadata.get("title") or full_path.stem),
            tags=tags,
            linked_docs=links,
            updated_at=datetime.fromtimestamp(full_path.stat().st_mtime, tz=UTC),
            byte_size=full_path.stat().st_size,
            read_only=doc_type == WikiDocumentType.FACT,
            content=body,
            metadata=metadata,
        )

    def save_document(
        self,
        account_id: str,
        req: WikiDocSaveRequest,
        is_operator_human: bool = False,
    ) -> WikiDocDetail:
        """Saves or updates a markdown wiki document.

        Invariants:
        - facts/ is strictly human-managed; if is_operator_human is False, editing facts is blocked.
        """
        if req.doc_type == WikiDocumentType.FACT and not is_operator_human:
            raise PermissionError(
                "Agents are strictly prohibited from mutating wiki/facts/ documents."
            )

        subdir = self._get_doc_dir(account_id, req.doc_type)
        fname = req.filename if req.filename.endswith(".md") else f"{req.filename}.md"
        full_path = (subdir / fname).resolve()
        self._sandbox.ensure_safe_path(full_path)

        fm_dict = {
            "title": req.title,
            "tags": req.tags,
            "doc_id": req.metadata.get("doc_id") or str(uuid4())[:12],
            "doc_type": req.doc_type.value,
            **req.metadata,
        }
        fm_str = yaml.safe_dump(fm_dict, allow_unicode=True, sort_keys=False)
        full_content = f"---\n{fm_str}---\n\n{req.content}\n"

        full_path.write_text(full_content, encoding="utf-8")

        wiki_root = self._sandbox.get_dir(account_id, "wiki")
        rel_path = full_path.relative_to(wiki_root).as_posix()
        links = self._extract_wikilinks(req.content)

        self._upsert_index(
            doc_id=str(fm_dict["doc_id"]),
            account_id=account_id,
            doc_type=req.doc_type,
            relative_path=rel_path,
            title=req.title,
            tags=req.tags,
            linked_docs=links,
            updated_at=datetime.now(UTC).isoformat(),
            byte_size=len(full_content.encode("utf-8")),
            content=req.content,
        )

        return self.get_document(account_id, rel_path)

    def search(self, account_id: str, query: str, limit: int = 5) -> list[WikiSearchHit]:
        """Hybrid search across title, content, tags (FTS5 + sub-string fallback for CJK)."""
        sanitized = re.sub(r"[^\w\u4e00-\u9fa5]+", " ", query).strip()
        if not sanitized:
            return []

        tokens = [t for t in sanitized.split() if t]
        fts_query = " OR ".join([f'"{token}"*' for token in tokens])

        hits: dict[str, WikiSearchHit] = {}

        # 1. Try SQLite FTS5 query
        if fts_query:
            with self._get_connection() as conn:
                try:
                    rows = conn.execute(
                        """
                        SELECT m.doc_id, m.doc_type, m.title, m.relative_path,
                               snippet(wiki_docs_fts, 4, '<b>', '</b>', '...', 24) AS snippet,
                               rank
                        FROM wiki_docs_fts f
                        JOIN wiki_docs_meta m ON f.doc_id = m.doc_id
                        WHERE f.account_id = ? AND wiki_docs_fts MATCH ?
                        ORDER BY rank
                        LIMIT ?
                        """,
                        (account_id, fts_query, limit),
                    ).fetchall()
                    for r in rows:
                        hits[r["doc_id"]] = WikiSearchHit(
                            doc_id=r["doc_id"],
                            doc_type=WikiDocumentType(r["doc_type"]),
                            title=r["title"],
                            relative_path=r["relative_path"],
                            snippet=r["snippet"] or "",
                            rank=float(r["rank"]),
                        )
                except sqlite3.OperationalError:
                    pass

        # 2. CJK substring fallback scan if FTS5 yielded fewer than limit
        if len(hits) < limit:
            docs = self.list_documents(account_id)
            for d in docs:
                if d.doc_id in hits:
                    continue
                try:
                    detail = self.get_document(account_id, d.relative_path)
                    haystack = f"{detail.title} {detail.content} {' '.join(detail.tags)}".lower()
                    matched_tokens = sum(1 for t in tokens if t.lower() in haystack)
                    if matched_tokens > 0:
                        # Extract quick snippet
                        pos = -1
                        for t in tokens:
                            pos = haystack.find(t.lower())
                            if pos != -1:
                                break
                        start = max(0, pos - 15)
                        snip = detail.content[start : start + 60].replace("\n", " ")
                        hits[d.doc_id] = WikiSearchHit(
                            doc_id=d.doc_id,
                            doc_type=d.doc_type,
                            title=d.title,
                            relative_path=d.relative_path,
                            snippet=f"...{snip}...",
                            rank=float(-matched_tokens * 10),
                        )
                except Exception:
                    continue

        # 3. Fuse external nashsu/llm_wiki hybrid search (keyword + vector + graph) when enabled
        if self._external_client is not None and self._external_client.is_enabled:
            for ext_hit in self._external_client.search(query, limit=limit):
                if ext_hit.doc_id not in hits:
                    hits[ext_hit.doc_id] = ext_hit

        sorted_hits = sorted(hits.values(), key=lambda h: h.rank)
        return sorted_hits[:limit]

    def get_all_facts_context(self, account_id: str) -> str:
        """Retrieves and concatenates all wiki/facts documents to prevent hallucination."""
        facts_docs = self.list_documents(account_id, WikiDocumentType.FACT)
        if not facts_docs:
            return ""

        chunks: list[str] = []
        for doc in facts_docs:
            try:
                detail = self.get_document(account_id, doc.relative_path)
                chunks.append(f"### [事实清单: {detail.title}]\n{detail.content.strip()}\n")
            except Exception:
                continue
        return "\n".join(chunks)
