"""SQLite-backed ActionMemoryStore for archiving and retrieving successful AI trajectories."""

from __future__ import annotations

import contextlib
import json
import os
import re
import sqlite3
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

from app.schemas.action import ActionEvent, ActionType
from app.schemas.memory import ActionMemoryEntry

_DEFAULT_DB_PATH = Path(__file__).resolve().parents[2] / "data" / "action_memory.db"
_NON_WORD_RE = re.compile(r"[^\w\u4e00-\u9fff]+", re.UNICODE)

_ACTIONABLE_TYPES = {
    ActionType.CLICK,
    ActionType.LONG_PRESS,
    ActionType.SWIPE,
    ActionType.INPUT,
    ActionType.KEYEVENT,
}


def normalize_instruction(text: str) -> str:
    """Strip punctuation and whitespace for canonical matching and n-gram extraction."""
    return _NON_WORD_RE.sub("", text.strip().lower())


def _char_ngrams(norm_text: str, n: int = 2) -> set[str]:
    if not norm_text:
        return set()
    if len(norm_text) < n:
        return {norm_text}
    return {norm_text[i : i + n] for i in range(len(norm_text) - n + 1)}


def compute_similarity(
    query_norm: str,
    candidate_norm: str,
    query_pkg: str | None,
    candidate_pkg: str,
) -> float:
    """Compute offline Chinese-friendly similarity score in [0.0, 1.2]."""
    if not query_norm or not candidate_norm:
        return 0.0
    if query_norm == candidate_norm:
        base = 1.0
    else:
        q_grams = _char_ngrams(query_norm, 2)
        c_grams = _char_ngrams(candidate_norm, 2)
        union = len(q_grams | c_grams)
        jaccard = (len(q_grams & c_grams) / union) if union else 0.0
        # Substring containment boost for short/contained instructions
        sub_boost = 0.15 if (query_norm in candidate_norm or candidate_norm in query_norm) else 0.0
        base = min(1.0, jaccard + sub_boost)

    pkg_boost = 0.0
    if query_pkg and query_pkg != "global" and query_pkg == candidate_pkg:
        pkg_boost = 0.2
    return base + pkg_boost


def _summarize_event(ev: ActionEvent) -> str:
    coord_suffix = ""
    if ev.point and ev.end_point:
        coord_suffix = f" ({ev.point.x},{ev.point.y})->({ev.end_point.x},{ev.end_point.y})"
    elif ev.point:
        coord_suffix = f" ({ev.point.x},{ev.point.y})"
    desc = ev.description.strip() or ev.action_type.value
    return f"[{ev.action_type.value}] {desc[:120]}{coord_suffix}"


