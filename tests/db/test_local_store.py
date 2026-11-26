"""Tests for `LocalStore` SQLite WAL, schema migrations, FTS5 recall, and `sqlite-vec`."""

import sqlite3
from pathlib import Path

import pytest

from myrag.db.store import LocalStore
from myrag.utils.chunking import ChunkSpec
from tests.fakes import deterministic_vector


@pytest.mark.asyncio
async def test_store_migrations_fts_vec_scope_and_delete(tmp_path: Path) -> None:
    db_path = tmp_path / "index" / "myrag.sqlite"
    store = LocalStore(db_path, embedding_dim=1024)
    await store.initialize()
    await store.initialize()  # idempotent second run

    await store.upsert_vault_file_with_chunks(
        rel_path="legal/dieu_kien_vn.pdf",
        collection="legal",
        title="dieu_kien_vn.pdf",
        file_ext=".pdf",
        sha256="aaa111",
        size_bytes=512,
        mtime_ns=1,
        track="track_c",
        status="indexed",
        status_message="",
        chunks=[
            ChunkSpec(
                chunk_index=0,
                content="Điều kiện thông quan đặc biệt đối với hàng điện tử.",
                token_count=12,
                page_start=5,
                page_end=5,
                section_path="Trang 5",
                line_start=None,
                line_end=None,
            )
        ],
        embeddings=[deterministic_vector("điều kiện thông quan hàng điện tử")],
    )

    await store.upsert_vault_file_with_chunks(
        rel_path="specs/jp_qc.md",
        collection="specs",
        title="jp_qc.md",
        file_ext=".md",
        sha256="bbb222",
        size_bytes=256,
        mtime_ns=2,
        track="track_c",
        status="indexed",
        status_message="",
        chunks=[
            ChunkSpec(
                chunk_index=0,
                content="半導体ウエハー検査基準 HS-8471 準拠。",
                token_count=10,
                page_start=None,
                page_end=None,
                section_path="QC",
                line_start=1,
                line_end=3,
            )
        ],
        embeddings=[deterministic_vector("半導体ウエハー HS-8471")],
    )

    # 1. Accentless Vietnamese query recalls `Điều kiện` in `legal`
    vn_hits = await store.hybrid_search(
        "dieu kien thong quan",
        deterministic_vector("dieu kien thong quan"),
        collections=["legal"],
        top_k=5,
    )
    assert len(vn_hits) == 1
    assert vn_hits[0].collection == "legal"
    assert vn_hits[0].page_start == 5

    # 2. Metadata page search (`Trang 5`) recalls via FTS5 title+page indexing
    page_hits = await store.hybrid_search(
        "dieu_kien_vn Trang 5",
        deterministic_vector("unrelated fallback"),
        top_k=5,
    )
    assert any(h.title == "dieu_kien_vn.pdf" and h.page_start == 5 for h in page_hits)

    # 3. CJK / code trigram recall scoped to `specs`
    cjk_hits = await store.hybrid_search(
        "半導体 HS-8471",
        deterministic_vector("半導体 HS-8471"),
        collections=["specs"],
        top_k=5,
    )
    assert len(cjk_hits) == 1
    assert cjk_hits[0].title == "jp_qc.md"

    # 4. Deletion removes chunks + virtual FTS5 + vec0 entries cleanly
    assert await store.delete_vault_file("legal/dieu_kien_vn.pdf") is True
    after_del = await store.hybrid_search(
        "dieu kien thong quan",
        deterministic_vector("dieu kien thong quan"),
        collections=["legal"],
        top_k=5,
    )
    assert after_del == []


@pytest.mark.asyncio
async def test_legacy_migration_aliases_upgrade_seamlessly(tmp_path: Path) -> None:
    db_path = tmp_path / "index" / "legacy.sqlite"
    store = LocalStore(db_path, embedding_dim=1024)
    await store.initialize()

    # Simulate an existing DB recorded under old phase-named migration versions
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute(
            "UPDATE schema_migrations SET version = '002_phase2_tabular_and_pages' "
            "WHERE version = '002_tabular_and_page_cache'"
        )
        conn.execute(
            "UPDATE schema_migrations SET version = '003_phase3_memory_conflicts_gdrive' "
            "WHERE version = '003_memory_conflicts_and_gdrive'"
        )
        conn.execute(
            "UPDATE schema_migrations SET version = '004_phase4_document_trees' "
            "WHERE version = '004_document_trees'"
        )
        conn.commit()
    finally:
        conn.close()

    # Re-initializing upgrades version markers cleanly without re-running ALTER TABLE
    await store.initialize()

    conn = sqlite3.connect(str(db_path))
    try:
        versions = {
            row[0] for row in conn.execute("SELECT version FROM schema_migrations").fetchall()
        }
    finally:
        conn.close()

    assert versions == {
        "001_initial_schema",
        "002_tabular_and_page_cache",
        "003_memory_conflicts_and_gdrive",
        "004_document_trees",
    }
