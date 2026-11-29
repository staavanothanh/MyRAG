"""Single-flight background VaultSync job runner backed by SQLite `async_jobs`."""

from __future__ import annotations

import asyncio
import time
import uuid
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from loguru import logger

from myrag.db.store import LocalStore
from myrag.exceptions import MyRAGError
from myrag.ingest.vault_sync import SyncReport, VaultSync

if TYPE_CHECKING:
    from myrag.rag.conflict_resolver import ConflictResolver


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _report_to_dict(report: SyncReport) -> dict[str, Any]:
    return {
        "added": report.added,
        "updated": report.updated,
        "deleted": report.deleted,
        "unchanged": report.unchanged,
        "skipped": report.skipped,
        "errors": list(report.errors),
        "duration_ms": round(report.duration_ms, 2),
        "scan_complete": report.scan_complete,
        "outcome": "completed_with_errors"
        if report.errors or not report.scan_complete
        else "completed",
    }


@dataclass(slots=True)
class SyncJobSnapshot:
    """Live or persisted snapshot of an asynchronous VaultSync job."""

    job_id: str
    status: str  # "idle" | "running" | "completed" | "failed"
    phase: str = ""
    current_file: str = ""
    processed_files: int = 0
    total_files: int = 0
    detail: str = ""
    result: dict[str, Any] | None = None
    error: str = ""
    started_at: str = ""
    updated_at: str = ""


