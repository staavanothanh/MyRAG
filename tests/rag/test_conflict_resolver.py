"""Tests for `ConflictResolver` (Tier 1 diff, Tier 2 semantic conflict scan, resolutions)."""

import asyncio
import sqlite3
from pathlib import Path

import pytest

from myrag.ai.system_one import SystemOneJudge
from myrag.db.store import LocalStore
from myrag.exceptions import MyRAGError
from myrag.ingest.vault_sync import LocalFolderConnector, SyncReport, VaultSync
from myrag.ingest.writer_lock import IndexWriterBusyError
from myrag.rag.conflict_resolver import ConflictResolver
from tests.fakes import FakeEmbeddingAdapter, FakeSystemOneAdapter, deterministic_vector


@pytest.mark.asyncio
async def test_conflict_resolver_tier1_tier2_and_all_actions(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    (vault / "hr").mkdir(parents=True)
    f_v1 = vault / "hr" / "policy_v1.md"
    f_v1.write_text("# Leave\nEmployees receive 12 days paid leave annually.\n", encoding="utf-8")

    store = LocalStore(tmp_path / "index" / "myrag.sqlite", embedding_dim=1024)
    await store.initialize()
    embedder = FakeEmbeddingAdapter()
    syncer = VaultSync(connector=LocalFolderConnector(vault), store=store, embedder=embedder)
    await syncer.sync()

    # Add conflicting v2 file to vault -> Tier 1 detects pending version pair (<100ms)
    f_v2 = vault / "hr" / "policy_v2.md"
    f_v2.write_text("# Leave\nEmployees receive 15 days paid leave annually.\n", encoding="utf-8")

    def conflict_scorer(state, questions):
        if "contradicts_claim" in questions:
            return {"contradicts_claim": 0.91, "supersedes_by_date_or_authority": 0.87}
        return {}

    resolver = ConflictResolver(
        store=store,
        vault_sync=syncer,
        embedder=embedder,
        judge=SystemOneJudge(FakeSystemOneAdapter(conflict_scorer)),
    )

    diff = await resolver.preview_pending_diff()
    assert diff.added == ["hr/policy_v2.md"]
    assert len(diff.version_pairs) == 1

    # Tier 2 detects semantic conflict and records pending conflict
    report = await resolver.run_docs_update()
    assert report.sync.added == 1
    assert len(report.new_conflicts) == 1
    assert report.total_pending_conflicts == 1
    c_id = report.new_conflicts[0]["id"]

    # Before resolution, both files are pending conflict -> hybrid_search returns both
    hits_before = await store.hybrid_search(
        "paid leave days", deterministic_vector("paid leave"), collections=["hr"], top_k=10
    )
    assert len(hits_before) == 2

    # Action 1: keep_both_parallel keeps both active with effective note
    res_parallel = await resolver.resolve(
        c_id, action="keep_both_parallel", note="v1 applies until 2025, v2 from 2026"
    )
    assert res_parallel["resolution_action"] == "keep_both_parallel"
    hits_par = await store.hybrid_search(
        "paid leave", deterministic_vector("paid leave"), collections=["hr"], top_k=10
    )
    assert len(hits_par) == 2

    # Action 2: keep_new_archive_old hides older v1 from search without touching disk file
    c2 = await store.create_conflict(
        file_id_a=report.new_conflicts[0]["file_id_a"],
        file_id_b=report.new_conflicts[0]["file_id_b"],
        rel_path_a="hr/policy_v2.md",
        rel_path_b="hr/policy_v1.md",
        excerpt_a="15 days",
        excerpt_b="12 days",
        description="Re-check conflict",
    )
    await resolver.resolve(c2["id"], action="keep_new_archive_old")
    hits_arch = await store.hybrid_search(
        "paid leave", deterministic_vector("paid leave"), collections=["hr"], top_k=10
    )
    assert [h.title for h in hits_arch] == ["policy_v2.md"]
    assert f_v1.exists()  # Never deletes user file from local Vault!


@pytest.mark.asyncio
async def test_sync_before_conflict_scan_keeps_revision_after_store_restart(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "first.md").write_text("# Policy\nThe allowance is twelve days.", encoding="utf-8")
    db = tmp_path / "index.sqlite"
    store = LocalStore(db, embedding_dim=1024)
    await store.initialize()
    embedder = FakeEmbeddingAdapter()
    sync = VaultSync(connector=LocalFolderConnector(vault), store=store, embedder=embedder)
    await sync.sync()
    (vault / "second.md").write_text("# Policy\nThe allowance is fifteen days.", encoding="utf-8")
    await sync.sync()

    restarted_store = LocalStore(db, embedding_dim=1024)
    await restarted_store.initialize()
    sync = VaultSync(
        connector=LocalFolderConnector(vault), store=restarted_store, embedder=embedder
    )
    judge = SystemOneJudge(
        FakeSystemOneAdapter(
            lambda state, questions: {
                "contradicts_claim": 0.9,
                "supersedes_by_date_or_authority": 0.0,
            }
        )
    )
    resolver = ConflictResolver(
        store=restarted_store, vault_sync=sync, embedder=embedder, judge=judge
    )
    report = await resolver.run_docs_update()
    assert report.sync.unchanged == 2
    assert len(report.new_conflicts) == 1
    assert await restarted_store.pending_conflict_revisions() == []


@pytest.mark.asyncio
async def test_retry_after_conflict_created_before_ack(tmp_path: Path, monkeypatch) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "a.md").write_text("# Policy\nTwelve days.", encoding="utf-8")
    (vault / "b.md").write_text("# Policy\nFifteen days.", encoding="utf-8")
    db = tmp_path / "index.sqlite"
    store = LocalStore(db, embedding_dim=1024)
    await store.initialize()
    embedder = FakeEmbeddingAdapter()
    sync = VaultSync(connector=LocalFolderConnector(vault), store=store, embedder=embedder)
    judge = SystemOneJudge(
        FakeSystemOneAdapter(
            lambda state, questions: {
                "contradicts_claim": 0.9,
                "supersedes_by_date_or_authority": 0.0,
            }
        )
    )
    resolver = ConflictResolver(store=store, vault_sync=sync, embedder=embedder, judge=judge)

    async def crash(*args):
        raise RuntimeError("simulated crash before ack")

    monkeypatch.setattr(store, "ack_conflict_revision", crash)
    with pytest.raises(RuntimeError, match="simulated crash"):
        await resolver.run_docs_update()
    assert len(await store.list_conflicts()) == 1
    assert len(await store.pending_conflict_revisions()) == 2
    restarted = LocalStore(db, embedding_dim=1024)
    await restarted.initialize()
    retry = ConflictResolver(
        store=restarted,
        vault_sync=VaultSync(
            connector=LocalFolderConnector(vault), store=restarted, embedder=embedder
        ),
        embedder=embedder,
        judge=judge,
    )
    await retry.run_docs_update()
    assert len(await restarted.list_conflicts()) == 1
    assert await restarted.pending_conflict_revisions() == []


