"""Tests for `LocalStore` file lifecycle, conflict tracking, memory CRUD, and Drive cursors."""

from pathlib import Path

import pytest

from myrag.db.store import LocalStore
from myrag.exceptions import InvalidInputError, NotFoundError
from myrag.utils.chunking import ChunkSpec
from tests.fakes import deterministic_vector


@pytest.mark.asyncio
async def test_store_lifecycle_conflicts_memories_and_gdrive_state(tmp_path: Path) -> None:
    store = LocalStore(tmp_path / "index" / "myrag.sqlite", embedding_dim=1024)
    await store.initialize()

    # Seed two conflicting files + tabular sheet on file A
    fid_old = await store.upsert_vault_file_with_chunks(
        rel_path="hr/leave_v1.md",
        collection="hr",
        title="leave_v1.md",
        file_ext=".md",
        sha256="sha-old",
        size_bytes=100,
        mtime_ns=1,
        track="track_c",
        status="indexed",
        status_message="",
        chunks=[
            ChunkSpec(
                chunk_index=0,
                content="Annual leave allowance is 12 days per year.",
                token_count=9,
                page_start=None,
                page_end=None,
                section_path="Policy",
                line_start=1,
                line_end=2,
            )
        ],
        embeddings=[deterministic_vector("annual leave 12 days")],
    )
    fid_new = await store.upsert_vault_file_with_chunks(
        rel_path="hr/leave_v2.md",
        collection="hr",
        title="leave_v2.md",
        file_ext=".md",
        sha256="sha-new",
        size_bytes=110,
        mtime_ns=2,
        track="track_c",
        status="indexed",
        status_message="",
        chunks=[
            ChunkSpec(
                chunk_index=0,
                content="Updated annual leave allowance is 15 days per year.",
                token_count=10,
                page_start=None,
                page_end=None,
                section_path="Policy",
                line_start=1,
                line_end=2,
            )
        ],
        embeddings=[deterministic_vector("annual leave 15 days")],
    )
    await store.replace_tabular_catalog_for_file(
        file_id=fid_old,
        rel_path="hr/leave_v1.md",
        collection="hr",
        title="leave_v1.md",
        sheets=[
            {
                "sheet_name": "OldSheet",
                "table_name": "tb_old_sheet",
                "row_count": 1,
                "data_start_row": 2,
                "banner": "",
                "columns": [{"sql_name": "days", "header": "Days", "data_type": "integer"}],
                "sample_rows": [],
            }
        ],
    )

    # Create pending conflict and resolve with keep_new_archive_old -> fid_old becomes archived
    conflict = await store.create_conflict(
        file_id_a=fid_new,
        file_id_b=fid_old,
        rel_path_a="hr/leave_v2.md",
        rel_path_b="hr/leave_v1.md",
        excerpt_a="Updated annual leave allowance is 15 days per year.",
        excerpt_b="Annual leave allowance is 12 days per year.",
        description="Leave days changed from 12 to 15.",
        s1_scores={"contradicts_claim": 0.89, "supersedes_by_date_or_authority": 0.91},
    )
    assert conflict["id"] in {c["id"] for c in await store.list_conflicts(status="pending")}
    pending_fids = await store.list_pending_conflict_file_ids()
    assert pending_fids == {fid_new, fid_old}

    resolved = await store.resolve_conflict(
        conflict["id"], action="keep_new_archive_old", note="Supersedes v1"
    )
    assert resolved["resolution_status"] == "resolved"
    assert await store.list_pending_conflict_file_ids() == set()

    # Archived file is excluded from hybrid_search and list_tabular_catalog
    hits = await store.hybrid_search("annual leave", deterministic_vector("annual leave"), top_k=10)
    assert [h.file_id for h in hits] == [fid_new]
    assert await store.list_tabular_catalog() == []

    with pytest.raises(InvalidInputError):
        await store.resolve_conflict(conflict["id"], action="bogus_action")

    # Memory CRUD
    mem = await store.create_memory(
        memory_key="currency_pref",
        content="Prefer USD amounts formatted with 2 decimals.",
        category="preference",
        embedding=[0.1, 0.2],
    )
    assert len(await store.list_memories(status="active")) == 1
    upd = await store.update_memory(mem["id"], content="Prefer VND integer amounts.")
    assert upd["content"] == "Prefer VND integer amounts."
    await store.deactivate_memory(mem["id"], status="forgotten")
    assert await store.list_memories(status="active") == []
    with pytest.raises(NotFoundError):
        await store.get_memory("missing-id")

    # GDrive state CRUD
    await store.upsert_gdrive_state(folder_id="fld_123", start_page_token="tok_42", files_synced=5)
    gs = await store.get_gdrive_state("fld_123")
    assert gs is not None
    assert gs["start_page_token"] == "tok_42"
    assert gs["files_synced"] == 5