class VaultSyncJobManager:
    """Runs vault synchronization in the background with single-flight deduplication."""

    _JOB_TYPE = "vault_sync"

    def __init__(
        self,
        *,
        store: LocalStore,
        vault_sync: VaultSync,
        conflict_resolver: ConflictResolver | None = None,
    ) -> None:
        self.store = store
        self.vault_sync = vault_sync
        self.conflict_resolver = conflict_resolver
        self._active_task: asyncio.Task[SyncJobSnapshot] | None = None
        self._snapshot: SyncJobSnapshot | None = None
        self._start_lock = asyncio.Lock()

    def _copy_snapshot(self) -> SyncJobSnapshot | None:
        snap = self._snapshot
        if snap is None:
            return None
        return SyncJobSnapshot(
            job_id=snap.job_id,
            status=snap.status,
            phase=snap.phase,
            current_file=snap.current_file,
            processed_files=snap.processed_files,
            total_files=snap.total_files,
            detail=snap.detail,
            result=dict(snap.result) if snap.result is not None else None,
            error=snap.error,
            started_at=snap.started_at,
            updated_at=snap.updated_at,
        )

    @staticmethod
    def _from_row(row: dict[str, Any]) -> SyncJobSnapshot:
        payload = row.get("payload") or {}
        res_raw = row.get("result") or {}
        status = str(row.get("status", "idle"))
        return SyncJobSnapshot(
            job_id=str(row.get("id", "")),
            status=status,
            phase=str(payload.get("phase", "")),
            current_file=str(payload.get("current_file", "")),
            processed_files=int(payload.get("processed_files", 0)),
            total_files=int(payload.get("total_files", 0)),
            detail=str(payload.get("detail", "")),
            result=res_raw
            if (status in {"completed", "completed_with_errors"} and res_raw)
            else None,
            error=str(row.get("error_message", "")),
            started_at=str(row.get("created_at", "")),
            updated_at=str(row.get("updated_at", "")),
        )

    async def start_sync(
        self,
        *,
        idempotency_key: str | None = None,
        request_payload: dict[str, Any] | None = None,
    ) -> SyncJobSnapshot:
        """Start a sync or replay a durable keyed request without unsafe takeover."""
        async with self._start_lock:
            return await self._start_sync_locked(
                idempotency_key=idempotency_key, request_payload=request_payload
            )

    async def _start_sync_locked(
        self, *, idempotency_key: str | None, request_payload: dict[str, Any] | None
    ) -> SyncJobSnapshot:
        if idempotency_key is None and (
            self._active_task is not None
            and not self._active_task.done()
            and self._snapshot is not None
        ):
            snap = self._copy_snapshot()
            assert snap is not None
            return snap

        job_id = str(uuid.uuid4())
        now = _utc_now_iso()
        claim_payload = {"operation": "vault_sync", **(request_payload or {})}
        claim = await self.store.claim_vault_sync_request(
            job_id=job_id,
            payload=claim_payload,
            idempotency_key=idempotency_key,
        )
        if claim["conflict"]:
            raise MyRAGError(
                "Idempotency-Key đã được dùng với nội dung yêu cầu khác.",
                status_code=409,
                error_code="idempotency_key_reused",
            )
        if claim["replay"]:
            replay_job_id = str(claim["job_id"])
            if (
                self._active_task is not None
                and not self._active_task.done()
                and self._snapshot is not None
                and self._snapshot.job_id == replay_job_id
            ):
                snap = self._copy_snapshot()
                assert snap is not None
                return snap
            row = await self.store.get_async_job(replay_job_id)
            if row is None or str(row.get("job_type")) != self._JOB_TYPE:
                raise MyRAGError(
                    "Không thể xác định kết quả đồng bộ hiện tại; không tự chạy lại.",
                    status_code=409,
                    error_code="sync_outcome_unknown",
                )
            return self._from_row(row)
        if not claim["claimed"]:
            raise MyRAGError(
                "Không thể xác định kết quả đồng bộ hiện tại; không tự chạy lại.",
                status_code=409,
                error_code="sync_outcome_unknown",
            )
        self._snapshot = SyncJobSnapshot(
            job_id=job_id,
            status="running",
            phase="scanning",
            current_file="",
            processed_files=0,
            total_files=0,
            detail="Đang khởi tạo tiến trình đồng bộ kho...",
            started_at=now,
            updated_at=now,
        )
        self._active_task = asyncio.create_task(self._run_job(job_id))
        snap = self._copy_snapshot()
        assert snap is not None
        return snap

    async def _run_job(self, job_id: str) -> SyncJobSnapshot:
        last_db_persist = time.monotonic()

        def _on_progress(
            phase: str, current_file: str, processed: int, total: int, detail: str
        ) -> None:
            if self._snapshot is None or self._snapshot.job_id != job_id:
                return
            self._snapshot.phase = phase
            self._snapshot.current_file = current_file
            self._snapshot.processed_files = processed
            self._snapshot.total_files = total
            self._snapshot.detail = detail
            self._snapshot.updated_at = _utc_now_iso()

        async def _periodic_persist() -> None:
            nonlocal last_db_persist
            while self._snapshot is not None and self._snapshot.status == "running":
                await asyncio.sleep(1.5)
                if (
                    self._snapshot is not None
                    and self._snapshot.job_id == job_id
                    and self._snapshot.status == "running"
                    and (time.monotonic() - last_db_persist) >= 1.4
                ):
                    last_db_persist = time.monotonic()
                    with suppress(Exception):
                        await self.store.update_claimed_vault_job(
                            job_id=job_id,
                            status="running",
                            payload={
                                "phase": self._snapshot.phase,
                                "current_file": self._snapshot.current_file,
                                "processed_files": self._snapshot.processed_files,
                                "total_files": self._snapshot.total_files,
                                "detail": self._snapshot.detail,
                            },
                        )

        persister = asyncio.create_task(_periodic_persist())
        try:
            settings = await self.store.get_all_settings()
            if (
                str(settings.get("docs_update_mode", "command_only")) == "auto_detect"
                and self.conflict_resolver is not None
            ):
                docs_rep = await self.conflict_resolver.run_docs_update(on_progress=_on_progress)
                report = docs_rep.sync
            else:
                report = await self.vault_sync.sync(on_progress=_on_progress)

            result_dict = _report_to_dict(report)
            if report.errors:
                logger.warning(
                    "VaultSync job {} completed with {} file error(s): {}",
                    job_id,
                    len(report.errors),
                    " | ".join(report.errors[:3]),
                )
            incomplete = bool(report.errors) or not report.scan_complete
            outcome = "completed_with_errors" if incomplete else "completed"
            detail = (
                "Đã cập nhật một phần; có tài liệu chưa xử lý được."
                if incomplete
                else "Hoàn tất đồng bộ kho."
            )
            now = _utc_now_iso()
            if self._snapshot is not None and self._snapshot.job_id == job_id:
                self._snapshot.status = outcome
                self._snapshot.phase = "completed"
                self._snapshot.current_file = ""
                self._snapshot.detail = detail
                self._snapshot.result = result_dict
                self._snapshot.updated_at = now
                payload = {
                    "phase": "completed",
                    "current_file": "",
                    "processed_files": self._snapshot.processed_files,
                    "total_files": self._snapshot.total_files,
                    "detail": self._snapshot.detail,
                }
            else:
                payload = {"phase": "completed"}

            await self.store.update_claimed_vault_job(
                job_id=job_id,
                status=outcome,
                payload=payload,
                result=result_dict,
            )
            snap = self._copy_snapshot()
            assert snap is not None
            return snap
        except asyncio.CancelledError:
            now = _utc_now_iso()
            if self._snapshot is not None and self._snapshot.job_id == job_id:
                self._snapshot.status = "failed"
                self._snapshot.phase = "cancelled"
                self._snapshot.error = "Interrupted by server shutdown"
                self._snapshot.updated_at = now
            with suppress(Exception):
                await self.store.update_claimed_vault_job(
                    job_id=job_id,
                    status="failed",
                    payload={"phase": "cancelled"},
                    error_message="Interrupted by server shutdown",
                )
            raise
        except Exception as exc:
            now = _utc_now_iso()
            err_msg = str(exc) or exc.__class__.__name__
            logger.opt(exception=exc).error("VaultSync job {} failed: {}", job_id, err_msg)
            if self._snapshot is not None and self._snapshot.job_id == job_id:
                self._snapshot.status = "failed"
                self._snapshot.phase = "failed"
                self._snapshot.error = err_msg
                self._snapshot.detail = err_msg
                self._snapshot.updated_at = now
            await self.store.update_claimed_vault_job(
                job_id=job_id,
                status="failed",
                payload={
                    "phase": "failed",
                    "current_file": self._snapshot.current_file if self._snapshot else "",
                    "processed_files": self._snapshot.processed_files if self._snapshot else 0,
                    "total_files": self._snapshot.total_files if self._snapshot else 0,
                    "detail": err_msg,
                },
                error_message=err_msg,
            )
            snap = self._copy_snapshot()
            assert snap is not None
            return snap
        finally:
            persister.cancel()
            with suppress(asyncio.CancelledError):
                await persister

    async def get_status(self) -> SyncJobSnapshot:
        """Return live in-memory sync status or latest persisted SQLite job snapshot."""
        snap = self._copy_snapshot()
        if snap is not None:
            return snap
        latest = await self.store.get_latest_async_job(self._JOB_TYPE)
        if latest is not None:
            return self._from_row(latest)
        return SyncJobSnapshot(job_id="", status="idle")

    async def wait_for_job(self, job_id: str) -> SyncJobSnapshot:
        """Await one specific job; never substitute a newer job during keyed replay."""
        if (
            self._active_task is not None
            and not self._active_task.done()
            and self._snapshot is not None
            and self._snapshot.job_id == job_id
        ):
            return await asyncio.shield(self._active_task)
        row = await self.store.get_async_job(job_id)
        if row is not None:
            return self._from_row(row)
        return SyncJobSnapshot(job_id=job_id, status="unknown")

    async def wait_for_current(self) -> SyncJobSnapshot:
        """Await the currently active background sync task (if running)."""
        snap = self._copy_snapshot()
        if snap is not None and snap.status == "running":
            return await self.wait_for_job(snap.job_id)
        if self._active_task is not None and not self._active_task.done():
            return await asyncio.shield(self._active_task)
        return await self.get_status()

    async def shutdown(self) -> None:
        """Cancel any active background sync task on server shutdown."""
        if self._active_task is not None and not self._active_task.done():
            self._active_task.cancel()
            with suppress(asyncio.CancelledError):
                await self._active_task