@pytest.mark.asyncio
async def test_pending_conflict_creation_is_serialized_across_store_instances(
    tmp_path: Path,
) -> None:
    db = tmp_path / "index.sqlite"
    first = LocalStore(db, embedding_dim=1024)
    await first.initialize()
    second = LocalStore(db, embedding_dim=1024)
    await second.initialize()
    args = dict(
        file_id_a="a",
        file_id_b="b",
        rel_path_a="a.md",
        rel_path_b="b.md",
        excerpt_a="a",
        excerpt_b="b",
        description="conflict",
    )
    results = await asyncio.gather(
        *((first if i % 2 else second).create_conflict(**args) for i in range(20))
    )
    assert len({item["id"] for item in results}) == 1
    assert len(await first.list_conflicts(status="pending")) == 1


@pytest.mark.asyncio
async def test_backfill_existing_index_once_across_restarts(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "legacy.md").write_text("legacy content", encoding="utf-8")
    db = tmp_path / "index.sqlite"
    store = LocalStore(db, embedding_dim=1024)
    await store.initialize()
    sync = VaultSync(
        connector=LocalFolderConnector(vault), store=store, embedder=FakeEmbeddingAdapter()
    )
    await sync.sync()
    # Simulate the upgrade from a database that had indexed files before this migration.
    with sqlite3.connect(db) as conn:
        conn.execute("DELETE FROM conflict_revision_queue")
        conn.execute(
            "DELETE FROM schema_migrations WHERE version = ?", ("007_backfill_conflict_revisions",)
        )
    restarted = LocalStore(db, embedding_dim=1024)
    await restarted.initialize()
    pending = await restarted.pending_conflict_revisions()
    assert len(pending) == 1
    await restarted.ack_conflict_revision(
        str(pending[0]["id"]), str(pending[0]["sha256"]), int(pending[0]["queue_revision"])
    )
    await LocalStore(db, embedding_dim=1024).initialize()
    assert await restarted.pending_conflict_revisions() == []


