"""Deep module wrapping SQLite WAL, schema migrations, FTS5 dual-search, and sqlite-vec."""

import asyncio
import hashlib
import json
import sqlite3
import struct
import threading
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import sqlite_vec

from myrag.exceptions import DatabaseOperationError, InvalidInputError, MyRAGError, NotFoundError
from myrag.utils.chunking import ChunkSpec
from myrag.utils.text_utils import (
    norm_unicode_for_fts,
    safe_fts_trigram_terms,
    safe_fts_unicode_query,
)

_MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"

_LEGACY_MIGRATION_ALIASES: dict[str, str] = {
    "002_phase2_tabular_and_pages": "002_tabular_and_page_cache",
    "003_phase3_memory_conflicts_gdrive": "003_memory_conflicts_and_gdrive",
    "004_phase4_document_trees": "004_document_trees",
}

DEFAULT_APP_SETTINGS: dict[str, Any] = {
    "memory_mode": "command_only",
    "docs_update_mode": "command_only",
    "daily_budget_usd": 2.00,
    "llm_reasoning_enabled": False,
    "s1_thresholds": {
        "injection": 0.65,
        "relevance": 0.30,
        "evidence": 0.30,
        "contradiction": 0.50,
        "image_visual": 0.50,
        "needs_retrieval": 0.30,
        "query_ambiguous": 0.70,
        "verification_risk_max": 0.35,
        "tree_node": 0.30,
    },
}


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _format_chunk_location(chunk: ChunkSpec) -> str:
    if chunk.page_start is not None:
        if chunk.page_end is not None and chunk.page_end != chunk.page_start:
            return f"Trang {chunk.page_start}-{chunk.page_end}"
        return f"Trang {chunk.page_start}"
    if chunk.line_start is not None:
        if chunk.line_end is not None and chunk.line_end != chunk.line_start:
            return f"Dòng {chunk.line_start}-{chunk.line_end}"
        return f"Dòng {chunk.line_start}"
    return chunk.section_path


@dataclass(slots=True)
class StoredChunk:
    """Persisted chunk record returned by detail lookups."""

    id: int
    file_id: str
    rel_path: str
    title: str
    collection: str
    chunk_index: int
    content: str
    token_count: int
    page_start: int | None
    page_end: int | None
    section_path: str
    line_start: int | None
    line_end: int | None
    page_image_rel_path: str = ""


@dataclass(slots=True)
class RetrievedChunk:
    """Search candidate produced by Hybrid RRF retrieval."""

    chunk_id: int
    file_id: str
    rel_path: str
    title: str
    collection: str
    content: str
    page_start: int | None
    page_end: int | None
    section_path: str
    line_start: int | None
    line_end: int | None
    rrf_score: float
    page_image_rel_path: str = ""


