"""Tests for asynchronous `VaultSyncJobManager`, stale job recovery, and API endpoints."""

from __future__ import annotations

import asyncio
import sqlite3
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from loguru import logger

from myrag.ai.system_one import SystemOneJudge
from myrag.api.dependencies import AppContainer
from myrag.api.main import create_app
from myrag.config import MyRAGSettings
from myrag.db.store import LocalStore
from myrag.db.tabular_store import TabularStore
from myrag.ingest.gdrive_mirror import GoogleDriveMirror
from myrag.ingest.sync_jobs import VaultSyncJobManager
from myrag.ingest.vault_sync import LocalFolderConnector, SyncReport, VaultSync
from myrag.rag.chat_engine import UnifiedChatRAG
from myrag.rag.conflict_resolver import ConflictResolver
from myrag.rag.memory_manager import MemoryManager
from tests.fakes import FakeEmbeddingAdapter, FakeLLMAdapter, FakeSystemOneAdapter


class _GatedFakeVaultSync:
    def __init__(self, gate: asyncio.Event, *, fail: bool = False) -> None:
        self.gate = gate
        self.fail = fail
        self.calls = 0
        self.progress_reported = asyncio.Event()

    async def sync(self, *, on_progress: Any = None) -> SyncReport:
        self.calls += 1
        if on_progress is not None:
            on_progress(
                "indexing", "docs/manual.pdf", 1, 2, "Đang OCR/xử lý trang 3/10 — manual.pdf"
            )
        self.progress_reported.set()
        await asyncio.wait_for(self.gate.wait(), timeout=5.0)
        if self.fail:
            raise RuntimeError("Simulated sync failure")
        if on_progress is not None:
            on_progress("completed", "", 2, 2, "Hoàn tất đồng bộ kho")
        return SyncReport(added=2, updated=0, deleted=0, unchanged=0, skipped=0, duration_ms=42.0)


@pytest.mark.asyncio
async def test_sync_job_manager_runs_in_background_single_flight_and_tracks_progress(
    tmp_path: Path,
) -> None:
    settings_entered = asyncio.Event()
    release_settings = asyncio.Event()

    class DelayedSettingsStore(LocalStore):
        async def get_all_settings(self):
            settings_entered.set()
            await asyncio.wait_for(release_settings.wait(), timeout=5.0)
            return await super().get_all_settings()

    store = DelayedSettingsStore(tmp_path / "index" / "myrag.sqlite", embedding_dim=1024)
    await store.initialize()

    gate = asyncio.Event()
    fake_sync = _GatedFakeVaultSync(gate)
    manager = VaultSyncJobManager(store=store, vault_sync=fake_sync)  # type: ignore[arg-type]

    snap1 = await manager.start_sync()
    assert snap1.status == "running"
    assert snap1.job_id

    # Startup can be arbitrarily delayed by DB work; elapsed time does not prove progress.
    await asyncio.wait_for(settings_entered.wait(), timeout=5.0)
    before_progress = await manager.get_status()
    assert before_progress.status == "running"
    assert before_progress.current_file == ""
    assert fake_sync.calls == 0
    release_settings.set()
    await asyncio.wait_for(fake_sync.progress_reported.wait(), timeout=5.0)

    snap2 = await manager.start_sync()
    assert snap2.job_id == snap1.job_id  # single-flight dedup

    live = await manager.get_status()
    assert live.status == "running"
    assert live.current_file == "docs/manual.pdf"
    assert "3/10" in live.detail
    assert live.processed_files == 1
    assert live.total_files == 2

    gate.set()
    done = await asyncio.wait_for(manager.wait_for_current(), timeout=5.0)
    assert done.status == "completed"
    assert done.result is not None
    assert done.result["added"] == 2
    assert fake_sync.calls == 1

    persisted = await store.get_latest_async_job("vault_sync")
    assert persisted is not None
    assert persisted["id"] == snap1.job_id
    assert persisted["status"] == "completed"
    assert persisted["result"]["added"] == 2


