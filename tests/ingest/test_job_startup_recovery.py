"""Cross-process regression for startup recovery of live sync jobs."""

from __future__ import annotations

import asyncio
import multiprocessing
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from myrag.api.main import create_app
from myrag.api.routers.vault import sync_vault
from myrag.db.store import LocalStore
from myrag.exceptions import MyRAGError
from myrag.ingest.sync_jobs import VaultSyncJobManager
from myrag.ingest.vault_sync import SyncReport


def _claim_competitor(
    db_path: str, ready: Any, go: Any, result: Any, name: str, key: str | None = None
) -> None:
    async def run() -> None:
        store = LocalStore(Path(db_path))
        ready.put(name)
        if not await asyncio.to_thread(go.wait, 15):
            raise RuntimeError("fixture timeout")
        if key is None:
            claimed = await store.claim_vault_sync_job(name, {})
        else:
            claimed = await store.claim_vault_sync_request(
                job_id=name,
                payload={"operation": "vault_sync"},
                idempotency_key=key,
            )
        result.put((name, claimed))

    asyncio.run(run())


@pytest.mark.asyncio
async def test_claim_is_atomic_across_processes_and_survives_restart(tmp_path: Path) -> None:
    db_path = tmp_path / "index" / "myrag.sqlite"
    store = LocalStore(db_path)
    await store.initialize()
    ctx = multiprocessing.get_context("spawn")
    ready, result, go = ctx.Queue(), ctx.Queue(), ctx.Event()
    workers = [
        ctx.Process(target=_claim_competitor, args=(str(db_path), ready, go, result, str(i)))
        for i in range(2)
    ]
    for worker in workers:
        worker.start()
    try:
        await asyncio.to_thread(ready.get, True, 15)
        await asyncio.to_thread(ready.get, True, 15)
        go.set()
        outcomes = [await asyncio.to_thread(result.get, True, 15) for _ in workers]
        assert sorted(won for _, won in outcomes) == [False, True]
        for worker in workers:
            await asyncio.to_thread(worker.join, 15)
            assert worker.exitcode == 0
        restarted = LocalStore(db_path)
        await restarted.initialize()
        assert not await restarted.claim_vault_sync_job("retry", {})
    finally:
        go.set()
        for worker in workers:
            if worker.is_alive():
                worker.terminate()
                worker.join(5)
        ready.close()
        result.close()


@pytest.mark.asyncio
async def test_keyed_claim_replays_same_payload_and_rejects_conflict(tmp_path: Path) -> None:
    store = LocalStore(tmp_path / "index" / "myrag.sqlite")
    await store.initialize()
    first = await store.claim_vault_sync_request(
        job_id="first", payload={"operation": "vault_sync"}, idempotency_key="key-1"
    )
    assert first["claimed"] is True
    replay = await store.claim_vault_sync_request(
        job_id="second", payload={"operation": "vault_sync"}, idempotency_key="key-1"
    )
    assert replay["replay"] is True
    assert replay["conflict"] is False
    assert replay["job_id"] == "first"
    assert await store.update_claimed_vault_job(
        job_id="first",
        status="completed",
        payload={"phase": "completed"},
        result={"added": 1},
    )
    restarted = LocalStore(tmp_path / "index" / "myrag.sqlite")
    await restarted.initialize()
    durable_replay = await restarted.claim_vault_sync_request(
        job_id="after-restart", payload={"operation": "vault_sync"}, idempotency_key="key-1"
    )
    assert durable_replay["replay"] is True
    assert durable_replay["status"] == "completed"
    assert durable_replay["result"] == {"added": 1}
    conflict = await store.claim_vault_sync_request(
        job_id="third", payload={"operation": "other"}, idempotency_key="key-1"
    )
    assert conflict["replay"] is True
    assert conflict["conflict"] is True
    assert await store.get_async_job("first") is not None


@pytest.mark.asyncio
async def test_keyed_claim_is_single_winner_across_processes(tmp_path: Path) -> None:
    db_path = tmp_path / "index" / "myrag.sqlite"
    store = LocalStore(db_path)
    await store.initialize()
    ctx = multiprocessing.get_context("spawn")
    ready, result, go = ctx.Queue(), ctx.Queue(), ctx.Event()
    workers = [
        ctx.Process(
            target=_claim_competitor,
            args=(str(db_path), ready, go, result, str(i), "shared-key"),
        )
        for i in range(2)
    ]
    for worker in workers:
        worker.start()
    try:
        await asyncio.to_thread(ready.get, True, 15)
        await asyncio.to_thread(ready.get, True, 15)
        go.set()
        outcomes = [await asyncio.to_thread(result.get, True, 15) for _ in workers]
        assert sum(bool(item[1]["claimed"]) for item in outcomes) == 1
        assert sum(bool(item[1]["replay"]) for item in outcomes) == 1
        for worker in workers:
            await asyncio.to_thread(worker.join, 15)
            assert worker.exitcode == 0
    finally:
        go.set()
        for worker in workers:
            if worker.is_alive():
                worker.terminate()
                worker.join(5)
        ready.close()
        result.close()


@pytest.mark.asyncio
async def test_finished_job_cannot_be_resurrected_by_stale_progress(tmp_path: Path) -> None:
    store = LocalStore(tmp_path / "index" / "myrag.sqlite")
    await store.initialize()
    assert await store.claim_vault_sync_job("first", {})
    assert await store.update_claimed_vault_job(job_id="first", status="completed", payload={})
    assert await store.claim_vault_sync_job("second", {})
    assert not await store.update_claimed_vault_job(job_id="first", status="running", payload={})
    assert not await store.claim_vault_sync_job("third", {})


