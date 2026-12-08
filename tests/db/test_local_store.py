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
        "005_knowledge_maintenance",
        "006_conflict_revision_queue",
        "007_backfill_conflict_revisions",
        "008_sync_idempotency",
        "009_chat_attempts",
        "010_session_mode",
    }


@pytest.mark.asyncio
async def test_hybrid_search_ranks_fts_by_bm25_supports_file_ids_and_sampling(
    tmp_path: Path,
) -> None:
    store = LocalStore(tmp_path / "index" / "bm25.sqlite", embedding_dim=1024)
    await store.initialize()

    generic_vec = deterministic_vector("phu luc hang hoa thong tu")
    chunks_a = [
        ChunkSpec(
            chunk_index=i,
            content=(
                f"Mục lục tổng hợp phụ lục hàng hóa thông tư trang {i + 1}."
                if i != 14
                else "Biểu phụ lục: | 5208.22.00 | Vải dệt thoi từ bông trên 85% |"
            ),
            token_count=12,
            page_start=i + 1,
            page_end=i + 1,
            section_path=f"Trang {i + 1}",
            line_start=None,
            line_end=None,
        )
        for i in range(15)
    ]
    fid_a = await store.upsert_vault_file_with_chunks(
        rel_path="reg/tt33.pdf",
        collection="reg",
        title="tt33.pdf",
        file_ext=".pdf",
        sha256="h-a",
        size_bytes=2000,
        mtime_ns=1,
        track="track_b",
        status="indexed",
        status_message="",
        chunks=chunks_a,
        embeddings=[generic_vec for _ in chunks_a],
    )

    chunks_b = [
        ChunkSpec(
            chunk_index=i,
            content=f"Bảng phụ lục hàng hóa biểu thuế sheet {i + 1}.",
            token_count=10,
            page_start=None,
            page_end=None,
            section_path=f"Sheet {i + 1}",
            line_start=None,
            line_end=None,
        )
        for i in range(5)
    ]
    await store.upsert_vault_file_with_chunks(
        rel_path="reg/bieu_thue.xlsx",
        collection="reg",
        title="bieu_thue.xlsx",
        file_ext=".xlsx",
        sha256="h-b",
        size_bytes=1000,
        mtime_ns=2,
        track="track_a",
        status="indexed",
        status_message="",
        chunks=chunks_b,
        embeddings=[generic_vec for _ in chunks_b],
    )

    # 1. Exact code inside long query must hit top 3 via BM25 + code trigram priority
    hits = await store.hybrid_search(
        "theo phụ lục của thông tư đó, mã HS 5208.22.00 là mặt hàng gì?",
        generic_vec,
        top_k=3,
    )
    assert any("5208.22.00" in h.content for h in hits)

    # 2. Scoped file_ids must exclude other files
    scoped_hits = await store.hybrid_search(
        "phụ lục hàng hóa",
        generic_vec,
        file_ids=[fid_a],
        top_k=5,
    )
    assert scoped_hits
    assert all(h.file_id == fid_a for h in scoped_hits)

    # 3. Document sampling covers start through end chunks cleanly
    sampled = await store.sample_chunks_for_files([fid_a], limit=6)
    pages = [h.page_start for h in sampled]
    assert len(sampled) == 6
    assert 1 in pages
    assert 15 in pages


@pytest.mark.asyncio
async def test_find_preceding_heading_chunk_returns_nearest_heading_page(tmp_path: Path) -> None:
    store = LocalStore(tmp_path / "index" / "heading.sqlite", embedding_dim=1024)
    await store.initialize()
    vec = deterministic_vector("appendix table")
    chunks = [
        ChunkSpec(
            chunk_index=0,
            content="1\n**Phụ lục**\n**DANH MỤC RỦI RO TRUNG BÌNH**\n| STT | Tên |",
            token_count=12,
            page_start=5,
            page_end=5,
            section_path="Trang 5",
            line_start=None,
            line_end=None,
        ),
        ChunkSpec(
            chunk_index=1,
            content="2\n|---|---|\n| 5208.10.00 | Vải khác |",
            token_count=10,
            page_start=8,
            page_end=8,
            section_path="Trang 8",
            line_start=None,
            line_end=None,
        ),
        ChunkSpec(
            chunk_index=2,
            content="6\n|---|---|\n| 5208.22.00 | Vải dệt thoi |",
            token_count=10,
            page_start=10,
            page_end=10,
            section_path="Trang 10",
            line_start=None,
            line_end=None,
        ),
    ]
    fid = await store.upsert_vault_file_with_chunks(
        rel_path="reg/tt33.pdf",
        collection="reg",
        title="tt33.pdf",
        file_ext=".pdf",
        sha256="hd-1",
        size_bytes=1200,
        mtime_ns=1,
        track="track_b",
        status="indexed",
        status_message="",
        chunks=chunks,
        embeddings=[vec for _ in chunks],
    )

    found = await store.find_preceding_heading_chunk(fid, page_start=10)
    assert found is not None
    assert found.page_start == 5
    assert "DANH MỤC RỦI RO TRUNG BÌNH" in found.content

    assert await store.find_preceding_heading_chunk(fid, page_start=5) is None


@pytest.mark.asyncio
async def test_get_all_chunks_for_file_returns_ordered_chunks_and_token_sum(
    tmp_path: Path,
) -> None:
    store = LocalStore(tmp_path / "index" / "all_chunks.sqlite", embedding_dim=1024)
    await store.initialize()
    vec = deterministic_vector("ordered chunks")
    chunks = [
        ChunkSpec(
            chunk_index=i,
            content=f"Paragraph content number {i + 1}",
            token_count=(i + 1) * 10,
            page_start=i + 1,
            page_end=i + 1,
            section_path=f"Trang {i + 1}",
            line_start=None,
            line_end=None,
        )
        for i in range(5)
    ]
    fid = await store.upsert_vault_file_with_chunks(
        rel_path="docs/full.pdf",
        collection="docs",
        title="full.pdf",
        file_ext=".pdf",
        sha256="full-sha",
        size_bytes=500,
        mtime_ns=1,
        track="track_b",
        status="indexed",
        status_message="",
        chunks=chunks,
        embeddings=[vec for _ in chunks],
    )

    loaded, total_tokens = await store.get_all_chunks_for_file(fid)
    assert len(loaded) == 5
    assert [c.page_start for c in loaded] == [1, 2, 3, 4, 5]
    assert total_tokens == 150
