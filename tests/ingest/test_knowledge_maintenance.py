"""Regression checks for safe, model-free Vault inspection."""

import os
from pathlib import Path

import pytest

from myrag.db.store import LocalStore
from myrag.ingest.knowledge_maintenance import KnowledgeMaintenance
from myrag.ingest.vault_sync import LocalFolderConnector, ScanDiagnostics, VaultSync
from tests.fakes import FakeEmbeddingAdapter


@pytest.mark.asyncio
async def test_inspect_diff_and_missing_root_does_not_delete_index(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    source = vault / "first.md"
    source.write_text("# First\nfixture", encoding="utf-8")
    store = LocalStore(tmp_path / "index" / "index.sqlite")
    await store.initialize()
    connector = LocalFolderConnector(vault)
    sync = VaultSync(connector=connector, store=store, embedder=FakeEmbeddingAdapter())
    assert (await sync.sync()).added == 1
    service = KnowledgeMaintenance(store=store, connector=connector)
    (vault / "new.md").write_text("new", encoding="utf-8")
    source.write_text("changed", encoding="utf-8")
    result = await service.inspect()
    assert result["added"] == ["new.md"]
    assert result["modified"] == ["first.md"]
    assert result["pending_changes"] == 2
    assert result["integrity"] == "unknown"
    assert await service.last_inspection() == result

    source.unlink()
    (vault / "new.md").unlink()
    vault.rmdir()
    failed = await service.inspect()
    assert not failed["scan_complete"]
    assert failed["pending_changes"] is None
    assert failed["deleted"] == []
    report = await sync.sync()
    assert not report.scan_complete
    assert report.deleted == 0
    assert len(await store.list_vault_files()) == 1
    assert not vault.exists()


@pytest.mark.asyncio
async def test_incomplete_scan_does_not_infer_deletion_or_call_embedding(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "first.md").write_text("original", encoding="utf-8")
    store = LocalStore(tmp_path / "index" / "index.sqlite")
    await store.initialize()
    connector = LocalFolderConnector(vault)
    embedder = FakeEmbeddingAdapter()
    sync = VaultSync(connector=connector, store=store, embedder=embedder)
    assert (await sync.sync()).added == 1
    calls = len(embedder.calls)

    class IncompleteConnector(LocalFolderConnector):
        def scan_snapshot(self):
            return [], ScanDiagnostics(complete=False, errors=["fixture denied"])

    incomplete = IncompleteConnector(vault)
    inspected = await KnowledgeMaintenance(store=store, connector=incomplete).inspect()
    assert inspected["pending_changes"] is None
    assert inspected["deleted"] == []
    report = await VaultSync(connector=incomplete, store=store, embedder=embedder).sync()
    assert not report.scan_complete
    assert report.deleted == 0
    assert len(await store.list_vault_files()) == 1
    assert len(embedder.calls) == calls


@pytest.mark.asyncio
async def test_root_replaced_during_scan_does_not_delete_index(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "first.md").write_text("original", encoding="utf-8")
    store = LocalStore(tmp_path / "index" / "index.sqlite")
    await store.initialize()
    connector = LocalFolderConnector(vault)
    embedder = FakeEmbeddingAdapter()
    sync = VaultSync(connector=connector, store=store, embedder=embedder)
    assert (await sync.sync()).added == 1
    calls = len(embedder.calls)
    original_walk = os.walk

    def replace_root(*args, **kwargs):
        vault.rename(tmp_path / "old-vault")
        vault.mkdir()
        return original_walk(*args, **kwargs)

    monkeypatch.setattr(os, "walk", replace_root)
    report = await sync.sync()
    assert not report.scan_complete
    assert report.deleted == 0
    assert len(await store.list_vault_files()) == 1
    assert len(embedder.calls) == calls


@pytest.mark.asyncio
async def test_read_bytes_rejects_prefix_sibling(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    sibling = tmp_path / "vault-other"
    sibling.mkdir()
    (sibling / "outside.txt").write_text("outside", encoding="utf-8")
    with pytest.raises(ValueError):
        LocalFolderConnector(vault).read_bytes("../vault-other/outside.txt")