class ActionMemoryStore:
    """Local persistent store for `(app_package, instruction)` operational experience."""

    def __init__(self, db_path: Path | str | None = None) -> None:
        env_path = os.environ.get("XORE_MEMORY_DB_PATH")
        resolved = Path(db_path) if db_path else (Path(env_path) if env_path else _DEFAULT_DB_PATH)
        resolved.parent.mkdir(parents=True, exist_ok=True)
        self._db_path = resolved
        self._init_schema()

    @property
    def db_path(self) -> Path:
        return self._db_path

    @contextlib.contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self._db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA journal_mode=WAL;")
            yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS action_memories (
                    memory_id TEXT PRIMARY KEY,
                    app_package TEXT NOT NULL,
                    normalized_instruction TEXT NOT NULL,
                    instruction TEXT NOT NULL,
                    steps_json TEXT NOT NULL,
                    hints_json TEXT NOT NULL,
                    engine_used TEXT NOT NULL,
                    hit_count INTEGER NOT NULL DEFAULT 0,
                    success_count INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(app_package, normalized_instruction)
                );
                """
            )
            conn.commit()

    @staticmethod
    def _row_to_entry(row: sqlite3.Row) -> ActionMemoryEntry:
        return ActionMemoryEntry(
            memory_id=str(row["memory_id"]),
            app_package=str(row["app_package"]),
            instruction=str(row["instruction"]),
            steps_summary=json.loads(str(row["steps_json"])),
            human_hints=json.loads(str(row["hints_json"])),
            engine_used=str(row["engine_used"]),
            hit_count=int(row["hit_count"]),
            success_count=int(row["success_count"]),
            created_at=datetime.fromisoformat(str(row["created_at"])),
            updated_at=datetime.fromisoformat(str(row["updated_at"])),
        )

    def record_success(
        self,
        instruction: str,
        events: list[ActionEvent],
        app_package: str | None = None,
        engine_used: str = "mobilerun",
    ) -> ActionMemoryEntry | None:
        """Archive a completed task run into SQLite; skips runs with no actionable steps."""
        norm = normalize_instruction(instruction)
        if not norm:
            return None

        # Never archive runs that ended in ERROR or lack any real interaction step
        if any(ev.action_type == ActionType.ERROR for ev in events):
            return None

        actionable = [ev for ev in events if ev.action_type in _ACTIONABLE_TYPES]
        if not actionable:
            return None

        steps_summary = [_summarize_event(ev) for ev in actionable[:12]]
        done_events = [ev for ev in events if ev.action_type == ActionType.DONE and ev.description]
        if done_events:
            steps_summary.append(f"[done] {done_events[-1].description[:120]}")

        hints: list[str] = []
        for ev in events:
            if ev.action_type == ActionType.HINT:
                hint_val = (ev.text or ev.description).strip()
                if hint_val and hint_val not in hints:
                    hints.append(hint_val)

        pkg = (app_package or "global").strip() or "global"
        now_iso = datetime.now(UTC).isoformat()

        with self._connect() as conn:
            existing = conn.execute(
                """
                SELECT * FROM action_memories
                WHERE app_package = ? AND normalized_instruction = ?
                """,
                (pkg, norm),
            ).fetchone()

            if existing is not None:
                merged_hints = list(
                    dict.fromkeys([*json.loads(str(existing["hints_json"])), *hints])
                )
                conn.execute(
                    """
                    UPDATE action_memories
                    SET instruction = ?,
                        steps_json = ?,
                        hints_json = ?,
                        engine_used = ?,
                        success_count = success_count + 1,
                        updated_at = ?
                    WHERE memory_id = ?
                    """,
                    (
                        instruction.strip(),
                        json.dumps(steps_summary, ensure_ascii=False),
                        json.dumps(merged_hints, ensure_ascii=False),
                        engine_used,
                        now_iso,
                        existing["memory_id"],
                    ),
                )
                memory_id = str(existing["memory_id"])
            else:
                memory_id = f"mem-{uuid.uuid4().hex[:8]}"
                conn.execute(
                    """
                    INSERT INTO action_memories (
                        memory_id, app_package, normalized_instruction, instruction,
                        steps_json, hints_json, engine_used, hit_count, success_count,
                        created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, 1, ?, ?)
                    """,
                    (
                        memory_id,
                        pkg,
                        norm,
                        instruction.strip(),
                        json.dumps(steps_summary, ensure_ascii=False),
                        json.dumps(hints, ensure_ascii=False),
                        engine_used,
                        now_iso,
                        now_iso,
                    ),
                )
            conn.commit()
            saved_row = conn.execute(
                "SELECT * FROM action_memories WHERE memory_id = ?", (memory_id,)
            ).fetchone()
            return self._row_to_entry(saved_row) if saved_row else None

    def search_relevant(
        self,
        instruction: str,
        app_package: str | None = None,
        limit: int = 3,
        min_score: float = 0.25,
    ) -> list[ActionMemoryEntry]:
        query_norm = normalize_instruction(instruction)
        if not query_norm:
            return []

        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM action_memories ORDER BY updated_at DESC LIMIT 200"
            ).fetchall()

        scored: list[tuple[float, ActionMemoryEntry]] = []
        for row in rows:
            score = compute_similarity(
                query_norm=query_norm,
                candidate_norm=str(row["normalized_instruction"]),
                query_pkg=app_package,
                candidate_pkg=str(row["app_package"]),
            )
            if score >= min_score:
                scored.append((score, self._row_to_entry(row)))

        scored.sort(key=lambda pair: (pair[0], pair[1].success_count), reverse=True)
        return [entry for _, entry in scored[:limit]]

    def record_hits(self, memory_ids: list[str]) -> None:
        if not memory_ids:
            return
        placeholders = ",".join("?" for _ in memory_ids)
        with self._connect() as conn:
            conn.execute(
                f"UPDATE action_memories SET hit_count = hit_count + 1 "
                f"WHERE memory_id IN ({placeholders})",
                tuple(memory_ids),
            )
            conn.commit()

    def list_memories(
        self,
        query: str | None = None,
        app_package: str | None = None,
        limit: int = 50,
    ) -> list[ActionMemoryEntry]:
        clauses: list[str] = []
        params: list[object] = []
        if app_package:
            clauses.append("app_package = ?")
            params.append(app_package)
        if query and query.strip():
            clauses.append("(instruction LIKE ? OR app_package LIKE ? OR steps_json LIKE ?)")
            like = f"%{query.strip()}%"
            params.extend([like, like, like])

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"SELECT * FROM action_memories {where_sql} ORDER BY updated_at DESC LIMIT ?"
        params.append(max(1, min(limit, 200)))

        with self._connect() as conn:
            rows = conn.execute(sql, tuple(params)).fetchall()
        return [self._row_to_entry(r) for r in rows]

    def delete_memory(self, memory_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM action_memories WHERE memory_id = ?", (memory_id,))
            conn.commit()
            return cur.rowcount > 0

    def clear_memories(self, app_package: str | None = None) -> int:
        with self._connect() as conn:
            if app_package:
                cur = conn.execute(
                    "DELETE FROM action_memories WHERE app_package = ?", (app_package,)
                )
            else:
                cur = conn.execute("DELETE FROM action_memories")
            conn.commit()
            return cur.rowcount

    @staticmethod
    def format_prompt_context(memories: list[ActionMemoryEntry]) -> str:
        """Format matched memories into a concise guidance block for LLM engines."""
        if not memories:
            return ""
        lines: list[str] = [
            "【历史成功经验参考（如当前页面一致可优先参考，遇到差异请结合实时屏幕状态微调）】"
        ]
        for idx, mem in enumerate(memories, start=1):
            lines.append(
                f"{idx}. 历史指令「{mem.instruction}」"
                f"(包名: {mem.app_package}, 成功 {mem.success_count} 次):"
            )
            if mem.human_hints:
                lines.append(f"   - 人工纠偏要点：{'；'.join(mem.human_hints)}")
            for step_line in mem.steps_summary[:8]:
                lines.append(f"   - {step_line}")
        return "\n".join(lines)


_REPLAY_CLICK_RE = re.compile(
    r"^\[(click|long_press)\]\s*(?P<desc>.*?)\s*\((?P<x>\d+),(?P<y>\d+)\)\s*$"
)
_REPLAY_SWIPE_RE = re.compile(
    r"^\[swipe\]\s*(?P<desc>.*?)\s*\((?P<x1>\d+),(?P<y1>\d+)\)->\((?P<x2>\d+),(?P<y2>\d+)\)\s*$"
)
_ANCHOR_QUOTE_RE = re.compile(r"[\"'“「]([^\"'”」]{1,20})[\"'”」]")


def parse_exact_replay_steps(entry: ActionMemoryEntry) -> list[dict[str, object]]:
    """Parse structured replay steps with optional text anchor from a stored ActionMemoryEntry."""
    parsed: list[dict[str, object]] = []
    for line in entry.steps_summary:
        text = line.strip()
        m_click = _REPLAY_CLICK_RE.match(text)
        if m_click:
            desc = m_click.group("desc")
            anchor_m = _ANCHOR_QUOTE_RE.search(desc)
            parsed.append(
                {
                    "kind": m_click.group(1),
                    "x": int(m_click.group("x")),
                    "y": int(m_click.group("y")),
                    "anchor": anchor_m.group(1).strip() if anchor_m else None,
                    "desc": desc,
                }
            )
            continue
        m_swipe = _REPLAY_SWIPE_RE.match(text)
        if m_swipe:
            parsed.append(
                {
                    "kind": "swipe",
                    "x1": int(m_swipe.group("x1")),
                    "y1": int(m_swipe.group("y1")),
                    "x2": int(m_swipe.group("x2")),
                    "y2": int(m_swipe.group("y2")),
                    "anchor": None,
                    "desc": m_swipe.group("desc"),
                }
            )
            continue
        # If any step cannot be deterministically parsed, abort full zero-LLM replay
        return []
    return parsed
