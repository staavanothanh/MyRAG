"""Cross-process writer lock tests using a temporary index directory only."""

import asyncio
import multiprocessing
from pathlib import Path
from typing import Any

import pytest

from myrag.db.store import LocalStore
from myrag.ingest.vault_sync import LocalFolderConnector, VaultSync
from myrag.ingest.writer_lock import IndexWriterBusyError, index_writer_lock, run_index_writer
from tests.fakes import FakeEmbeddingAdapter


def _hold_lock(path: str, ready: Any, release: Any) -> None:
    with index_writer_lock(Path(path)):
        ready.set()
        if not release.wait(10):
            raise RuntimeError("test timed out")


def test_lock_excludes_other_process_and_releases_on_exit(tmp_path: Path) -> None:
    ctx = multiprocessing.get_context("spawn")
    ready, release = ctx.Event(), ctx.Event()
    process = ctx.Process(target=_hold_lock, args=(str(tmp_path), ready, release))
    process.start()
    try:
        assert ready.wait(10)
        with pytest.raises(IndexWriterBusyError):
            with index_writer_lock(tmp_path):
                pass
    finally:
        release.set()
        process.join(10)
        if process.is_alive():
            process.terminate()
            process.join(5)
    assert process.exitcode == 0
    with index_writer_lock(tmp_path):
        pass


@pytest.mark.asyncio
async def test_sync_refuses_to_enter_while_another_writer_holds_lock(tmp_path: Path) -> None:
    store = LocalStore(tmp_path / "index" / "myrag.sqlite")
    await store.initialize()
    vault = tmp_path / "vault"
    vault.mkdir()
    sync = VaultSync(
        connector=LocalFolderConnector(vault), store=store, embedder=FakeEmbeddingAdapter()
    )
    with index_writer_lock(store.db_path.parent):
        with pytest.raises(IndexWriterBusyError):
            await sync.sync()
    assert (await sync.sync()).scan_complete


@pytest.mark.asyncio
async def test_repeated_cancellation_keeps_lock_until_worker_finishes(tmp_path: Path) -> None:
    entered, release = asyncio.Event(), asyncio.Event()

    async def operation() -> None:
        entered.set()
        await release.wait()

    caller = asyncio.create_task(run_index_writer(tmp_path, operation))
    await entered.wait()
    caller.cancel()
    await asyncio.sleep(0)
    caller.cancel()
    await asyncio.sleep(0)
    with pytest.raises(IndexWriterBusyError), index_writer_lock(tmp_path):
        pass
    release.set()
    with pytest.raises(asyncio.CancelledError):
        await caller
    with index_writer_lock(tmp_path):
        pass


def test_lock_released_after_process_crash(tmp_path: Path) -> None:
    ctx = multiprocessing.get_context("spawn")
    ready, release = ctx.Event(), ctx.Event()
    process = ctx.Process(target=_hold_lock, args=(str(tmp_path), ready, release))
    process.start()
    try:
        assert ready.wait(10)
    finally:
        process.terminate()
        process.join(10)
    assert not process.is_alive()
    with index_writer_lock(tmp_path):
        pass