@pytest.mark.asyncio
async def test_concurrent_starts_share_one_job_during_persistence(tmp_path: Path) -> None:
    store = LocalStore(tmp_path / "index" / "myrag.sqlite")
    await store.initialize()
    gate = asyncio.Event()
    fake_sync = _GatedFakeVaultSync(gate)
    manager = VaultSyncJobManager(store=store, vault_sync=fake_sync)  # type: ignore[arg-type]
    snapshots = await asyncio.gather(*(manager.start_sync() for _ in range(8)))
    assert len({snapshot.job_id for snapshot in snapshots}) == 1
    gate.set()
    result = await manager.wait_for_current()
    assert result.status == "completed"
    assert fake_sync.calls == 1


@pytest.mark.asyncio
async def test_incomplete_scan_cannot_be_reported_as_complete(tmp_path: Path) -> None:
    class IncompleteSync:
        async def sync(self, *, on_progress: Any = None) -> SyncReport:
            return SyncReport(scan_complete=False)

    store = LocalStore(tmp_path / "index" / "myrag.sqlite")
    await store.initialize()
    manager = VaultSyncJobManager(store=store, vault_sync=IncompleteSync())  # type: ignore[arg-type]
    await manager.start_sync()
    done = await manager.wait_for_current()
    assert done.status == "completed_with_errors"
    assert done.result is not None
    assert done.result["scan_complete"] is False
    assert done.result["outcome"] == "completed_with_errors"
    restored = await VaultSyncJobManager(
        store=store,
        vault_sync=IncompleteSync(),  # type: ignore[arg-type]
    ).get_status()
    assert restored.result == done.result


@pytest.mark.asyncio
async def test_sync_job_manager_records_failure_and_recovers_stale_jobs(tmp_path: Path) -> None:
    db_path = tmp_path / "index" / "myrag.sqlite"
    store = LocalStore(db_path, embedding_dim=1024)
    await store.initialize()

    # 1. Stale `running` row from a prior crashed server recovers on startup
    await store.upsert_async_job(
        job_id="stale-job-1",
        job_type="vault_sync",
        status="running",
        payload={"phase": "indexing"},
    )
    recovered = await store.mark_stale_running_jobs_failed("vault_sync")
    assert recovered == 1
    latest = await store.get_latest_async_job("vault_sync")
    assert latest is not None
    assert latest["status"] == "failed"
    assert "restart" in latest["error_message"].lower()

    # 2. Exception during background sync transitions cleanly to failed
    gate = asyncio.Event()
    gate.set()
    failing_sync = _GatedFakeVaultSync(gate, fail=True)
    manager = VaultSyncJobManager(store=store, vault_sync=failing_sync)  # type: ignore[arg-type]
    await manager.start_sync()
    done = await manager.wait_for_current()
    assert done.status == "failed"
    assert "Simulated sync failure" in done.error

    # Verify DB stores clean status
    conn = sqlite3.connect(str(db_path))
    try:
        row = conn.execute(
            "SELECT status, error_message FROM async_jobs WHERE id = ?", (done.job_id,)
        ).fetchone()
    finally:
        conn.close()
    assert row is not None
    assert row[0] == "failed"
    assert "Simulated sync failure" in row[1]