@pytest.mark.asyncio
async def test_old_ack_cannot_remove_new_revision(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    doc = vault / "a.md"
    doc.write_text("first revision", encoding="utf-8")
    store = LocalStore(tmp_path / "index.sqlite", embedding_dim=1024)
    await store.initialize()
    sync = VaultSync(
        connector=LocalFolderConnector(vault), store=store, embedder=FakeEmbeddingAdapter()
    )
    await sync.sync()
    old = (await store.pending_conflict_revisions())[0]
    doc.write_text("second revision", encoding="utf-8")
    await sync.sync()
    await store.ack_conflict_revision(str(old["id"]), str(old["sha256"]), old["queue_revision"])
    pending = await store.pending_conflict_revisions()
    assert len(pending) == 1
    assert pending[0]["sha256"] != old["sha256"]


@pytest.mark.asyncio
async def test_conflict_resolution_retry_is_idempotent_and_rejects_changed_decision(
    tmp_path: Path,
) -> None:
    store = LocalStore(tmp_path / "index.sqlite")
    await store.initialize()
    conflict = await store.create_conflict(
        file_id_a="a",
        file_id_b="b",
        rel_path_a="a",
        rel_path_b="b",
        excerpt_a="a",
        excerpt_b="b",
        description="conflict",
    )
    first = await store.resolve_conflict(
        conflict["id"], action="keep_both_parallel", note="approved"
    )
    retry = await store.resolve_conflict(
        conflict["id"], action="keep_both_parallel", note="approved"
    )
    assert retry == first
    with pytest.raises(MyRAGError) as error:
        await store.resolve_conflict(conflict["id"], action="keep_old_ignore_new")
    assert error.value.status_code == 409
    assert (await store.list_conflicts())[0] == first


@pytest.mark.asyncio
async def test_conflicting_resolutions_from_two_stores_have_one_winner(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "a.md").write_text("one", encoding="utf-8")
    (vault / "b.md").write_text("two", encoding="utf-8")
    first = LocalStore(tmp_path / "index" / "db.sqlite")
    await first.initialize()
    sync = VaultSync(
        connector=LocalFolderConnector(vault), store=first, embedder=FakeEmbeddingAdapter()
    )
    await sync.sync()
    files = await first.list_vault_files()
    conflict = await first.create_conflict(
        file_id_a=files[0]["id"],
        file_id_b=files[1]["id"],
        rel_path_a="a.md",
        rel_path_b="b.md",
        excerpt_a="a",
        excerpt_b="b",
        description="conflict",
    )
    second = LocalStore(first.db_path)
    await second.initialize()
    results = await asyncio.gather(
        first.resolve_conflict(conflict["id"], action="keep_new_archive_old"),
        second.resolve_conflict(conflict["id"], action="keep_old_ignore_new"),
        return_exceptions=True,
    )
    winners = [result for result in results if isinstance(result, dict)]
    errors = [result for result in results if isinstance(result, MyRAGError)]
    assert len(winners) == len(errors) == 1
    assert errors[0].status_code == 409
    files_after = {row["id"]: row for row in await first.list_vault_files()}
    if winners[0]["resolution_action"] == "keep_new_archive_old":
        assert files_after[files[1]["id"]]["lifecycle_status"] == "archived"
    else:
        assert files_after[files[0]["id"]]["lifecycle_status"] == "ignored"


@pytest.mark.asyncio
async def test_incomplete_sync_does_not_ack_pending_conflict_revisions(
    tmp_path: Path, monkeypatch
) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "a.md").write_text("content", encoding="utf-8")
    store = LocalStore(tmp_path / "index" / "index.sqlite", embedding_dim=1024)
    await store.initialize()
    embedder = FakeEmbeddingAdapter()
    sync = VaultSync(connector=LocalFolderConnector(vault), store=store, embedder=embedder)
    await sync.sync()
    before = await store.pending_conflict_revisions()
    assert len(before) == 1

    async def incomplete(*, on_progress=None):
        return SyncReport(scan_complete=False, errors=["incomplete"])

    monkeypatch.setattr(sync, "_sync_locked", incomplete)
    resolver = ConflictResolver(
        store=store,
        vault_sync=sync,
        embedder=embedder,
        judge=SystemOneJudge(FakeSystemOneAdapter(lambda state, questions: {})),
    )
    report = await resolver.run_docs_update()
    assert not report.sync.scan_complete
    assert await store.pending_conflict_revisions() == before


