"""M5 mechanism and M6 copied-index rehearsal; never a live latency/reindex claim."""

import asyncio
import shutil
import sqlite3

import pytest

from myrag.ai.system_one import SystemOneJudge
from myrag.db.store import LocalStore
from myrag.db.tabular_store import TabularStore
from myrag.ingest.vault_sync import LocalFolderConnector, VaultSync
from tests.fakes import FakeEmbeddingAdapter, FakeSystemOneAdapter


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
