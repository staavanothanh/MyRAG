"""M5 mechanism and M6 copied-index rehearsal; never a live latency/reindex claim."""

import asyncio
import shutil
import sqlite3

import pytest

from myrag.ai.system_one import SystemOneJudge
from myrag.db.store import LocalStore
from myrag.db.tabular_store import TabularStore
from myrag.ingest.vault_sync import LocalFolderConnector, VaultSync
from tests.fakes import FakeEmbeddingAdapter, FakeSystemOneAdapter, deterministic_vector


@pytest.mark.asyncio
async def test_chot1_is_an_actual_adapter_call_not_a_zero_inference_gate():
    adapter = FakeSystemOneAdapter()
    decision = await SystemOneJudge(adapter).judge_input_gate(
        query="Find a value",
        recent_history=[],
        tabular_summary=[],
    )
    assert len(adapter.calls) == 1
    assert decision.action == "retrieve"
    assert decision.model == "fake/clef-flash"
    # No inference about live duration, cost, or p50/p95 from a fake adapter.


def backup_pair(store, tstore, destination):
    destination.mkdir()
    with sqlite3.connect(store.db_path) as source:
        with sqlite3.connect(destination / "myrag.sqlite") as target:
            source.backup(target)
    # TabularStore closes each connection before returning, so no live writer here.
    shutil.copy2(tstore.db_path, destination / "myrag.duckdb")


async def semantic_index_snapshot(store, tstore):
    snapshot = {}
    for sheet in await store.list_tabular_catalog():
        result = await tstore.query_readonly(
            f'SELECT * FROM "{sheet["table_name"]}" ORDER BY row_index',
        )
        snapshot[(sheet["rel_path"], sheet["sheet_name"])] = result.rows
    return snapshot


@pytest.mark.asyncio
async def test_backup_rebuild_and_rollback_on_copied_temp_index(workbook_pair, tmp_path):
    store, tstore, vault, _syncer = workbook_pair
    before = await semantic_index_snapshot(store, tstore)
    backup = tmp_path / "backup"
    await asyncio.to_thread(backup_pair, store, tstore, backup)
    copied_vault = tmp_path / "copied-vault"
    await asyncio.to_thread(shutil.copytree, vault, copied_vault)
    original_bytes = {p.name: p.read_bytes() for p in copied_vault.iterdir()}

    rebuilt = LocalStore(tmp_path / "rebuild" / "myrag.sqlite", embedding_dim=1024)
    await rebuilt.initialize()
    rebuilt_tabular = TabularStore(tmp_path / "rebuild" / "myrag.duckdb")
    report = await VaultSync(
        connector=LocalFolderConnector(copied_vault),
        store=rebuilt,
        embedder=FakeEmbeddingAdapter(),
        tabular_store=rebuilt_tabular,
        index_dir=tmp_path / "rebuild",
    ).sync()
    assert not report.errors
    assert await semantic_index_snapshot(rebuilt, rebuilt_tabular) == before

    # Restore the pair into a new isolated destination and reopen via public stores.
    restored_dir = tmp_path / "restored"
    await asyncio.to_thread(shutil.copytree, backup, restored_dir)
    restored = LocalStore(restored_dir / "myrag.sqlite", embedding_dim=1024)
    await restored.initialize()
    restored_tabular = TabularStore(restored_dir / "myrag.duckdb")
    assert await semantic_index_snapshot(restored, restored_tabular) == before
    assert {p.name: p.read_bytes() for p in copied_vault.iterdir()} == original_bytes


@pytest.mark.asyncio
async def test_snapshot_preserves_operational_data_but_full_restore_rewinds_new_chat(
    workbook_pair, tmp_path
):
    store, tstore, _vault, _syncer = workbook_pair
    session = await store.create_session("Keep this chat")
    await store.add_message(
        session["id"],
        "assistant",
        "Old answer",
        citations=[{"file_id": "fixture-file", "label": "Sheet 1"}],
    )
    memory = await store.create_memory(
        memory_key="keep-me",
        content="Operational memory survives search rebuild.",
        category="note",
        embedding=deterministic_vector("operational memory"),
    )
    before_messages = await store.list_messages(session["id"])
    before_memory = await store.list_memories(status="active")

    backup = tmp_path / "backup-operational"
    await asyncio.to_thread(backup_pair, store, tstore, backup)
    rebuilt_dir = tmp_path / "rebuilt-search-only"
    await asyncio.to_thread(shutil.copytree, backup, rebuilt_dir)
    rebuilt = LocalStore(rebuilt_dir / "myrag.sqlite", embedding_dim=1024)
    await rebuilt.initialize()

    assert await rebuilt.list_messages(session["id"]) == before_messages
    assert await rebuilt.list_memories(status="active") == before_memory
    assert any(row["id"] == memory["id"] for row in await rebuilt.list_memories(status="active"))

    # Counterexample: restoring the full SQLite backup after reopening writes rewinds chat.
    new_message = await store.add_message(session["id"], "user", "Written after backup")
    restored = LocalStore(backup / "myrag.sqlite", embedding_dim=1024)
    await restored.initialize()
    assert new_message["id"] in {m["id"] for m in await store.list_messages(session["id"])}
    assert new_message["id"] not in {m["id"] for m in await restored.list_messages(session["id"])}
