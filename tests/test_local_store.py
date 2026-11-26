"""Tests for LocalStore SQLite WAL, FTS5 Vietnamese/CJK recall, sqlite-vec, and encryption."""

from pathlib import Path

import pytest

from myrag.db.store import LocalStore
from myrag.utils.chunking import ChunkSpec
from myrag.utils.encryption import decrypt_value, encrypt_value
from myrag.utils.text_utils import clean_thinking_content, norm_unicode_for_fts
from tests.fakes import deterministic_vector


def test_encryption_and_thinking_cleanup_roundtrip() -> None:
    secret = "sk-or-v1-test-placeholder-value"
    key = "unit-test-passphrase-123"
    token = encrypt_value(secret, encryption_key=key)
    assert token.startswith("pbkdf2v1:")
    assert secret not in token
    assert decrypt_value(token, encryption_key=key) == secret
    assert encrypt_value(token, encryption_key=key) == token

    assert clean_thinking_content("<think>hidden steps</think>\nFinal answer") == "Final answer"
    assert clean_thinking_content("reasoning</think>Actual reply") == "Actual reply"


def test_norm_unicode_for_fts_handles_vietnamese_d_stroke() -> None:
    assert norm_unicode_for_fts("Điều kiện kiểm tra ĐẶC BIỆT") == "dieu kien kiem tra dac biet"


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