@pytest.mark.asyncio
async def test_docs_update_holds_lock_during_conflict_scan(tmp_path: Path, monkeypatch) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "a.md").write_text("content", encoding="utf-8")
    store = LocalStore(tmp_path / "index" / "index.sqlite", embedding_dim=1024)
    await store.initialize()
    embedder = FakeEmbeddingAdapter()
    sync = VaultSync(connector=LocalFolderConnector(vault), store=store, embedder=embedder)
    resolver = ConflictResolver(
        store=store,
        vault_sync=sync,
        embedder=embedder,
        judge=SystemOneJudge(FakeSystemOneAdapter(lambda state, questions: {})),
    )
    entered, release = asyncio.Event(), asyncio.Event()
    original = store.pending_conflict_revisions

    async def gated():
        entered.set()
        await release.wait()
        return await original()

    monkeypatch.setattr(store, "pending_conflict_revisions", gated)
    task = asyncio.create_task(resolver.run_docs_update())
    try:
        await entered.wait()
        with pytest.raises(IndexWriterBusyError):
            await sync.sync()
    finally:
        release.set()
        await task


@pytest.mark.asyncio
async def test_failed_conflict_check_keeps_revision_for_retry(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "a.md").write_text("# Policy\nTwelve days.", encoding="utf-8")
    (vault / "b.md").write_text("# Policy\nFifteen days.", encoding="utf-8")
    store = LocalStore(tmp_path / "index.sqlite", embedding_dim=1024)
    await store.initialize()
    embedder = FakeEmbeddingAdapter()
    sync = VaultSync(connector=LocalFolderConnector(vault), store=store, embedder=embedder)

    def fail(state, questions):
        raise RuntimeError("judge unavailable")

    resolver = ConflictResolver(
        store=store,
        vault_sync=sync,
        embedder=embedder,
        judge=SystemOneJudge(FakeSystemOneAdapter(fail)),
    )
    with pytest.raises(RuntimeError, match="judge unavailable"):
        await resolver.run_docs_update()
    assert len(await store.pending_conflict_revisions()) == 2

    resolver.judge = SystemOneJudge(
        FakeSystemOneAdapter(
            lambda state, questions: {
                "contradicts_claim": 0.9,
                "supersedes_by_date_or_authority": 0.0,
            }
        )
    )
    result = await resolver.run_docs_update()
    assert len(result.new_conflicts) == 1
    assert await store.pending_conflict_revisions() == []