def _run_live_job(db_path: str, ready: Any, release: Any) -> None:
    class GatedSync:
        async def sync(self, *, on_progress: Any = None) -> SyncReport:
            ready.set()
            if not await asyncio.to_thread(release.wait, 15):
                raise RuntimeError("fixture timeout")
            return SyncReport()

    async def run() -> None:
        store = LocalStore(Path(db_path))
        await store.initialize()
        manager = VaultSyncJobManager(store=store, vault_sync=GatedSync())  # type: ignore[arg-type]
        await manager.start_sync()
        await manager.wait_for_current()

    asyncio.run(run())


@pytest.mark.asyncio
async def test_startup_does_not_fail_job_owned_by_another_process(tmp_path: Path) -> None:
    db_path = tmp_path / "index" / "myrag.sqlite"
    context = multiprocessing.get_context("spawn")
    ready, release = context.Event(), context.Event()
    process = context.Process(target=_run_live_job, args=(str(db_path), ready, release))
    process.start()
    try:
        assert await asyncio.to_thread(ready.wait, 15)
        store = LocalStore(db_path)
        settings = SimpleNamespace(
            cors_origins="",
            myrag_cf_access_team_domain="",
            myrag_cf_access_aud="",
            cf_allowed_emails_list=[],
        )
        container = SimpleNamespace(store=store, settings=settings, sync_jobs=None)
        app = create_app(container)  # type: ignore[arg-type]
        async with app.router.lifespan_context(app):
            row = await store.get_latest_async_job("vault_sync")
            assert row is not None
            assert row["status"] == "running"
        release.set()
        await asyncio.to_thread(process.join, 15)
        assert process.exitcode == 0
        row = await store.get_latest_async_job("vault_sync")
        assert row is not None and row["status"] == "completed"
    finally:
        release.set()
        if process.is_alive():
            process.terminate()
            process.join(5)


@pytest.mark.asyncio
async def test_sync_route_does_not_retry_foreign_running_job(tmp_path: Path) -> None:
    db_path = tmp_path / "index" / "myrag.sqlite"
    context = multiprocessing.get_context("spawn")
    ready, release = context.Event(), context.Event()
    process = context.Process(target=_run_live_job, args=(str(db_path), ready, release))
    process.start()

    class CountingSync:
        calls = 0

        async def sync(self, *, on_progress: Any = None) -> SyncReport:
            self.calls += 1
            return SyncReport()

    try:
        assert await asyncio.to_thread(ready.wait, 15)
        store = LocalStore(db_path)
        await store.initialize()
        fake = CountingSync()
        manager = VaultSyncJobManager(store=store, vault_sync=fake)  # type: ignore[arg-type]
        container = SimpleNamespace(sync_jobs=manager, store=store, vault_sync=fake)
        with pytest.raises(MyRAGError) as exc:
            await sync_vault(container)  # type: ignore[arg-type]
        assert exc.value.status_code == 409
        assert fake.calls == 0
        with pytest.raises(MyRAGError) as start_exc:
            await manager.start_sync()
        assert start_exc.value.error_code == "sync_outcome_unknown"
        assert fake.calls == 0
    finally:
        release.set()
        await asyncio.to_thread(process.join, 15)
        if process.is_alive():
            process.terminate()
            process.join(5)
    assert process.exitcode == 0


@pytest.mark.asyncio
async def test_startup_preserves_unknown_after_process_crash(tmp_path: Path) -> None:
    db_path = tmp_path / "index" / "myrag.sqlite"
    context = multiprocessing.get_context("spawn")
    ready, release = context.Event(), context.Event()
    process = context.Process(target=_run_live_job, args=(str(db_path), ready, release))
    process.start()
    try:
        assert await asyncio.to_thread(ready.wait, 15)
        process.terminate()
        await asyncio.to_thread(process.join, 10)
        assert process.exitcode is not None and process.exitcode != 0
        store = LocalStore(db_path)
        settings = SimpleNamespace(
            cors_origins="",
            myrag_cf_access_team_domain="",
            myrag_cf_access_aud="",
            cf_allowed_emails_list=[],
        )
        app = create_app(SimpleNamespace(store=store, settings=settings, sync_jobs=None))  # type: ignore[arg-type]
        async with app.router.lifespan_context(app):
            row = await store.get_latest_async_job("vault_sync")
            assert row is not None and row["status"] == "running"

            class MustNotRun:
                async def sync(self, *, on_progress: Any = None) -> SyncReport:
                    raise AssertionError("unknown work must not be retried")

            fake = MustNotRun()
            manager = VaultSyncJobManager(store=store, vault_sync=fake)  # type: ignore[arg-type]
            container = SimpleNamespace(sync_jobs=manager, store=store, vault_sync=fake)
            with pytest.raises(MyRAGError) as exc:
                await sync_vault(container)  # type: ignore[arg-type]
            assert exc.value.error_code == "sync_outcome_unknown"
            with pytest.raises(MyRAGError) as start_exc:
                await manager.start_sync()
            assert start_exc.value.error_code == "sync_outcome_unknown"
    finally:
        if process.is_alive():
            process.terminate()
            process.join(5)