def test_vault_sync_async_api_endpoints(tmp_path: Path) -> None:
    vault_dir = tmp_path / "vault"
    index_dir = tmp_path / "index"
    (vault_dir / "notes").mkdir(parents=True, exist_ok=True)
    (vault_dir / "notes" / "alpha.md").write_text(
        "# Alpha\nAsync background vault sync indexes files reliably.\n",
        encoding="utf-8",
    )

    cfg = MyRAGSettings(
        LLM_API_KEY="fake-llm",
        DECISION_MODEL_API_KEY="fake-s1",
        EMBEDDING_MODEL_API_KEY="fake-emb",
        MYRAG_VAULT_DIR=vault_dir,
        MYRAG_INDEX_DIR=index_dir,
    )
    store = LocalStore(cfg.sqlite_path, embedding_dim=1024)
    tstore = TabularStore(cfg.duckdb_path)
    embedder = FakeEmbeddingAdapter()
    llm = FakeLLMAdapter()
    judge = SystemOneJudge(FakeSystemOneAdapter())
    vault_sync = VaultSync(
        connector=LocalFolderConnector(vault_dir),
        store=store,
        embedder=embedder,
        tabular_store=tstore,
        index_dir=index_dir,
    )
    mem_mgr = MemoryManager(
        store=store, embedder=embedder, judge=judge, llm=llm, vault_dir=vault_dir
    )
    conf_res = ConflictResolver(store=store, vault_sync=vault_sync, embedder=embedder, judge=judge)
    gdrive_mirror = GoogleDriveMirror(
        client=object(),  # type: ignore[arg-type]
        store=store,
        vault_sync=vault_sync,
        vault_dir=vault_dir,
    )
    sync_jobs = VaultSyncJobManager(store=store, vault_sync=vault_sync, conflict_resolver=conf_res)
    container = AppContainer(
        settings=cfg,
        store=store,
        tabular_store=tstore,
        embedder=embedder,
        llm=llm,
        judge=judge,
        vault_sync=vault_sync,
        memory_manager=mem_mgr,
        conflict_resolver=conf_res,
        gdrive_mirror=gdrive_mirror,
        chat_rag=UnifiedChatRAG(store=store, embedder=embedder, judge=judge, llm=llm),
        sync_jobs=sync_jobs,
    )

    with TestClient(create_app(container)) as client:
        assert client.get("/api/vault/inspect").json() is None
        inspection = client.post("/api/vault/inspect")
        assert inspection.status_code == 200
        assert inspection.json()["added"] == ["notes/alpha.md"]
        assert inspection.json()["compatibility"] == "unknown"
        assert not embedder.calls
        assert client.get("/api/vault/inspect").json() == inspection.json()
        idle = client.get("/api/vault/sync/status")
        assert idle.status_code == 200
        assert idle.json()["status"] == "idle"

        started = client.post("/api/vault/sync/start")
        assert started.status_code == 202
        body = started.json()
        assert body["job_id"]
        assert body["status"] in {"running", "completed"}

        final_body = body
        deadline = time.monotonic() + 5.0
        while final_body["status"] == "running" and time.monotonic() < deadline:
            time.sleep(0.05)
            polled = client.get("/api/vault/sync/status")
            assert polled.status_code == 200
            final_body = polled.json()

        assert final_body["status"] == "completed"
        assert final_body["result"]["added"] == 1

        tree = client.get("/api/vault/tree").json()
        assert tree["total_files"] == 1


@pytest.mark.asyncio
async def test_sync_job_manager_logs_warnings_for_file_errors_and_errors_for_job_failure(
    tmp_path: Path,
) -> None:
    store = LocalStore(tmp_path / "index" / "myrag.sqlite", embedding_dim=1024)
    await store.initialize()

    class _PartialErrorVaultSync:
        async def sync(self, *, on_progress: Any = None) -> SyncReport:
            return SyncReport(
                added=1,
                errors=["docs/bad.pdf: System One HTTP 413"],
                duration_ms=12.5,
            )

    class _CrashingVaultSync:
        async def sync(self, *, on_progress: Any = None) -> SyncReport:
            raise RuntimeError("Disk full")

    captured_warn: list[str] = []
    captured_err: list[str] = []
    warn_sink = logger.add(lambda m: captured_warn.append(str(m)), level="WARNING")
    err_sink = logger.add(lambda m: captured_err.append(str(m)), level="ERROR")
    try:
        mgr_warn = VaultSyncJobManager(
            store=store,
            vault_sync=_PartialErrorVaultSync(),  # type: ignore[arg-type]
        )
        snap_warn = await mgr_warn.start_sync()
        done_warn = await mgr_warn.wait_for_current()
        assert done_warn.status == "completed_with_errors"
        assert any(snap_warn.job_id in msg and "docs/bad.pdf" in msg for msg in captured_warn)
        persisted = await VaultSyncJobManager(
            store=store,
            vault_sync=_PartialErrorVaultSync(),  # type: ignore[arg-type]
        ).get_status()
        assert persisted.status == "completed_with_errors"
        assert persisted.result is not None

        mgr_err = VaultSyncJobManager(
            store=store,
            vault_sync=_CrashingVaultSync(),  # type: ignore[arg-type]
        )
        snap_err = await mgr_err.start_sync()
        done_err = await mgr_err.wait_for_current()
        assert done_err.status == "failed"
        assert any(snap_err.job_id in msg and "Disk full" in msg for msg in captured_err)
    finally:
        logger.remove(warn_sink)
        logger.remove(err_sink)