class LocalStore:
    """In-process SQLite store with WAL, FTS5 (`unicode61` + `trigram`), and `sqlite-vec`."""

    def __init__(self, db_path: Path, *, embedding_dim: int = 1024) -> None:
        self.db_path = db_path
        self.embedding_dim = embedding_dim
        self._write_lock = threading.Lock()

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path), timeout=10.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        conn.execute("PRAGMA busy_timeout=5000;")
        conn.enable_load_extension(True)
        sqlite_vec.load(conn)
        conn.enable_load_extension(False)
        return conn

    def _pack_vec(self, vec: list[float]) -> bytes:
        if len(vec) != self.embedding_dim:
            raise DatabaseOperationError(
                f"Embedding dimension mismatch: expected {self.embedding_dim}, got {len(vec)}"
            )
        return struct.pack(f"{self.embedding_dim}f", *vec)

    def _initialize_sync(self) -> None:
        with self._write_lock:
            conn = self._connect()
            try:
                conn.execute(
                    "CREATE TABLE IF NOT EXISTS schema_migrations "
                    "(version TEXT PRIMARY KEY, applied_at TEXT NOT NULL)"
                )
                applied = {
                    row["version"]
                    for row in conn.execute("SELECT version FROM schema_migrations").fetchall()
                }
                for old_ver, new_ver in _LEGACY_MIGRATION_ALIASES.items():
                    if old_ver in applied and new_ver not in applied:
                        conn.execute(
                            "UPDATE schema_migrations SET version = ? WHERE version = ?",
                            (new_ver, old_ver),
                        )
                        applied.remove(old_ver)
                        applied.add(new_ver)
                migration_files = sorted(_MIGRATIONS_DIR.glob("*.sql"))
                for mfile in migration_files:
                    version = mfile.stem
                    if version in applied:
                        continue
                    sql = mfile.read_text(encoding="utf-8")
                    conn.executescript(sql)
                    conn.execute(
                        "INSERT INTO schema_migrations(version, applied_at) VALUES (?, ?)",
                        (version, _utc_now_iso()),
                    )
                now = _utc_now_iso()
                for key, val in DEFAULT_APP_SETTINGS.items():
                    conn.execute(
                        "INSERT OR IGNORE INTO app_settings(key, value_json, updated_at) "
                        "VALUES (?, ?, ?)",
                        (key, json.dumps(val), now),
                    )
                conn.commit()
            except sqlite3.Error as exc:
                raise DatabaseOperationError(f"Failed to initialize SQLite store: {exc}") from exc
            finally:
                conn.close()

    async def initialize(self) -> None:
        """Create schema tables and seed default application settings idempotently."""
        await asyncio.to_thread(self._initialize_sync)

    def _delete_virtual_rows_for_file(self, conn: sqlite3.Connection, file_id: str) -> None:
        chunk_ids = [
            int(row["id"])
            for row in conn.execute(
                "SELECT id FROM chunks WHERE file_id = ?", (file_id,)
            ).fetchall()
        ]
        for cid in chunk_ids:
            conn.execute("DELETE FROM chunks_fts_unicode WHERE rowid = ?", (cid,))
            conn.execute("DELETE FROM chunks_fts_trigram WHERE rowid = ?", (cid,))
            conn.execute("DELETE FROM chunks_vec WHERE rowid = ?", (cid,))
        conn.execute("DELETE FROM chunks WHERE file_id = ?", (file_id,))

    def _upsert_vault_file_sync(
        self,
        *,
        rel_path: str,
        collection: str,
        title: str,
        file_ext: str,
        sha256: str,
        size_bytes: int,
        mtime_ns: int,
        track: str,
        status: str,
        status_message: str,
        chunks: list[ChunkSpec],
        embeddings: list[list[float]],
    ) -> str:
        if len(chunks) != len(embeddings):
            raise DatabaseOperationError("Chunk count does not match embedding count")

        with self._write_lock:
            conn = self._connect()
            try:
                now = _utc_now_iso()
                existing = conn.execute(
                    "SELECT id FROM vault_files WHERE rel_path = ?", (rel_path,)
                ).fetchone()
                file_id = str(existing["id"]) if existing else str(uuid.uuid4())

                if existing:
                    self._delete_virtual_rows_for_file(conn, file_id)
                    conn.execute(
                        """
                        UPDATE vault_files
                        SET collection = ?, title = ?, file_ext = ?, sha256 = ?,
                            size_bytes = ?, mtime_ns = ?, track = ?, status = ?,
                            status_message = ?, chunk_count = ?, indexed_at = ?
                        WHERE id = ?
                        """,
                        (
                            collection,
                            title,
                            file_ext,
                            sha256,
                            size_bytes,
                            mtime_ns,
                            track,
                            status,
                            status_message,
                            len(chunks),
                            now,
                            file_id,
                        ),
                    )
                else:
                    conn.execute(
                        """
                        INSERT INTO vault_files(
                            id, rel_path, collection, title, file_ext, sha256,
                            size_bytes, mtime_ns, track, status, status_message,
                            chunk_count, indexed_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            file_id,
                            rel_path,
                            collection,
                            title,
                            file_ext,
                            sha256,
                            size_bytes,
                            mtime_ns,
                            track,
                            status,
                            status_message,
                            len(chunks),
                            now,
                        ),
                    )

                for chunk, vec in zip(chunks, embeddings, strict=True):
                    cur = conn.execute(
                        """
                        INSERT INTO chunks(
                            file_id, chunk_index, content, token_count,
                            page_start, page_end, section_path, line_start, line_end,
                            page_image_rel_path, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            file_id,
                            chunk.chunk_index,
                            chunk.content,
                            chunk.token_count,
                            chunk.page_start,
                            chunk.page_end,
                            chunk.section_path,
                            chunk.line_start,
                            chunk.line_end,
                            chunk.page_image_rel_path,
                            now,
                        ),
                    )
                    rowid = cur.lastrowid
                    loc = _format_chunk_location(chunk)
                    # Phase 0e lesson: index title + page/location in both FTS5 tables
                    searchable = f"{title} {loc}\n{chunk.content}".strip()
                    conn.execute(
                        "INSERT INTO chunks_fts_unicode(rowid, content_norm) VALUES (?, ?)",
                        (rowid, norm_unicode_for_fts(searchable)),
                    )
                    conn.execute(
                        "INSERT INTO chunks_fts_trigram(rowid, content) VALUES (?, ?)",
                        (rowid, searchable),
                    )
                    conn.execute(
                        "INSERT INTO chunks_vec(rowid, embedding) VALUES (?, ?)",
                        (rowid, self._pack_vec(vec)),
                    )

                conn.commit()
                return file_id
            except sqlite3.Error as exc:
                conn.rollback()
                raise DatabaseOperationError(
                    f"Failed to upsert vault file {rel_path}: {exc}"
                ) from exc
            finally:
                conn.close()

    async def upsert_vault_file_with_chunks(
        self,
        *,
        rel_path: str,
        collection: str,
        title: str,
        file_ext: str,
        sha256: str,
        size_bytes: int,
        mtime_ns: int,
        track: str,
        status: str,
        status_message: str,
        chunks: list[ChunkSpec],
        embeddings: list[list[float]],
    ) -> str:
        """Atomically replace a vault file manifest entry and all its searchable indices."""
        return await asyncio.to_thread(
            self._upsert_vault_file_sync,
            rel_path=rel_path,
            collection=collection,
            title=title,
            file_ext=file_ext,
            sha256=sha256,
            size_bytes=size_bytes,
            mtime_ns=mtime_ns,
            track=track,
            status=status,
            status_message=status_message,
            chunks=chunks,
            embeddings=embeddings,
        )

    def _delete_vault_file_sync(self, rel_path: str) -> bool:
        with self._write_lock:
            conn = self._connect()
            try:
                row = conn.execute(
                    "SELECT id FROM vault_files WHERE rel_path = ?", (rel_path,)
                ).fetchone()
                if not row:
                    return False
                file_id = str(row["id"])
                self._delete_virtual_rows_for_file(conn, file_id)
                conn.execute("DELETE FROM vault_files WHERE id = ?", (file_id,))
                conn.commit()
                return True
            except sqlite3.Error as exc:
                conn.rollback()
                raise DatabaseOperationError(
                    f"Failed to delete vault file {rel_path}: {exc}"
                ) from exc
            finally:
                conn.close()

    async def delete_vault_file(self, rel_path: str) -> bool:
        """Delete a file manifest record and clean its chunks and virtual indices."""
        return await asyncio.to_thread(self._delete_vault_file_sync, rel_path)

    def _list_vault_files_sync(self) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT id, rel_path, collection, title, file_ext, sha256, size_bytes, "
                "mtime_ns, track, status, status_message, chunk_count, indexed_at, "
                "lifecycle_status, effective_note "
                "FROM vault_files ORDER BY collection, rel_path"
            ).fetchall()
            return [dict(row) for row in rows]
        finally:
            conn.close()

    async def list_vault_files(self) -> list[dict[str, Any]]:
        """List all indexed vault file manifest entries."""
        return await asyncio.to_thread(self._list_vault_files_sync)

    def _get_vault_file_sync(self, file_id: str) -> dict[str, Any] | None:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT id, rel_path, collection, title, file_ext, sha256, size_bytes, "
                "mtime_ns, track, status, status_message, chunk_count, indexed_at, "
                "lifecycle_status, effective_note "
                "FROM vault_files WHERE id = ?",
                (file_id,),
            ).fetchone()
            return dict(row) if row else None
        finally:
            conn.close()

    async def get_vault_file(self, file_id: str) -> dict[str, Any]:
        """Fetch a single vault file manifest row by ID or raise NotFoundError."""
        row = await asyncio.to_thread(self._get_vault_file_sync, file_id)
        if row is None:
            raise NotFoundError(f"Vault file {file_id} not found")
        return row

    async def get_vault_file_optional(self, file_id: str) -> dict[str, Any] | None:
        """Fetch a single vault file manifest row by ID, or None if absent."""
        return await asyncio.to_thread(self._get_vault_file_sync, file_id)

    def _put_maintenance_state_sync(self, key: str, value: dict[str, Any]) -> None:
        with self._write_lock:
            conn = self._connect()
            try:
                conn.execute(
                    "INSERT INTO maintenance_state(key, value_json, updated_at) VALUES (?, ?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json, "
                    "updated_at=excluded.updated_at",
                    (key, json.dumps(value, ensure_ascii=False), _utc_now_iso()),
                )
                conn.commit()
            finally:
                conn.close()

    async def put_maintenance_state(self, key: str, value: dict[str, Any]) -> None:
        await asyncio.to_thread(self._put_maintenance_state_sync, key, value)

    def _get_maintenance_state_sync(self, key: str) -> dict[str, Any] | None:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT value_json FROM maintenance_state WHERE key = ?", (key,)
            ).fetchone()
            return json.loads(row["value_json"]) if row else None
        finally:
            conn.close()

    async def get_maintenance_state(self, key: str) -> dict[str, Any] | None:
        return await asyncio.to_thread(self._get_maintenance_state_sync, key)

    def _pending_conflict_revisions_sync(self) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT vf.*, MAX(q.revision) AS queue_revision "
                "FROM conflict_revision_queue q JOIN vault_files vf ON vf.id = q.file_id "
                "WHERE vf.status = 'indexed' AND vf.lifecycle_status = 'active' "
                "AND vf.sha256 = q.sha256 GROUP BY vf.id ORDER BY queue_revision DESC"
            ).fetchall()
            return [dict(row) for row in rows]
        finally:
            conn.close()

    async def pending_conflict_revisions(self) -> list[dict[str, Any]]:
        """Return queued revisions that still match an active indexed file."""
        return await asyncio.to_thread(self._pending_conflict_revisions_sync)

    def _ack_conflict_revision_sync(self, file_id: str, sha256: str, revision: int) -> None:
        with self._write_lock:
            conn = self._connect()
            try:
                conn.execute(
                    "DELETE FROM conflict_revision_queue WHERE file_id = ? AND revision <= ? "
                    "AND EXISTS (SELECT 1 FROM vault_files WHERE id = ? AND sha256 = ? "
                    "AND status = 'indexed' AND lifecycle_status = 'active')",
                    (file_id, revision, file_id, sha256),
                )
                conn.commit()
            finally:
                conn.close()

    async def ack_conflict_revision(self, file_id: str, sha256: str, revision: int) -> None:
        await asyncio.to_thread(self._ack_conflict_revision_sync, file_id, sha256, revision)

    def _get_vault_tree_sync(self) -> dict[str, Any]:
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT id, rel_path, collection, title, file_ext, size_bytes, track, "
                "status, status_message, chunk_count, indexed_at, "
                "lifecycle_status, effective_note "
                "FROM vault_files ORDER BY collection, rel_path"
            ).fetchall()
            collections_map: dict[str, dict[str, Any]] = {}
            total_chunks = 0
            last_indexed_at: str | None = None
            for row in rows:
                item = dict(row)
                col = item["collection"]
                total_chunks += int(item["chunk_count"])
                if last_indexed_at is None or item["indexed_at"] > last_indexed_at:
                    last_indexed_at = item["indexed_at"]
                if col not in collections_map:
                    collections_map[col] = {
                        "name": col,
                        "file_count": 0,
                        "chunk_count": 0,
                        "files": [],
                    }
                collections_map[col]["file_count"] += 1
                collections_map[col]["chunk_count"] += int(item["chunk_count"])
                collections_map[col]["files"].append(item)

            return {
                "collections": list(collections_map.values()),
                "total_files": len(rows),
                "total_chunks": total_chunks,
                "last_indexed_at": last_indexed_at,
            }
        finally:
            conn.close()

    async def get_vault_tree(self) -> dict[str, Any]:
        """Return collections and files grouped for the sidebar tree."""
        return await asyncio.to_thread(self._get_vault_tree_sync)

    def _get_chunk_sync(self, chunk_id: int) -> StoredChunk | None:
        conn = self._connect()
        try:
            row = conn.execute(
                """
                SELECT c.id, c.file_id, vf.rel_path, vf.title, vf.collection,
                       c.chunk_index, c.content, c.token_count,
                       c.page_start, c.page_end, c.section_path, c.line_start, c.line_end,
                       c.page_image_rel_path
                FROM chunks c
                JOIN vault_files vf ON vf.id = c.file_id
                WHERE c.id = ?
                """,
                (chunk_id,),
            ).fetchone()
            if not row:
                return None
            return StoredChunk(
                id=int(row["id"]),
                file_id=str(row["file_id"]),
                rel_path=str(row["rel_path"]),
                title=str(row["title"]),
                collection=str(row["collection"]),
                chunk_index=int(row["chunk_index"]),
                content=str(row["content"]),
                token_count=int(row["token_count"]),
                page_start=row["page_start"],
                page_end=row["page_end"],
                section_path=str(row["section_path"] or ""),
                line_start=row["line_start"],
                line_end=row["line_end"],
                page_image_rel_path=str(row["page_image_rel_path"] or ""),
            )
        finally:
            conn.close()

    async def get_chunk_by_id(self, chunk_id: int) -> StoredChunk:
        """Fetch a single chunk and its source metadata or raise NotFoundError."""
        chunk = await asyncio.to_thread(self._get_chunk_sync, chunk_id)
        if chunk is None:
            raise NotFoundError(f"Chunk {chunk_id} not found")
        return chunk

    def _hybrid_search_sync(
        self,
        query: str,
        query_embedding: list[float],
        collections: list[str] | None,
        top_k: int,
        file_ids: list[str] | None = None,
    ) -> list[RetrievedChunk]:
        conn = self._connect()
        try:
            rrf_scores: dict[int, float] = {}
            scoped = [c for c in (collections or []) if c]
            scoped_fids = [fid for fid in (file_ids or []) if fid]
            scope_placeholders = ",".join("?" for _ in scoped)
            fid_placeholders = ",".join("?" for _ in scoped_fids)
            is_narrowed = bool(scoped or scoped_fids)
            vec_limit = max(top_k * 8 if is_narrowed else top_k * 2, 160 if is_narrowed else 32)

            vec_rows = conn.execute(
                "SELECT rowid FROM chunks_vec WHERE embedding MATCH ? ORDER BY distance LIMIT ?",
                (self._pack_vec(query_embedding), vec_limit),
            ).fetchall()
            for rank, row in enumerate(vec_rows, 1):
                rid = int(row["rowid"])
                rrf_scores[rid] = rrf_scores.get(rid, 0.0) + 1.0 / (60 + rank)

            filter_clauses: list[str] = ["vf.lifecycle_status = 'active'"]
            filter_params: list[Any] = []
            if scoped:
                filter_clauses.append(f"vf.collection IN ({scope_placeholders})")
                filter_params.extend(scoped)
            if scoped_fids:
                filter_clauses.append(f"vf.id IN ({fid_placeholders})")
                filter_params.extend(scoped_fids)
            join_where = " AND ".join(filter_clauses)

            fts_limit = max(top_k * 2, 30)
            unicode_q = safe_fts_unicode_query(query)
            if unicode_q:
                try:
                    u_rows = conn.execute(
                        f"""
                        SELECT f.rowid AS rid
                        FROM chunks_fts_unicode f
                        JOIN chunks c ON c.id = f.rowid
                        JOIN vault_files vf ON vf.id = c.file_id
                        WHERE chunks_fts_unicode MATCH ?
                          AND {join_where}
                        ORDER BY f.rank
                        LIMIT ?
                        """,
                        (unicode_q, *filter_params, fts_limit),
                    ).fetchall()
                    for rank, row in enumerate(u_rows, 1):
                        rid = int(row["rid"])
                        rrf_scores[rid] = rrf_scores.get(rid, 0.0) + 1.0 / (60 + rank)
                except sqlite3.OperationalError:
                    pass

            for term in safe_fts_trigram_terms(query):
                try:
                    t_rows = conn.execute(
                        f"""
                        SELECT f.rowid AS rid
                        FROM chunks_fts_trigram f
                        JOIN chunks c ON c.id = f.rowid
                        JOIN vault_files vf ON vf.id = c.file_id
                        WHERE chunks_fts_trigram MATCH ?
                          AND {join_where}
                        ORDER BY f.rank
                        LIMIT ?
                        """,
                        (term, *filter_params, max(12, top_k)),
                    ).fetchall()
                    term_weight = 4.0 if any(ch.isdigit() for ch in term) else 1.0
                    for rank, row in enumerate(t_rows, 1):
                        rid = int(row["rid"])
                        rrf_scores[rid] = rrf_scores.get(rid, 0.0) + term_weight / (60 + rank)
                except sqlite3.OperationalError:
                    pass

            if not rrf_scores:
                return []

            candidate_ids = [
                rid for rid, _ in sorted(rrf_scores.items(), key=lambda item: -item[1])
            ]
            id_placeholders = ",".join("?" for _ in candidate_ids)
            sql = f"""
                SELECT c.id, c.file_id, vf.rel_path, vf.title, vf.collection,
                       c.content, c.page_start, c.page_end, c.section_path,
                       c.line_start, c.line_end, c.page_image_rel_path
                FROM chunks c
                JOIN vault_files vf ON vf.id = c.file_id
                WHERE c.id IN ({id_placeholders})
                  AND {join_where}
            """
            params: list[Any] = [*candidate_ids, *filter_params]

            rows_by_id = {
                int(row["id"]): row for row in conn.execute(sql, tuple(params)).fetchall()
            }

            results: list[RetrievedChunk] = []
            for rid in candidate_ids:
                row = rows_by_id.get(rid)
                if row is None:
                    continue
                results.append(
                    RetrievedChunk(
                        chunk_id=rid,
                        file_id=str(row["file_id"]),
                        rel_path=str(row["rel_path"]),
                        title=str(row["title"]),
                        collection=str(row["collection"]),
                        content=str(row["content"]),
                        page_start=row["page_start"],
                        page_end=row["page_end"],
                        section_path=str(row["section_path"] or ""),
                        line_start=row["line_start"],
                        line_end=row["line_end"],
                        rrf_score=rrf_scores[rid],
                        page_image_rel_path=str(row["page_image_rel_path"] or ""),
                    )
                )
                if len(results) >= top_k:
                    break
            return results
        finally:
            conn.close()

    async def hybrid_search(
        self,
        query: str,
        query_embedding: list[float],
        collections: list[str] | None = None,
        top_k: int = 20,
        file_ids: list[str] | None = None,
    ) -> list[RetrievedChunk]:
        """Run RRF fusion over sqlite-vec KNN + FTS5 unicode61 + FTS5 trigram."""
        return await asyncio.to_thread(
            self._hybrid_search_sync, query, query_embedding, collections, top_k, file_ids
        )

    def _sample_chunks_for_files_sync(
        self, file_ids: list[str], limit: int
    ) -> list[RetrievedChunk]:
        clean_ids = [fid for fid in file_ids if fid]
        if not clean_ids or limit <= 0:
            return []
        conn = self._connect()
        try:
            placeholders = ",".join("?" for _ in clean_ids)
            rows = conn.execute(
                f"""
                SELECT c.id, c.file_id, vf.rel_path, vf.title, vf.collection,
                       c.content, c.page_start, c.page_end, c.section_path,
                       c.line_start, c.line_end, c.page_image_rel_path, c.chunk_index
                FROM chunks c
                JOIN vault_files vf ON vf.id = c.file_id
                WHERE vf.id IN ({placeholders})
                  AND vf.lifecycle_status = 'active'
                ORDER BY vf.title, c.chunk_index
                """,
                tuple(clean_ids),
            ).fetchall()
            if not rows:
                return []

            total = len(rows)
            if total <= limit:
                picked = rows
            else:
                indices: set[int] = {0, total - 1}
                for pos in range(limit):
                    idx = round(pos * (total - 1) / max(limit - 1, 1))
                    indices.add(idx)
                picked = [rows[idx] for idx in sorted(indices)[:limit]]

            return [
                RetrievedChunk(
                    chunk_id=int(row["id"]),
                    file_id=str(row["file_id"]),
                    rel_path=str(row["rel_path"]),
                    title=str(row["title"]),
                    collection=str(row["collection"]),
                    content=str(row["content"]),
                    page_start=row["page_start"],
                    page_end=row["page_end"],
                    section_path=str(row["section_path"] or ""),
                    line_start=row["line_start"],
                    line_end=row["line_end"],
                    rrf_score=0.015,
                    page_image_rel_path=str(row["page_image_rel_path"] or ""),
                )
                for row in picked
            ]
        finally:
            conn.close()

    async def sample_chunks_for_files(
        self, file_ids: list[str], *, limit: int = 24
    ) -> list[RetrievedChunk]:
        """Return evenly spaced representative chunks spanning full documents for enumeration."""
        return await asyncio.to_thread(self._sample_chunks_for_files_sync, file_ids, limit)

    def _find_preceding_heading_chunk_sync(
        self, file_id: str, page_start: int
    ) -> RetrievedChunk | None:
        if not file_id or page_start <= 1:
            return None
        conn = self._connect()
        try:
            rows = conn.execute(
                """
                SELECT c.id, c.file_id, vf.rel_path, vf.title, vf.collection,
                       c.content, c.page_start, c.page_end, c.section_path,
                       c.line_start, c.line_end, c.page_image_rel_path
                FROM chunks c
                JOIN vault_files vf ON vf.id = c.file_id
                WHERE c.file_id = ?
                  AND vf.lifecycle_status = 'active'
                  AND c.page_start IS NOT NULL
                  AND c.page_start < ?
                ORDER BY c.page_start DESC, c.chunk_index DESC
                LIMIT 30
                """,
                (file_id, page_start),
            ).fetchall()
            for row in rows:
                content = str(row["content"])
                lines = [ln.strip() for ln in content.splitlines()[:12] if ln.strip()]
                has_heading = any(
                    ln.startswith("#")
                    or (ln.startswith("**") and ln.endswith("**") and len(ln) >= 6)
                    for ln in lines
                )
                if has_heading:
                    return RetrievedChunk(
                        chunk_id=int(row["id"]),
                        file_id=str(row["file_id"]),
                        rel_path=str(row["rel_path"]),
                        title=str(row["title"]),
                        collection=str(row["collection"]),
                        content=content,
                        page_start=row["page_start"],
                        page_end=row["page_end"],
                        section_path=str(row["section_path"] or ""),
                        line_start=row["line_start"],
                        line_end=row["line_end"],
                        rrf_score=0.015,
                        page_image_rel_path=str(row["page_image_rel_path"] or ""),
                    )
            return None
        finally:
            conn.close()

    async def find_preceding_heading_chunk(
        self, file_id: str, page_start: int
    ) -> RetrievedChunk | None:
        """Find nearest earlier page chunk in `file_id` containing a Markdown/bold heading."""
        return await asyncio.to_thread(self._find_preceding_heading_chunk_sync, file_id, page_start)

    def _get_all_chunks_for_file_sync(self, file_id: str) -> tuple[list[RetrievedChunk], int]:
        if not file_id:
            return [], 0
        conn = self._connect()
        try:
            rows = conn.execute(
                """
                SELECT c.id, c.file_id, vf.rel_path, vf.title, vf.collection,
                       c.content, c.token_count, c.page_start, c.page_end,
                       c.section_path, c.line_start, c.line_end, c.page_image_rel_path
                FROM chunks c
                JOIN vault_files vf ON vf.id = c.file_id
                WHERE c.file_id = ?
                  AND vf.lifecycle_status = 'active'
                ORDER BY c.chunk_index ASC
                """,
                (file_id,),
            ).fetchall()
            chunks: list[RetrievedChunk] = []
            total_tokens = 0
            for row in rows:
                total_tokens += int(row["token_count"] or 0)
                chunks.append(
                    RetrievedChunk(
                        chunk_id=int(row["id"]),
                        file_id=str(row["file_id"]),
                        rel_path=str(row["rel_path"]),
                        title=str(row["title"]),
                        collection=str(row["collection"]),
                        content=str(row["content"]),
                        page_start=row["page_start"],
                        page_end=row["page_end"],
                        section_path=str(row["section_path"] or ""),
                        line_start=row["line_start"],
                        line_end=row["line_end"],
                        rrf_score=0.02,
                        page_image_rel_path=str(row["page_image_rel_path"] or ""),
                    )
                )
            return chunks, total_tokens
        finally:
            conn.close()

    async def get_all_chunks_for_file(self, file_id: str) -> tuple[list[RetrievedChunk], int]:
        """Return all ordered active chunks for `file_id` alongside summed `token_count`."""
        return await asyncio.to_thread(self._get_all_chunks_for_file_sync, file_id)

    @staticmethod
    def _chat_sessions_has_mode_cols(conn: sqlite3.Connection) -> bool:
        cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(chat_sessions)").fetchall()}
        return "mode" in cols and "source_session_id" in cols

    def _create_session_sync(
        self,
        title: str | None = None,
        collections: list[str] | None = None,
        *,
        mode: str = "chat",
        source_session_id: str | None = None,
    ) -> dict[str, Any]:
        if mode not in {"chat", "search"}:
            raise InvalidInputError(f"Unsupported session mode: {mode}")
        effective_title = (
            title.strip()
            if title is not None and title.strip()
            else ("Tra cứu mới" if mode == "search" else "Cuộc trò chuyện mới")
        )
        clean_source = source_session_id.strip() if source_session_id else None
        with self._write_lock:
            conn = self._connect()
            try:
                sid = str(uuid.uuid4())
                now = _utc_now_iso()
                cols = collections or []
                if self._chat_sessions_has_mode_cols(conn):
                    conn.execute(
                        "INSERT INTO chat_sessions"
                        "(id, title, collections_json, mode, source_session_id, "
                        "created_at, updated_at) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (sid, effective_title, json.dumps(cols), mode, clean_source, now, now),
                    )
                else:
                    conn.execute(
                        "INSERT INTO chat_sessions"
                        "(id, title, collections_json, created_at, updated_at) "
                        "VALUES (?, ?, ?, ?, ?)",
                        (sid, effective_title, json.dumps(cols), now, now),
                    )
                conn.commit()
                return {
                    "id": sid,
                    "title": effective_title,
                    "collections": cols,
                    "mode": mode,
                    "source_session_id": clean_source,
                    "created_at": now,
                    "updated_at": now,
                }
            finally:
                conn.close()

    async def create_session(
        self,
        title: str | None = None,
        collections: list[str] | None = None,
        *,
        mode: str = "chat",
        source_session_id: str | None = None,
    ) -> dict[str, Any]:
        return await asyncio.to_thread(
            self._create_session_sync,
            title,
            collections,
            mode=mode,
            source_session_id=source_session_id,
        )

    def _list_sessions_sync(self, *, mode: str | None = None) -> list[dict[str, Any]]:
        if mode is not None and mode not in {"chat", "search"}:
            raise InvalidInputError(f"Unsupported session mode: {mode}")
        conn = self._connect()
        try:
            has_mode = self._chat_sessions_has_mode_cols(conn)
            if not has_mode:
                if mode == "search":
                    return []
                rows = conn.execute(
                    "SELECT id, title, collections_json, created_at, updated_at "
                    "FROM chat_sessions ORDER BY updated_at DESC"
                ).fetchall()
                return [
                    {
                        "id": str(row["id"]),
                        "title": str(row["title"]),
                        "collections": json.loads(row["collections_json"] or "[]"),
                        "mode": "chat",
                        "source_session_id": None,
                        "created_at": str(row["created_at"]),
                        "updated_at": str(row["updated_at"]),
                    }
                    for row in rows
                ]
            if mode is not None:
                rows = conn.execute(
                    "SELECT id, title, collections_json, mode, source_session_id, "
                    "created_at, updated_at "
                    "FROM chat_sessions WHERE mode = ? ORDER BY updated_at DESC",
                    (mode,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT id, title, collections_json, mode, source_session_id, "
                    "created_at, updated_at "
                    "FROM chat_sessions ORDER BY updated_at DESC"
                ).fetchall()
            return [
                {
                    "id": str(row["id"]),
                    "title": str(row["title"]),
                    "collections": json.loads(row["collections_json"] or "[]"),
                    "mode": str(row["mode"] or "chat"),
                    "source_session_id": row["source_session_id"],
                    "created_at": str(row["created_at"]),
                    "updated_at": str(row["updated_at"]),
                }
                for row in rows
            ]
        finally:
            conn.close()

    async def list_sessions(self, *, mode: str | None = None) -> list[dict[str, Any]]:
        return await asyncio.to_thread(self._list_sessions_sync, mode=mode)

    def _get_session_sync(self, session_id: str) -> dict[str, Any] | None:
        conn = self._connect()
        try:
            has_mode = self._chat_sessions_has_mode_cols(conn)
            if has_mode:
                row = conn.execute(
                    "SELECT id, title, collections_json, mode, source_session_id, "
                    "created_at, updated_at "
                    "FROM chat_sessions WHERE id = ?",
                    (session_id,),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT id, title, collections_json, created_at, updated_at "
                    "FROM chat_sessions WHERE id = ?",
                    (session_id,),
                ).fetchone()
            if not row:
                return None
            return {
                "id": str(row["id"]),
                "title": str(row["title"]),
                "collections": json.loads(row["collections_json"] or "[]"),
                "mode": str(row["mode"] or "chat") if has_mode else "chat",
                "source_session_id": row["source_session_id"] if has_mode else None,
                "created_at": str(row["created_at"]),
                "updated_at": str(row["updated_at"]),
            }
        finally:
            conn.close()

    async def get_session(self, session_id: str) -> dict[str, Any]:
        session = await asyncio.to_thread(self._get_session_sync, session_id)
        if session is None:
            raise NotFoundError(f"Chat session {session_id} not found")
        return session

    def _delete_session_sync(self, session_id: str) -> bool:
        with self._write_lock:
            conn = self._connect()
            try:
                cur = conn.execute("DELETE FROM chat_sessions WHERE id = ?", (session_id,))
                conn.commit()
                return cur.rowcount > 0
            finally:
                conn.close()

    async def delete_session(self, session_id: str) -> None:
        deleted = await asyncio.to_thread(self._delete_session_sync, session_id)
        if not deleted:
            raise NotFoundError(f"Chat session {session_id} not found")

    def _update_session_sync(
        self, session_id: str, *, title: str | None = None, collections: list[str] | None = None
    ) -> None:
        with self._write_lock:
            conn = self._connect()
            try:
                now = _utc_now_iso()
                if title is not None and collections is not None:
                    conn.execute(
                        "UPDATE chat_sessions SET title = ?, collections_json = ?, updated_at = ? "
                        "WHERE id = ?",
                        (title, json.dumps(collections), now, session_id),
                    )
                elif title is not None:
                    conn.execute(
                        "UPDATE chat_sessions SET title = ?, updated_at = ? WHERE id = ?",
                        (title, now, session_id),
                    )
                elif collections is not None:
                    conn.execute(
                        "UPDATE chat_sessions SET collections_json = ?, updated_at = ? "
                        "WHERE id = ?",
                        (json.dumps(collections), now, session_id),
                    )
                else:
                    conn.execute(
                        "UPDATE chat_sessions SET updated_at = ? WHERE id = ?",
                        (now, session_id),
                    )
                conn.commit()
            finally:
                conn.close()

    async def update_session(
        self, session_id: str, *, title: str | None = None, collections: list[str] | None = None
    ) -> None:
        await asyncio.to_thread(
            self._update_session_sync, session_id, title=title, collections=collections
        )

    def _add_message_sync(
        self,
        session_id: str,
        role: str,
        content: str,
        citations: list[dict[str, Any]] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        with self._write_lock:
            conn = self._connect()
            try:
                mid = str(uuid.uuid4())
                now = _utc_now_iso()
                cit_list = citations or []
                meta_dict = metadata or {}
                conn.execute(
                    "INSERT INTO chat_messages"
                    "(id, session_id, role, content, citations_json, metadata_json, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (
                        mid,
                        session_id,
                        role,
                        content,
                        json.dumps(cit_list, ensure_ascii=False),
                        json.dumps(meta_dict, ensure_ascii=False),
                        now,
                    ),
                )
                conn.execute(
                    "UPDATE chat_sessions SET updated_at = ? WHERE id = ?",
                    (now, session_id),
                )
                conn.commit()
                return {
                    "id": mid,
                    "session_id": session_id,
                    "role": role,
                    "content": content,
                    "citations": cit_list,
                    "metadata": meta_dict,
                    "created_at": now,
                }
            finally:
                conn.close()

    async def add_message(
        self,
        session_id: str,
        role: str,
        content: str,
        citations: list[dict[str, Any]] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return await asyncio.to_thread(
            self._add_message_sync, session_id, role, content, citations, metadata
        )

    def _create_chat_attempt_sync(self, session_id: str, query: str) -> str:
        attempt_id = str(uuid.uuid4())
        with self._write_lock:
            conn = self._connect()
            try:
                conn.execute(
                    "INSERT INTO chat_attempts(id, session_id, query, status, created_at) "
                    "VALUES (?, ?, ?, 'unresolved', ?)",
                    (attempt_id, session_id, query, _utc_now_iso()),
                )
                conn.commit()
            finally:
                conn.close()
        return attempt_id

    async def create_chat_attempt(self, session_id: str, query: str) -> str:
        return await asyncio.to_thread(self._create_chat_attempt_sync, session_id, query)

    def _complete_chat_attempt_sync(self, attempt_id: str, message_id: str) -> None:
        with self._write_lock:
            conn = self._connect()
            try:
                conn.execute(
                    "UPDATE chat_attempts SET status = 'completed', assistant_message_id = ? "
                    "WHERE id = ? AND session_id = "
                    "(SELECT session_id FROM chat_messages WHERE id = ? AND role = 'assistant')",
                    (message_id, attempt_id, message_id),
                )
                conn.commit()
            finally:
                conn.close()

    async def complete_chat_attempt(self, attempt_id: str, message_id: str) -> None:
        await asyncio.to_thread(self._complete_chat_attempt_sync, attempt_id, message_id)

    def _list_chat_attempts_sync(
        self, session_id: str, limit: int, before: tuple[str, str] | None
    ) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT id, session_id, query, status, created_at, assistant_message_id "
                "FROM chat_attempts WHERE session_id = ? AND status = 'unresolved' "
                "AND (? IS NULL OR (created_at, id) < (?, ?)) "
                "ORDER BY created_at DESC, id DESC LIMIT ?",
                (session_id, before[0] if before else None, *(before or (None, None)), limit),
            ).fetchall()
            return [dict(row) for row in rows]
        finally:
            conn.close()

    async def list_unresolved_chat_attempts(
        self, session_id: str, limit: int = 101, before: tuple[str, str] | None = None
    ) -> list[dict[str, Any]]:
        return await asyncio.to_thread(self._list_chat_attempts_sync, session_id, limit, before)

    def _list_messages_sync(self, session_id: str, limit: int = 100) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT id, session_id, role, content, citations_json, metadata_json, created_at "
                "FROM chat_messages WHERE session_id = ? ORDER BY created_at ASC LIMIT ?",
                (session_id, limit),
            ).fetchall()
            return [
                {
                    "id": str(row["id"]),
                    "session_id": str(row["session_id"]),
                    "role": str(row["role"]),
                    "content": str(row["content"]),
                    "citations": json.loads(row["citations_json"] or "[]"),
                    "metadata": json.loads(row["metadata_json"] or "{}"),
                    "created_at": str(row["created_at"]),
                }
                for row in rows
            ]
        finally:
            conn.close()

    async def list_messages(self, session_id: str, limit: int = 100) -> list[dict[str, Any]]:
        return await asyncio.to_thread(self._list_messages_sync, session_id, limit)

    def _get_message_by_id_sync(self, message_id: str) -> dict[str, Any] | None:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT id, session_id, role, content, citations_json, metadata_json, created_at "
                "FROM chat_messages WHERE id = ?",
                (message_id,),
            ).fetchone()
            if not row:
                return None
            return {
                "id": str(row["id"]),
                "session_id": str(row["session_id"]),
                "role": str(row["role"]),
                "content": str(row["content"]),
                "citations": json.loads(row["citations_json"] or "[]"),
                "metadata": json.loads(row["metadata_json"] or "{}"),
                "created_at": str(row["created_at"]),
            }
        finally:
            conn.close()

    async def get_message_by_id(self, message_id: str) -> dict[str, Any]:
        """Fetch a single persisted chat message by ID or raise NotFoundError."""
        row = await asyncio.to_thread(self._get_message_by_id_sync, message_id)
        if row is None:
            raise NotFoundError(f"Message {message_id} not found")
        return row

    def _get_all_settings_sync(self) -> dict[str, Any]:
        conn = self._connect()
        try:
            rows = conn.execute("SELECT key, value_json FROM app_settings").fetchall()
            out = dict(DEFAULT_APP_SETTINGS)
            for row in rows:
                out[str(row["key"])] = json.loads(row["value_json"])
            return out
        finally:
            conn.close()

    async def get_all_settings(self) -> dict[str, Any]:
        return await asyncio.to_thread(self._get_all_settings_sync)

    def _update_settings_sync(self, updates: dict[str, Any]) -> dict[str, Any]:
        with self._write_lock:
            conn = self._connect()
            try:
                now = _utc_now_iso()
                for key, val in updates.items():
                    conn.execute(
                        "INSERT INTO app_settings(key, value_json, updated_at) VALUES (?, ?, ?) "
                        "ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, "
                        "updated_at = excluded.updated_at",
                        (key, json.dumps(val), now),
                    )
                conn.commit()
            finally:
                conn.close()
        return self._get_all_settings_sync()

    async def update_settings(self, updates: dict[str, Any]) -> dict[str, Any]:
        return await asyncio.to_thread(self._update_settings_sync, updates)

    def _log_s1_telemetry_sync(
        self,
        *,
        session_id: str | None,
        query: str,
        gate: str,
        model: str,
        candidate_count: int,
        accepted_count: int,
        conflicting_count: int,
        rejected_count: int,
        latency_ms: float,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        with self._write_lock:
            conn = self._connect()
            try:
                conn.execute(
                    """
                    INSERT INTO system_one_telemetry(
                        id, session_id, query, gate, model,
                        candidate_count, accepted_count, conflicting_count, rejected_count,
                        latency_ms, metadata_json, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(uuid.uuid4()),
                        session_id,
                        query,
                        gate,
                        model,
                        candidate_count,
                        accepted_count,
                        conflicting_count,
                        rejected_count,
                        latency_ms,
                        json.dumps(metadata or {}, ensure_ascii=False),
                        _utc_now_iso(),
                    ),
                )
                conn.commit()
            finally:
                conn.close()

    async def log_system_one_telemetry(
        self,
        *,
        session_id: str | None,
        query: str,
        gate: str,
        model: str,
        candidate_count: int,
        accepted_count: int,
        conflicting_count: int,
        rejected_count: int,
        latency_ms: float,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        await asyncio.to_thread(
            self._log_s1_telemetry_sync,
            session_id=session_id,
            query=query,
            gate=gate,
            model=model,
            candidate_count=candidate_count,
            accepted_count=accepted_count,
            conflicting_count=conflicting_count,
            rejected_count=rejected_count,
            latency_ms=latency_ms,
            metadata=metadata,
        )

    async def log_route_telemetry(
        self, *, session_id: str | None, metadata: dict[str, Any]
    ) -> None:
        """Persist request timings without storing prompts or counting another model call."""
        await self.log_system_one_telemetry(
            session_id=session_id,
            query="",
            gate="route_request",
            model="",
            candidate_count=0,
            accepted_count=0,
            conflicting_count=0,
            rejected_count=0,
            latency_ms=float(metadata["total_latency_ms"]),
            metadata=metadata,
        )

    def _get_route_telemetry_summary_sync(self, days: int) -> dict[str, Any]:
        cutoff = (datetime.now(UTC) - timedelta(days=max(1, days))).isoformat()
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT metadata_json FROM system_one_telemetry "
                "WHERE gate = 'route_request' AND created_at >= ?",
                (cutoff,),
            ).fetchall()
        finally:
            conn.close()
        groups: dict[str, list[dict[str, Any]]] = {}
        for row in rows:
            data = json.loads(row["metadata_json"])
            groups.setdefault(data.get("executed_action") or "unknown", []).append(data)
        routes = []
        for action, items in sorted(groups.items()):
            completed = [x for x in items if x.get("outcome") == "completed"]
            durations = sorted(float(x["total_latency_ms"]) for x in completed)
            ttfts = sorted(float(x["ttft_ms"]) for x in completed if x.get("ttft_ms") is not None)
            planner = sorted(
                float(x["planner_latency_ms"]) for x in items if x.get("planner_calls", 0)
            )
            routes.append(
                {
                    "action": action,
                    "count": len(items),
                    "completed": len(completed),
                    "incomplete": len(items) - len(completed),
                    "p50_latency_ms": self._percentile(durations, 0.50) if durations else None,
                    "p95_latency_ms": self._percentile(durations, 0.95) if durations else None,
                    "ttft_samples": len(ttfts),
                    "p50_ttft_ms": self._percentile(ttfts, 0.50) if ttfts else None,
                    "p95_ttft_ms": self._percentile(ttfts, 0.95) if ttfts else None,
                    "planner_calls": sum(int(x.get("planner_calls", 0)) for x in items),
                    "planner_wasted_calls": sum(
                        int(x.get("planner_wasted_calls", 0)) for x in items
                    ),
                    "p50_planner_ms": self._percentile(planner, 0.50) if planner else None,
                    "p95_planner_ms": self._percentile(planner, 0.95) if planner else None,
                }
            )
        return {"days": days, "total_requests": len(rows), "routes": routes}

    async def get_route_telemetry_summary(self, days: int = 30) -> dict[str, Any]:
        """Group request measurements by executed action; exclude incomplete latency samples."""
        return await asyncio.to_thread(self._get_route_telemetry_summary_sync, days)

    def _get_stats_sync(self) -> dict[str, int]:
        conn = self._connect()
        try:
            fcount = conn.execute("SELECT COUNT(*) FROM vault_files").fetchone()[0]
            ccount = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
            scount = conn.execute("SELECT COUNT(*) FROM chat_sessions").fetchone()[0]
            return {
                "file_count": int(fcount),
                "chunk_count": int(ccount),
                "session_count": int(scount),
            }
        finally:
            conn.close()

    async def get_stats(self) -> dict[str, int]:
        return await asyncio.to_thread(self._get_stats_sync)

    # ------------------------------------------------------------------
    # Phase 2 extensions: Tabular catalog & PDF page cache
    # ------------------------------------------------------------------

    def _replace_tabular_catalog_sync(
        self,
        *,
        file_id: str,
        rel_path: str,
        collection: str,
        title: str,
        sheets: list[dict[str, Any]],
    ) -> None:
        with self._write_lock:
            conn = self._connect()
            try:
                now = _utc_now_iso()
                conn.execute("DELETE FROM tabular_sheets WHERE file_id = ?", (file_id,))
                for sh in sheets:
                    conn.execute(
                        """
                        INSERT INTO tabular_sheets(
                            id, file_id, rel_path, collection, title,
                            sheet_name, table_name, row_count, data_start_row,
                            banner, columns_json, sample_rows_json, indexed_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            str(uuid.uuid4()),
                            file_id,
                            rel_path,
                            collection,
                            title,
                            str(sh["sheet_name"]),
                            str(sh["table_name"]),
                            int(sh["row_count"]),
                            int(sh["data_start_row"]),
                            str(sh.get("banner", "")),
                            json.dumps(sh["columns"], ensure_ascii=False),
                            json.dumps(sh.get("sample_rows", []), ensure_ascii=False),
                            now,
                        ),
                    )
                conn.commit()
            except sqlite3.Error as exc:
                conn.rollback()
                raise DatabaseOperationError(
                    f"Failed updating tabular catalog for {rel_path}: {exc}"
                ) from exc
            finally:
                conn.close()

    async def replace_tabular_catalog_for_file(
        self,
        *,
        file_id: str,
        rel_path: str,
        collection: str,
        title: str,
        sheets: list[dict[str, Any]],
    ) -> None:
        """Replace sheet catalog entries for an indexed spreadsheet/CSV file."""
        await asyncio.to_thread(
            self._replace_tabular_catalog_sync,
            file_id=file_id,
            rel_path=rel_path,
            collection=collection,
            title=title,
            sheets=sheets,
        )

    def _get_tabular_tables_for_file_sync(self, rel_path: str) -> list[str]:
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT table_name FROM tabular_sheets WHERE rel_path = ?", (rel_path,)
            ).fetchall()
            return [str(r["table_name"]) for r in rows]
        finally:
            conn.close()

    async def get_tabular_table_names_for_file(self, rel_path: str) -> list[str]:
        """Return DuckDB table names currently registered for `rel_path`."""
        return await asyncio.to_thread(self._get_tabular_tables_for_file_sync, rel_path)

    @staticmethod
    def _row_to_tabular_sheet(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "file_id": str(row["file_id"]),
            "rel_path": str(row["rel_path"]),
            "collection": str(row["collection"]),
            "title": str(row["title"]),
            "sheet_name": str(row["sheet_name"]),
            "table_name": str(row["table_name"]),
            "row_count": int(row["row_count"]),
            "data_start_row": int(row["data_start_row"]),
            "banner": str(row["banner"] or ""),
            "columns": json.loads(row["columns_json"] or "[]"),
            "sample_rows": json.loads(row["sample_rows_json"] or "[]"),
        }

    def _list_tabular_catalog_sync(
        self,
        collections: list[str] | None,
        file_ids: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            where = ["vf.lifecycle_status = 'active'"]
            params: list[Any] = []
            scoped_cols = [c for c in (collections or []) if c]
            if scoped_cols:
                ph = ",".join("?" for _ in scoped_cols)
                where.append(f"ts.collection IN ({ph})")
                params.extend(scoped_cols)
            scoped_files = [f for f in (file_ids or []) if f]
            if scoped_files:
                ph_f = ",".join("?" for _ in scoped_files)
                where.append(f"ts.file_id IN ({ph_f})")
                params.extend(scoped_files)

            rows = conn.execute(
                f"""
                SELECT ts.file_id, ts.rel_path, ts.collection, ts.title, ts.sheet_name,
                       ts.table_name, ts.row_count, ts.data_start_row, ts.banner,
                       ts.columns_json, ts.sample_rows_json
                FROM tabular_sheets ts
                JOIN vault_files vf ON vf.id = ts.file_id
                WHERE {" AND ".join(where)}
                ORDER BY ts.collection, ts.title, ts.sheet_name
                """,
                tuple(params),
            ).fetchall()
            return [self._row_to_tabular_sheet(r) for r in rows]
        finally:
            conn.close()

    async def list_tabular_catalog(
        self,
        collections: list[str] | None = None,
        file_ids: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        """List indexed tabular sheets scoped optionally by collections and/or file_ids."""
        return await asyncio.to_thread(self._list_tabular_catalog_sync, collections, file_ids)

    def _get_tabular_sheet_sync(self, file_id: str, sheet_name: str) -> dict[str, Any] | None:
        conn = self._connect()
        try:
            row = conn.execute(
                """
                SELECT file_id, rel_path, collection, title, sheet_name, table_name,
                       row_count, data_start_row, banner, columns_json, sample_rows_json
                FROM tabular_sheets
                WHERE file_id = ? AND sheet_name = ?
                """,
                (file_id, sheet_name),
            ).fetchone()
            return self._row_to_tabular_sheet(row) if row else None
        finally:
            conn.close()

    async def get_tabular_sheet(self, file_id: str, sheet_name: str) -> dict[str, Any]:
        """Fetch catalog metadata for one sheet or raise NotFoundError."""
        row = await asyncio.to_thread(self._get_tabular_sheet_sync, file_id, sheet_name)
        if row is None:
            raise NotFoundError(f"Tabular sheet '{sheet_name}' not found for file {file_id}")
        return row

    def _list_sheets_for_file_sync(self, file_id: str) -> list[str]:
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT sheet_name FROM tabular_sheets WHERE file_id = ? ORDER BY rowid ASC",
                (file_id,),
            ).fetchall()
            return [str(r["sheet_name"]) for r in rows]
        finally:
            conn.close()

    async def list_sheets_for_file(self, file_id: str) -> list[str]:
        """Return all indexed sheet names for `file_id` in workbook order."""
        return await asyncio.to_thread(self._list_sheets_for_file_sync, file_id)

    def _get_page_cache_sync(self, page_sha256: str) -> dict[str, Any] | None:
        conn = self._connect()
        try:
            row = conn.execute(
                """
                SELECT page_sha256, rel_path, page_num, png_rel_path,
                       ocr_markdown, is_scanned, has_visual_content, created_at
                FROM pdf_page_cache WHERE page_sha256 = ?
                """,
                (page_sha256,),
            ).fetchone()
            if not row:
                return None
            return {
                "page_sha256": str(row["page_sha256"]),
                "rel_path": str(row["rel_path"]),
                "page_num": int(row["page_num"]),
                "png_rel_path": str(row["png_rel_path"]),
                "ocr_markdown": str(row["ocr_markdown"] or ""),
                "is_scanned": bool(row["is_scanned"]),
                "has_visual_content": bool(row["has_visual_content"]),
                "created_at": str(row["created_at"]),
            }
        finally:
            conn.close()

    async def get_page_cache(self, page_sha256: str) -> dict[str, Any] | None:
        """Retrieve cached page PNG/OCR entry by SHA-256."""
        return await asyncio.to_thread(self._get_page_cache_sync, page_sha256)

    def _upsert_page_cache_sync(
        self,
        *,
        page_sha256: str,
        rel_path: str,
        page_num: int,
        png_rel_path: str,
        ocr_markdown: str,
        is_scanned: bool,
        has_visual_content: bool,
    ) -> None:
        with self._write_lock:
            conn = self._connect()
            try:
                conn.execute(
                    """
                    INSERT INTO pdf_page_cache(
                        page_sha256, rel_path, page_num, png_rel_path,
                        ocr_markdown, is_scanned, has_visual_content, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(page_sha256) DO UPDATE SET
                        ocr_markdown = CASE
                            WHEN excluded.ocr_markdown != '' THEN excluded.ocr_markdown
                            ELSE pdf_page_cache.ocr_markdown
                        END,
                        has_visual_content = CASE
                            WHEN excluded.has_visual_content = 1 THEN 1
                            ELSE pdf_page_cache.has_visual_content
                        END
                    """,
                    (
                        page_sha256,
                        rel_path,
                        page_num,
                        png_rel_path,
                        ocr_markdown,
                        1 if is_scanned else 0,
                        1 if has_visual_content else 0,
                        _utc_now_iso(),
                    ),
                )
                conn.commit()
            finally:
                conn.close()

    async def upsert_page_cache(
        self,
        *,
        page_sha256: str,
        rel_path: str,
        page_num: int,
        png_rel_path: str,
        ocr_markdown: str,
        is_scanned: bool,
        has_visual_content: bool,
    ) -> None:
        """Cache rendered page PNG and optional OCR Markdown by page image hash."""
        await asyncio.to_thread(
            self._upsert_page_cache_sync,
            page_sha256=page_sha256,
            rel_path=rel_path,
            page_num=page_num,
            png_rel_path=png_rel_path,
            ocr_markdown=ocr_markdown,
            is_scanned=is_scanned,
            has_visual_content=has_visual_content,
        )

    def _get_page_image_rel_path_sync(self, file_id: str, page_num: int) -> str | None:
        conn = self._connect()
        try:
            row = conn.execute(
                """
                SELECT page_image_rel_path FROM chunks
                WHERE file_id = ? AND page_start <= ? AND COALESCE(page_end, page_start) >= ?
                  AND page_image_rel_path != ''
                LIMIT 1
                """,
                (file_id, page_num, page_num),
            ).fetchone()
            if row:
                return str(row["page_image_rel_path"])
            row2 = conn.execute(
                """
                SELECT p.png_rel_path FROM pdf_page_cache p
                JOIN vault_files vf ON vf.rel_path = p.rel_path
                WHERE vf.id = ? AND p.page_num = ?
                LIMIT 1
                """,
                (file_id, page_num),
            ).fetchone()
            return str(row2["png_rel_path"]) if row2 else None
        finally:
            conn.close()

    async def get_page_image_rel_path(self, file_id: str, page_num: int) -> str:
        """Resolve cached relative PNG path for `(file_id, page_num)` or raise NotFoundError."""
        rel = await asyncio.to_thread(self._get_page_image_rel_path_sync, file_id, page_num)
        if not rel:
            raise NotFoundError(f"Page image for file {file_id} page {page_num} not found")
        return rel

    # ------------------------------------------------------------------
    # Phase 3 extensions: Memories, Conflicts, & Google Drive Sync State
    # ------------------------------------------------------------------

    @staticmethod
    def _row_to_memory(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": str(row["id"]),
            "memory_key": str(row["memory_key"]),
            "content": str(row["content"]),
            "category": str(row["category"] or "general"),
            "source_session_id": row["source_session_id"],
            "status": str(row["status"]),
            "superseded_by": str(row["superseded_by"] or ""),
            "embedding": json.loads(row["embedding_json"] or "[]"),
            "created_at": str(row["created_at"]),
            "updated_at": str(row["updated_at"]),
        }

    def _create_memory_sync(
        self,
        *,
        memory_key: str,
        content: str,
        category: str,
        source_session_id: str | None,
        embedding: list[float] | None,
    ) -> dict[str, Any]:
        with self._write_lock:
            conn = self._connect()
            try:
                mid = str(uuid.uuid4())
                now = _utc_now_iso()
                conn.execute(
                    """
                    INSERT INTO user_memories(
                        id, memory_key, content, category, source_session_id,
                        status, embedding_json, superseded_by, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, 'active', ?, '', ?, ?)
                    """,
                    (
                        mid,
                        memory_key,
                        content,
                        category,
                        source_session_id,
                        json.dumps(embedding or []),
                        now,
                        now,
                    ),
                )
                conn.commit()
                row = conn.execute("SELECT * FROM user_memories WHERE id = ?", (mid,)).fetchone()
                return self._row_to_memory(row)
            finally:
                conn.close()

    async def create_memory(
        self,
        *,
        memory_key: str,
        content: str,
        category: str = "general",
        source_session_id: str | None = None,
        embedding: list[float] | None = None,
    ) -> dict[str, Any]:
        return await asyncio.to_thread(
            self._create_memory_sync,
            memory_key=memory_key,
            content=content,
            category=category,
            source_session_id=source_session_id,
            embedding=embedding,
        )

    def _list_memories_sync(self, status: str | None) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            if status:
                rows = conn.execute(
                    "SELECT * FROM user_memories WHERE status = ? ORDER BY updated_at DESC",
                    (status,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM user_memories ORDER BY updated_at DESC"
                ).fetchall()
            return [self._row_to_memory(r) for r in rows]
        finally:
            conn.close()

    async def list_memories(self, status: str | None = "active") -> list[dict[str, Any]]:
        return await asyncio.to_thread(self._list_memories_sync, status)

    def _get_memory_sync(self, memory_id: str) -> dict[str, Any] | None:
        conn = self._connect()
        try:
            row = conn.execute("SELECT * FROM user_memories WHERE id = ?", (memory_id,)).fetchone()
            return self._row_to_memory(row) if row else None
        finally:
            conn.close()

    async def get_memory(self, memory_id: str) -> dict[str, Any]:
        row = await asyncio.to_thread(self._get_memory_sync, memory_id)
        if row is None:
            raise NotFoundError(f"Memory {memory_id} not found")
        return row

    def _update_memory_sync(
        self,
        memory_id: str,
        *,
        content: str,
        category: str | None,
        embedding: list[float] | None,
    ) -> dict[str, Any] | None:
        with self._write_lock:
            conn = self._connect()
            try:
                now = _utc_now_iso()
                existing = conn.execute(
                    "SELECT * FROM user_memories WHERE id = ?", (memory_id,)
                ).fetchone()
                if not existing:
                    return None
                next_cat = category if category is not None else str(existing["category"])
                next_emb = (
                    json.dumps(embedding)
                    if embedding is not None
                    else str(existing["embedding_json"])
                )
                conn.execute(
                    "UPDATE user_memories SET content = ?, category = ?, embedding_json = ?, "
                    "updated_at = ? WHERE id = ?",
                    (content, next_cat, next_emb, now, memory_id),
                )
                conn.commit()
                row = conn.execute(
                    "SELECT * FROM user_memories WHERE id = ?", (memory_id,)
                ).fetchone()
                return self._row_to_memory(row)
            finally:
                conn.close()

    async def update_memory(
        self,
        memory_id: str,
        *,
        content: str,
        category: str | None = None,
        embedding: list[float] | None = None,
    ) -> dict[str, Any]:
        updated = await asyncio.to_thread(
            self._update_memory_sync,
            memory_id,
            content=content,
            category=category,
            embedding=embedding,
        )
        if updated is None:
            raise NotFoundError(f"Memory {memory_id} not found")
        return updated

    def _deactivate_memory_sync(self, memory_id: str, *, status: str, superseded_by: str) -> bool:
        with self._write_lock:
            conn = self._connect()
            try:
                cur = conn.execute(
                    "UPDATE user_memories SET status = ?, superseded_by = ?, updated_at = ? "
                    "WHERE id = ?",
                    (status, superseded_by, _utc_now_iso(), memory_id),
                )
                conn.commit()
                return cur.rowcount > 0
            finally:
                conn.close()

    async def deactivate_memory(
        self, memory_id: str, *, status: str = "forgotten", superseded_by: str = ""
    ) -> None:
        ok = await asyncio.to_thread(
            self._deactivate_memory_sync, memory_id, status=status, superseded_by=superseded_by
        )
        if not ok:
            raise NotFoundError(f"Memory {memory_id} not found")

    def _list_chunks_for_file_sync(self, file_id: str, limit: int) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute(
                """
                SELECT c.id AS chunk_id, c.file_id, vf.rel_path, vf.title, vf.collection,
                       c.content, c.page_start, c.page_end, c.section_path,
                       c.line_start, c.line_end
                FROM chunks c
                JOIN vault_files vf ON vf.id = c.file_id
                WHERE c.file_id = ?
                ORDER BY c.chunk_index ASC
                LIMIT ?
                """,
                (file_id, limit),
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    async def list_chunks_for_file(self, file_id: str, limit: int = 8) -> list[dict[str, Any]]:
        return await asyncio.to_thread(self._list_chunks_for_file_sync, file_id, limit)

    @staticmethod
    def _row_to_conflict(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": str(row["id"]),
            "file_id_a": str(row["file_id_a"]),
            "file_id_b": str(row["file_id_b"]),
            "rel_path_a": str(row["rel_path_a"] or ""),
            "rel_path_b": str(row["rel_path_b"] or ""),
            "excerpt_a": str(row["excerpt_a"] or ""),
            "excerpt_b": str(row["excerpt_b"] or ""),
            "conflict_type": str(row["conflict_type"] or "semantic"),
            "description": str(row["description"]),
            "resolution_status": str(row["resolution_status"]),
            "resolution_action": str(row["resolution_action"] or ""),
            "resolution_note": str(row["resolution_note"] or ""),
            "s1_scores": json.loads(row["s1_scores_json"] or "{}"),
            "created_at": str(row["created_at"]),
            "resolved_at": row["resolved_at"],
        }

    def _create_conflict_sync(
        self,
        *,
        file_id_a: str,
        file_id_b: str,
        rel_path_a: str,
        rel_path_b: str,
        excerpt_a: str,
        excerpt_b: str,
        description: str,
        conflict_type: str,
        s1_scores: dict[str, Any] | None,
    ) -> dict[str, Any]:
        with self._write_lock:
            conn = self._connect()
            try:
                # Serialize the check and insert across independent store instances/processes.
                conn.execute("BEGIN IMMEDIATE")
                existing = conn.execute(
                    """
                    SELECT * FROM doc_conflicts
                    WHERE resolution_status = 'pending'
                      AND ((file_id_a = ? AND file_id_b = ?)
                           OR (file_id_a = ? AND file_id_b = ?))
                    LIMIT 1
                    """,
                    (file_id_a, file_id_b, file_id_b, file_id_a),
                ).fetchone()
                if existing:
                    return self._row_to_conflict(existing)

                cid = str(uuid.uuid4())
                now = _utc_now_iso()
                conn.execute(
                    """
                    INSERT INTO doc_conflicts(
                        id, file_id_a, file_id_b, rel_path_a, rel_path_b,
                        excerpt_a, excerpt_b, conflict_type, description,
                        resolution_status, resolution_action, resolution_note,
                        s1_scores_json, created_at, resolved_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', '', '', ?, ?, NULL)
                    """,
                    (
                        cid,
                        file_id_a,
                        file_id_b,
                        rel_path_a,
                        rel_path_b,
                        excerpt_a,
                        excerpt_b,
                        conflict_type,
                        description,
                        json.dumps(s1_scores or {}, ensure_ascii=False),
                        now,
                    ),
                )
                conn.commit()
                row = conn.execute("SELECT * FROM doc_conflicts WHERE id = ?", (cid,)).fetchone()
                return self._row_to_conflict(row)
            finally:
                conn.close()

    async def create_conflict(
        self,
        *,
        file_id_a: str,
        file_id_b: str,
        rel_path_a: str,
        rel_path_b: str,
        excerpt_a: str,
        excerpt_b: str,
        description: str,
        conflict_type: str = "semantic",
        s1_scores: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return await asyncio.to_thread(
            self._create_conflict_sync,
            file_id_a=file_id_a,
            file_id_b=file_id_b,
            rel_path_a=rel_path_a,
            rel_path_b=rel_path_b,
            excerpt_a=excerpt_a,
            excerpt_b=excerpt_b,
            description=description,
            conflict_type=conflict_type,
            s1_scores=s1_scores,
        )

    def _list_conflicts_sync(self, status: str | None) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            if status:
                rows = conn.execute(
                    "SELECT * FROM doc_conflicts WHERE resolution_status = ? "
                    "ORDER BY created_at DESC",
                    (status,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM doc_conflicts ORDER BY created_at DESC"
                ).fetchall()
            return [self._row_to_conflict(r) for r in rows]
        finally:
            conn.close()

    async def list_conflicts(self, status: str | None = None) -> list[dict[str, Any]]:
        return await asyncio.to_thread(self._list_conflicts_sync, status)

    def _list_pending_conflict_file_ids_sync(self) -> set[str]:
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT file_id_a, file_id_b FROM doc_conflicts WHERE resolution_status = 'pending'"
            ).fetchall()
            ids: set[str] = set()
            for row in rows:
                ids.add(str(row["file_id_a"]))
                ids.add(str(row["file_id_b"]))
            return ids
        finally:
            conn.close()

    async def list_pending_conflict_file_ids(self) -> set[str]:
        return await asyncio.to_thread(self._list_pending_conflict_file_ids_sync)

    def _resolve_conflict_sync(
        self, conflict_id: str, *, action: str, note: str
    ) -> dict[str, Any] | None:
        if action not in {"keep_new_archive_old", "keep_both_parallel", "keep_old_ignore_new"}:
            raise InvalidInputError(f"Unsupported conflict resolution action: {action}")

        with self._write_lock:
            conn = self._connect()
            try:
                conn.execute("BEGIN IMMEDIATE")
                row = conn.execute(
                    "SELECT * FROM doc_conflicts WHERE id = ?", (conflict_id,)
                ).fetchone()
                if not row:
                    return None
                if row["resolution_status"] != "pending":
                    if row["resolution_action"] == action and row["resolution_note"] == note:
                        return self._row_to_conflict(row)
                    raise MyRAGError(
                        "Mâu thuẫn này đã được giải quyết với lựa chọn khác.",
                        status_code=409,
                        error_code="conflict_already_resolved",
                    )
                fid_new = str(row["file_id_a"])
                fid_old = str(row["file_id_b"])
                now = _utc_now_iso()

                if action == "keep_new_archive_old":
                    conn.execute(
                        "UPDATE vault_files SET lifecycle_status = 'archived', effective_note = ? "
                        "WHERE id = ?",
                        (note or "Archived in favor of newer version", fid_old),
                    )
                    conn.execute(
                        "UPDATE vault_files SET lifecycle_status = 'active' WHERE id = ?",
                        (fid_new,),
                    )
                elif action == "keep_old_ignore_new":
                    conn.execute(
                        "UPDATE vault_files SET lifecycle_status = 'ignored', effective_note = ? "
                        "WHERE id = ?",
                        (note or "Ignored in favor of existing document", fid_new),
                    )
                    conn.execute(
                        "UPDATE vault_files SET lifecycle_status = 'active' WHERE id = ?",
                        (fid_old,),
                    )
                else:  # keep_both_parallel
                    conn.execute(
                        "UPDATE vault_files SET lifecycle_status = 'active', effective_note = ? "
                        "WHERE id IN (?, ?)",
                        (note or "Kept in parallel", fid_new, fid_old),
                    )

                conn.execute(
                    """
                    UPDATE doc_conflicts
                    SET resolution_status = 'resolved',
                        resolution_action = ?,
                        resolution_note = ?,
                        resolved_at = ?
                    WHERE id = ?
                    """,
                    (action, note, now, conflict_id),
                )
                conn.commit()
                updated = conn.execute(
                    "SELECT * FROM doc_conflicts WHERE id = ?", (conflict_id,)
                ).fetchone()
                return self._row_to_conflict(updated)
            finally:
                conn.close()

    async def resolve_conflict(
        self, conflict_id: str, *, action: str, note: str = ""
    ) -> dict[str, Any]:
        res = await asyncio.to_thread(
            self._resolve_conflict_sync, conflict_id, action=action, note=note
        )
        if res is None:
            raise NotFoundError(f"Conflict {conflict_id} not found")
        return res

    def _get_gdrive_state_sync(self, folder_id: str) -> dict[str, Any] | None:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT folder_id, start_page_token, last_sync_at, files_synced "
                "FROM gdrive_sync_state WHERE folder_id = ?",
                (folder_id,),
            ).fetchone()
            return dict(row) if row else None
        finally:
            conn.close()

    async def get_gdrive_state(self, folder_id: str) -> dict[str, Any] | None:
        return await asyncio.to_thread(self._get_gdrive_state_sync, folder_id)

    def _list_gdrive_states_sync(self) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT folder_id, start_page_token, last_sync_at, files_synced "
                "FROM gdrive_sync_state ORDER BY last_sync_at DESC"
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    async def list_gdrive_states(self) -> list[dict[str, Any]]:
        return await asyncio.to_thread(self._list_gdrive_states_sync)

    def _upsert_gdrive_state_sync(
        self, *, folder_id: str, start_page_token: str, files_synced: int
    ) -> None:
        with self._write_lock:
            conn = self._connect()
            try:
                conn.execute(
                    """
                    INSERT INTO gdrive_sync_state(
                        folder_id, start_page_token, last_sync_at, files_synced
                    ) VALUES (?, ?, ?, ?)
                    ON CONFLICT(folder_id) DO UPDATE SET
                        start_page_token = excluded.start_page_token,
                        last_sync_at = excluded.last_sync_at,
                        files_synced = excluded.files_synced
                    """,
                    (folder_id, start_page_token, _utc_now_iso(), files_synced),
                )
                conn.commit()
            finally:
                conn.close()

    async def upsert_gdrive_state(
        self, *, folder_id: str, start_page_token: str, files_synced: int
    ) -> None:
        await asyncio.to_thread(
            self._upsert_gdrive_state_sync,
            folder_id=folder_id,
            start_page_token=start_page_token,
            files_synced=files_synced,
        )

    # ------------------------------------------------------------------
    # Phase 4 extensions: Hierarchical Document Trees & Range Lookup
    # ------------------------------------------------------------------

    def _upsert_document_tree_sync(
        self,
        *,
        file_id: str,
        rel_path: str,
        collection: str,
        title: str,
        node_count: int,
        max_depth: int,
        tree_dict: dict[str, Any],
        tree_file_rel_path: str = "",
    ) -> None:
        with self._write_lock:
            conn = self._connect()
            try:
                conn.execute(
                    """
                    INSERT INTO document_trees(
                        file_id, rel_path, collection, title,
                        node_count, max_depth, tree_json, tree_file_rel_path, indexed_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(file_id) DO UPDATE SET
                        rel_path = excluded.rel_path,
                        collection = excluded.collection,
                        title = excluded.title,
                        node_count = excluded.node_count,
                        max_depth = excluded.max_depth,
                        tree_json = excluded.tree_json,
                        tree_file_rel_path = excluded.tree_file_rel_path,
                        indexed_at = excluded.indexed_at
                    """,
                    (
                        file_id,
                        rel_path,
                        collection,
                        title,
                        node_count,
                        max_depth,
                        json.dumps(tree_dict, ensure_ascii=False),
                        tree_file_rel_path,
                        _utc_now_iso(),
                    ),
                )
                conn.commit()
            finally:
                conn.close()

    async def upsert_document_tree(
        self,
        *,
        file_id: str,
        rel_path: str,
        collection: str,
        title: str,
        node_count: int,
        max_depth: int,
        tree_dict: dict[str, Any],
        tree_file_rel_path: str = "",
    ) -> None:
        """Persist or replace a document's structural navigation tree."""
        await asyncio.to_thread(
            self._upsert_document_tree_sync,
            file_id=file_id,
            rel_path=rel_path,
            collection=collection,
            title=title,
            node_count=node_count,
            max_depth=max_depth,
            tree_dict=tree_dict,
            tree_file_rel_path=tree_file_rel_path,
        )

    def _get_document_tree_sync(self, file_id: str) -> dict[str, Any] | None:
        conn = self._connect()
        try:
            row = conn.execute(
                """
                SELECT dt.file_id, dt.rel_path, dt.collection, dt.title,
                       dt.node_count, dt.max_depth, dt.tree_json,
                       dt.tree_file_rel_path, dt.indexed_at, vf.lifecycle_status
                FROM document_trees dt
                JOIN vault_files vf ON vf.id = dt.file_id
                WHERE dt.file_id = ?
                """,
                (file_id,),
            ).fetchone()
            if not row:
                return None
            return {
                "file_id": str(row["file_id"]),
                "rel_path": str(row["rel_path"]),
                "collection": str(row["collection"]),
                "title": str(row["title"]),
                "node_count": int(row["node_count"]),
                "max_depth": int(row["max_depth"]),
                "tree": json.loads(row["tree_json"] or "{}"),
                "tree_file_rel_path": str(row["tree_file_rel_path"] or ""),
                "indexed_at": str(row["indexed_at"]),
                "lifecycle_status": str(row["lifecycle_status"] or "active"),
            }
        finally:
            conn.close()

    async def get_document_tree(self, file_id: str) -> dict[str, Any] | None:
        return await asyncio.to_thread(self._get_document_tree_sync, file_id)

    def _list_document_trees_sync(
        self, collections: list[str] | None = None, limit: int = 20
    ) -> list[dict[str, Any]]:
        scoped = [c.strip() for c in (collections or []) if c.strip()]
        conn = self._connect()
        try:
            sql = """
                SELECT dt.file_id, dt.rel_path, dt.collection, dt.title,
                       dt.node_count, dt.max_depth, dt.tree_json,
                       dt.tree_file_rel_path, dt.indexed_at
                FROM document_trees dt
                JOIN vault_files vf ON vf.id = dt.file_id
                WHERE vf.lifecycle_status = 'active'
            """
            params: list[Any] = []
            if scoped:
                placeholders = ",".join("?" for _ in scoped)
                sql += f" AND dt.collection IN ({placeholders})"
                params.extend(scoped)
            sql += " ORDER BY dt.node_count DESC, dt.indexed_at DESC LIMIT ?"
            params.append(limit)
            rows = conn.execute(sql, tuple(params)).fetchall()
            return [
                {
                    "file_id": str(r["file_id"]),
                    "rel_path": str(r["rel_path"]),
                    "collection": str(r["collection"]),
                    "title": str(r["title"]),
                    "node_count": int(r["node_count"]),
                    "max_depth": int(r["max_depth"]),
                    "tree": json.loads(r["tree_json"] or "{}"),
                    "tree_file_rel_path": str(r["tree_file_rel_path"] or ""),
                    "indexed_at": str(r["indexed_at"]),
                }
                for r in rows
            ]
        finally:
            conn.close()

    async def list_document_trees(
        self, collections: list[str] | None = None, limit: int = 20
    ) -> list[dict[str, Any]]:
        """List active document navigation trees optionally scoped by collections."""
        return await asyncio.to_thread(self._list_document_trees_sync, collections, limit)

    def _get_chunks_in_range_sync(
        self,
        *,
        file_id: str,
        page_start: int | None,
        page_end: int | None,
        line_start: int | None,
        line_end: int | None,
        limit: int = 12,
    ) -> list[RetrievedChunk]:
        conn = self._connect()
        try:
            sql = """
                SELECT c.id, c.file_id, vf.rel_path, vf.title, vf.collection,
                       c.content, c.page_start, c.page_end, c.section_path,
                       c.line_start, c.line_end, c.page_image_rel_path
                FROM chunks c
                JOIN vault_files vf ON vf.id = c.file_id
                WHERE c.file_id = ?
                  AND vf.lifecycle_status = 'active'
            """
            params: list[Any] = [file_id]
            if page_start is not None:
                pe = page_end if page_end is not None else page_start
                sql += (
                    " AND (COALESCE(c.page_end, c.page_start) >= ?"
                    " AND COALESCE(c.page_start, c.page_end) <= ?)"
                )
                params.extend([page_start, pe])
            elif line_start is not None:
                le = line_end if line_end is not None else line_start
                sql += (
                    " AND (COALESCE(c.line_end, c.line_start) >= ?"
                    " AND COALESCE(c.line_start, c.line_end) <= ?)"
                )
                params.extend([line_start, le])
            sql += " ORDER BY c.chunk_index ASC LIMIT ?"
            params.append(limit)
            rows = conn.execute(sql, tuple(params)).fetchall()
            return [
                RetrievedChunk(
                    chunk_id=int(row["id"]),
                    file_id=str(row["file_id"]),
                    rel_path=str(row["rel_path"]),
                    title=str(row["title"]),
                    collection=str(row["collection"]),
                    content=str(row["content"]),
                    page_start=row["page_start"],
                    page_end=row["page_end"],
                    section_path=str(row["section_path"] or ""),
                    line_start=row["line_start"],
                    line_end=row["line_end"],
                    rrf_score=0.0,
                    page_image_rel_path=str(row["page_image_rel_path"] or ""),
                )
                for row in rows
            ]
        finally:
            conn.close()

    async def get_chunks_in_range(
        self,
        *,
        file_id: str,
        page_start: int | None = None,
        page_end: int | None = None,
        line_start: int | None = None,
        line_end: int | None = None,
        limit: int = 12,
    ) -> list[RetrievedChunk]:
        """Fetch ordered active chunks intersecting a tree node's page or line range."""
        return await asyncio.to_thread(
            self._get_chunks_in_range_sync,
            file_id=file_id,
            page_start=page_start,
            page_end=page_end,
            line_start=line_start,
            line_end=line_end,
            limit=limit,
        )

    def _get_chunks_window_by_index_sync(
        self, file_id: str, center_index: int, radius: int
    ) -> tuple[list[StoredChunk], int]:
        conn = self._connect()
        try:
            count_row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM chunks WHERE file_id = ?", (file_id,)
            ).fetchone()
            total = int(count_row["cnt"]) if count_row else 0
            low = max(0, center_index - max(0, radius))
            high = center_index + max(0, radius)
            rows = conn.execute(
                """
                SELECT c.id, c.file_id, vf.rel_path, vf.title, vf.collection,
                       c.chunk_index, c.content, c.token_count,
                       c.page_start, c.page_end, c.section_path, c.line_start, c.line_end,
                       c.page_image_rel_path
                FROM chunks c
                JOIN vault_files vf ON vf.id = c.file_id
                WHERE c.file_id = ? AND c.chunk_index BETWEEN ? AND ?
                ORDER BY c.chunk_index ASC
                """,
                (file_id, low, high),
            ).fetchall()
            chunks = [
                StoredChunk(
                    id=int(row["id"]),
                    file_id=str(row["file_id"]),
                    rel_path=str(row["rel_path"]),
                    title=str(row["title"]),
                    collection=str(row["collection"]),
                    chunk_index=int(row["chunk_index"]),
                    content=str(row["content"]),
                    token_count=int(row["token_count"]),
                    page_start=row["page_start"],
                    page_end=row["page_end"],
                    section_path=str(row["section_path"] or ""),
                    line_start=row["line_start"],
                    line_end=row["line_end"],
                    page_image_rel_path=str(row["page_image_rel_path"] or ""),
                )
                for row in rows
            ]
            return chunks, total
        finally:
            conn.close()

    async def get_chunks_window_by_index(
        self, file_id: str, center_index: int, radius: int = 3
    ) -> tuple[list[StoredChunk], int]:
        """Fetch neighboring chunks around `center_index` plus total chunk count for `file_id`."""
        return await asyncio.to_thread(
            self._get_chunks_window_by_index_sync, file_id, center_index, radius
        )

    def _list_s1_telemetry_sync(
        self, *, gate: str | None = None, limit: int = 200
    ) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            sql = (
                "SELECT id, session_id, query, gate, model, candidate_count, "
                "accepted_count, conflicting_count, rejected_count, latency_ms, "
                "metadata_json, created_at FROM system_one_telemetry"
            )
            params: list[Any] = []
            if gate:
                sql += " WHERE gate = ?"
                params.append(gate)
            sql += " ORDER BY created_at DESC LIMIT ?"
            params.append(limit)
            rows = conn.execute(sql, tuple(params)).fetchall()
            out: list[dict[str, Any]] = []
            for row in rows:
                out.append(
                    {
                        "id": str(row["id"]),
                        "session_id": row["session_id"],
                        "query": str(row["query"]),
                        "gate": str(row["gate"]),
                        "model": str(row["model"]),
                        "candidate_count": int(row["candidate_count"]),
                        "accepted_count": int(row["accepted_count"]),
                        "conflicting_count": int(row["conflicting_count"]),
                        "rejected_count": int(row["rejected_count"]),
                        "latency_ms": float(row["latency_ms"]),
                        "metadata": json.loads(row["metadata_json"] or "{}"),
                        "created_at": str(row["created_at"]),
                    }
                )
            return out
        finally:
            conn.close()

    async def list_system_one_telemetry(
        self, *, gate: str | None = None, limit: int = 200
    ) -> list[dict[str, Any]]:
        """List recent System One telemetry entries (newest first)."""
        return await asyncio.to_thread(self._list_s1_telemetry_sync, gate=gate, limit=limit)

    @staticmethod
    def _percentile(sorted_vals: list[float], pct: float) -> float:
        if not sorted_vals:
            return 0.0
        idx = min(len(sorted_vals) - 1, max(0, int(round((len(sorted_vals) - 1) * pct))))
        return round(sorted_vals[idx], 2)

    def _get_telemetry_summary_sync(self, days: int = 30) -> dict[str, Any]:
        cutoff = (datetime.now(UTC) - timedelta(days=max(1, days))).isoformat()
        conn = self._connect()
        try:
            rows = conn.execute(
                """
                SELECT id, session_id, query, gate, model, candidate_count,
                       accepted_count, conflicting_count, rejected_count, latency_ms,
                       metadata_json, created_at
                FROM system_one_telemetry
                WHERE created_at >= ? AND gate != 'route_request'
                ORDER BY created_at DESC
                """,
                (cutoff,),
            ).fetchall()

            by_gate: dict[str, list[sqlite3.Row]] = {}
            for r in rows:
                by_gate.setdefault(str(r["gate"]), []).append(r)

            gates_stats: list[dict[str, Any]] = []
            for gate_name, g_rows in sorted(by_gate.items()):
                latencies = sorted(float(r["latency_ms"]) for r in g_rows)
                total_cand = sum(int(r["candidate_count"]) for r in g_rows)
                total_acc = sum(int(r["accepted_count"]) for r in g_rows)
                total_conf = sum(int(r["conflicting_count"]) for r in g_rows)
                total_rej = sum(int(r["rejected_count"]) for r in g_rows)
                denom = max(1, total_cand)
                gates_stats.append(
                    {
                        "gate": gate_name,
                        "count": len(g_rows),
                        "p50_latency_ms": self._percentile(latencies, 0.50),
                        "p95_latency_ms": self._percentile(latencies, 0.95),
                        "avg_candidates": round(total_cand / len(g_rows), 2),
                        "accept_rate": round(total_acc / denom, 4),
                        "conflict_rate": round(total_conf / denom, 4),
                        "reject_rate": round(total_rej / denom, 4),
                    }
                )

            recent = [
                {
                    "id": str(r["id"]),
                    "gate": str(r["gate"]),
                    "query": str(r["query"])[:140],
                    "candidate_count": int(r["candidate_count"]),
                    "accepted_count": int(r["accepted_count"]),
                    "conflicting_count": int(r["conflicting_count"]),
                    "rejected_count": int(r["rejected_count"]),
                    "latency_ms": round(float(r["latency_ms"]), 2),
                    "metadata": json.loads(r["metadata_json"] or "{}"),
                    "created_at": str(r["created_at"]),
                }
                for r in rows[:25]
            ]
            chot3_recent = [
                {
                    "id": str(r["id"]),
                    "gate": str(r["gate"]),
                    "query": str(r["query"])[:140],
                    "accepted_count": int(r["accepted_count"]),
                    "rejected_count": int(r["rejected_count"]),
                    "latency_ms": round(float(r["latency_ms"]), 2),
                    "metadata": json.loads(r["metadata_json"] or "{}"),
                    "created_at": str(r["created_at"]),
                }
                for r in rows
                if str(r["gate"]) == "chot3_verifier"
            ][:25]
            return {
                "days": days,
                "total_calls": len(rows),
                "gates": gates_stats,
                "recent_rows": recent,
                "chot3_recent": chot3_recent,
            }
        finally:
            conn.close()

    def _delete_document_tree_sync(self, file_id: str) -> None:
        with self._write_lock:
            conn = self._connect()
            try:
                conn.execute("DELETE FROM document_trees WHERE file_id = ?", (file_id,))
                conn.commit()
            finally:
                conn.close()

    async def delete_document_tree(self, file_id: str) -> None:
        """Delete stored navigation tree for a file (e.g. when re-indexed without sections)."""
        await asyncio.to_thread(self._delete_document_tree_sync, file_id)

    # ------------------------------------------------------------------
    # Background Async Jobs (`async_jobs` table)
    # ------------------------------------------------------------------

    def _claim_vault_sync_request_sync(
        self,
        *,
        job_id: str,
        payload: dict[str, Any],
        idempotency_key: str | None,
        payload_hash: str,
    ) -> dict[str, Any]:
        """Atomically claim a sync job and, when keyed, persist its replay ledger."""
        now = _utc_now_iso()
        payload_str = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            if idempotency_key:
                existing = conn.execute(
                    "SELECT * FROM sync_idempotency WHERE idempotency_key = ?",
                    (idempotency_key,),
                ).fetchone()
                if existing is not None:
                    conn.rollback()
                    return {
                        "claimed": False,
                        "replay": True,
                        "conflict": str(existing["payload_hash"]) != payload_hash,
                        "job_id": str(existing["job_id"]),
                        "status": str(existing["status"]),
                        "result": json.loads(existing["result_json"] or "{}"),
                        "error_code": str(existing["error_code"] or ""),
                    }
            running = conn.execute(
                "SELECT 1 FROM async_jobs WHERE job_type = ? AND status = ? LIMIT 1",
                ("vault_sync", "running"),
            ).fetchone()
            if running is not None:
                conn.rollback()
                return {
                    "claimed": False,
                    "replay": False,
                    "conflict": False,
                    "job_id": "",
                    "status": "running",
                    "result": {},
                    "error_code": "sync_outcome_unknown",
                }
            conn.execute(
                "INSERT INTO async_jobs(id, job_type, status, payload_json, result_json, "
                "error_message, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (job_id, "vault_sync", "running", payload_str, "{}", "", now, now),
            )
            if idempotency_key:
                conn.execute(
                    "INSERT INTO sync_idempotency("
                    "idempotency_key, payload_hash, job_id, status, result_json, "
                    "error_code, created_at, updated_at"
                    ") VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (idempotency_key, payload_hash, job_id, "running", "{}", "", now, now),
                )
            conn.commit()
            return {
                "claimed": True,
                "replay": False,
                "conflict": False,
                "job_id": job_id,
                "status": "running",
                "result": {},
                "error_code": "",
            }
        finally:
            conn.close()

    async def claim_vault_sync_request(
        self,
        *,
        job_id: str,
        payload: dict[str, Any],
        idempotency_key: str | None = None,
        payload_hash: str | None = None,
    ) -> dict[str, Any]:
        digest = (
            payload_hash
            or hashlib.sha256(
                json.dumps(
                    payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
                ).encode()
            ).hexdigest()
        )
        return await asyncio.to_thread(
            self._claim_vault_sync_request_sync,
            job_id=job_id,
            payload=payload,
            idempotency_key=idempotency_key,
            payload_hash=digest,
        )

    async def claim_vault_sync_job(self, job_id: str, payload: dict[str, Any]) -> bool:
        result = await self.claim_vault_sync_request(job_id=job_id, payload=payload)
        return bool(result["claimed"])

    def _update_claimed_vault_job_sync(
        self,
        job_id: str,
        status: str,
        payload: dict[str, Any],
        result: dict[str, Any] | None,
        error_message: str,
    ) -> bool:
        conn = self._connect()
        try:
            now = _utc_now_iso()
            result_json = json.dumps(result or {}, ensure_ascii=False)
            conn.execute("BEGIN IMMEDIATE")
            cursor = conn.execute(
                "UPDATE async_jobs SET status = ?, payload_json = ?, result_json = ?, "
                "error_message = ?, updated_at = ? "
                "WHERE id = ? AND job_type = 'vault_sync' AND status = 'running'",
                (
                    status,
                    json.dumps(payload, ensure_ascii=False),
                    result_json,
                    error_message,
                    now,
                    job_id,
                ),
            )
            if cursor.rowcount == 1:
                conn.execute(
                    "UPDATE sync_idempotency SET status = ?, result_json = ?, "
                    "error_code = ?, updated_at = ? WHERE job_id = ?",
                    (
                        status,
                        result_json,
                        "" if not error_message else "sync_failed",
                        now,
                        job_id,
                    ),
                )
            conn.commit()
            return cursor.rowcount == 1
        finally:
            conn.close()

    async def update_claimed_vault_job(
        self,
        *,
        job_id: str,
        status: str,
        payload: dict[str, Any],
        result: dict[str, Any] | None = None,
        error_message: str = "",
    ) -> bool:
        return await asyncio.to_thread(
            self._update_claimed_vault_job_sync, job_id, status, payload, result, error_message
        )

    def _upsert_async_job_sync(
        self,
        *,
        job_id: str,
        job_type: str,
        status: str,
        payload: dict[str, Any],
        result: dict[str, Any] | None = None,
        error_message: str = "",
    ) -> dict[str, Any]:
        now = _utc_now_iso()
        payload_str = json.dumps(payload, ensure_ascii=False)
        result_str = json.dumps(result or {}, ensure_ascii=False)
        with self._write_lock:
            conn = self._connect()
            try:
                conn.execute(
                    """
                    INSERT INTO async_jobs(
                        id, job_type, status, payload_json, result_json,
                        error_message, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        status = excluded.status,
                        payload_json = excluded.payload_json,
                        result_json = excluded.result_json,
                        error_message = excluded.error_message,
                        updated_at = excluded.updated_at
                    """,
                    (
                        job_id,
                        job_type,
                        status,
                        payload_str,
                        result_str,
                        error_message,
                        now,
                        now,
                    ),
                )
                conn.commit()
                row = conn.execute("SELECT * FROM async_jobs WHERE id = ?", (job_id,)).fetchone()
                return {
                    "id": str(row["id"]),
                    "job_type": str(row["job_type"]),
                    "status": str(row["status"]),
                    "payload": json.loads(row["payload_json"] or "{}"),
                    "result": json.loads(row["result_json"] or "{}"),
                    "error_message": str(row["error_message"] or ""),
                    "created_at": str(row["created_at"]),
                    "updated_at": str(row["updated_at"]),
                }
            finally:
                conn.close()

    async def upsert_async_job(
        self,
        *,
        job_id: str,
        job_type: str,
        status: str,
        payload: dict[str, Any],
        result: dict[str, Any] | None = None,
        error_message: str = "",
    ) -> dict[str, Any]:
        """Insert or update a persisted background job record."""
        return await asyncio.to_thread(
            self._upsert_async_job_sync,
            job_id=job_id,
            job_type=job_type,
            status=status,
            payload=payload,
            result=result,
            error_message=error_message,
        )

    def _get_latest_async_job_sync(self, job_type: str = "vault_sync") -> dict[str, Any] | None:
        conn = self._connect()
        try:
            row = conn.execute(
                """
                SELECT * FROM async_jobs
                WHERE job_type = ?
                ORDER BY updated_at DESC, created_at DESC
                LIMIT 1
                """,
                (job_type,),
            ).fetchone()
            if not row:
                return None
            return {
                "id": str(row["id"]),
                "job_type": str(row["job_type"]),
                "status": str(row["status"]),
                "payload": json.loads(row["payload_json"] or "{}"),
                "result": json.loads(row["result_json"] or "{}"),
                "error_message": str(row["error_message"] or ""),
                "created_at": str(row["created_at"]),
                "updated_at": str(row["updated_at"]),
            }
        finally:
            conn.close()

    async def get_latest_async_job(self, job_type: str = "vault_sync") -> dict[str, Any] | None:
        """Return the most recent async job row for `job_type`, if any."""
        return await asyncio.to_thread(self._get_latest_async_job_sync, job_type)

    async def get_async_job(self, job_id: str) -> dict[str, Any] | None:
        """Return one persisted async job by id for idempotent replay."""
        return await asyncio.to_thread(self._get_async_job_sync, job_id)

    def _get_async_job_sync(self, job_id: str) -> dict[str, Any] | None:
        conn = self._connect()
        try:
            row = conn.execute("SELECT * FROM async_jobs WHERE id = ?", (job_id,)).fetchone()
            if not row:
                return None
            return {
                "id": str(row["id"]),
                "job_type": str(row["job_type"]),
                "status": str(row["status"]),
                "payload": json.loads(row["payload_json"] or "{}"),
                "result": json.loads(row["result_json"] or "{}"),
                "error_message": str(row["error_message"] or ""),
                "created_at": str(row["created_at"]),
                "updated_at": str(row["updated_at"]),
            }
        finally:
            conn.close()

    async def get_telemetry_summary(self, days: int = 30) -> dict[str, Any]:
        """Aggregate System One call volume, latency percentiles, and acceptance rates per gate."""
        return await asyncio.to_thread(self._get_telemetry_summary_sync, days)
