"""Vault tree, sync, chunk inspection, and page/tabular preview endpoints."""

import asyncio
from pathlib import Path

from fastapi import APIRouter, Depends, Query
from fastapi.responses import FileResponse

from myrag.api.dependencies import AppContainer, get_container
from myrag.api.schemas import (
    ChunkDetailResponse,
    DocumentTreeResponse,
    GDriveStatusResponse,
    GDriveSyncResponse,
    KnowledgeInspectionResponse,
    SyncJobStatusResponse,
    SyncResponse,
    TabularPreviewResponse,
    VaultTreeResponse,
)
from myrag.exceptions import MyRAGError, NotFoundError
from myrag.ingest.knowledge_maintenance import KnowledgeMaintenance
from myrag.ingest.sync_jobs import SyncJobSnapshot, VaultSyncJobManager

router = APIRouter(prefix="/api/vault", tags=["vault"])


def _get_sync_jobs(container: AppContainer) -> VaultSyncJobManager:
    if container.sync_jobs is None:
        container.sync_jobs = VaultSyncJobManager(
            store=container.store,
            vault_sync=container.vault_sync,
            conflict_resolver=container.conflict_resolver,
        )
    return container.sync_jobs


def _to_job_response(snap: SyncJobSnapshot) -> SyncJobStatusResponse:
    res = (
        SyncResponse(
            added=int(snap.result["added"]),
            updated=int(snap.result["updated"]),
            deleted=int(snap.result["deleted"]),
            unchanged=int(snap.result["unchanged"]),
            skipped=int(snap.result["skipped"]),
            errors=list(snap.result.get("errors") or []),
            duration_ms=float(snap.result["duration_ms"]),
            scan_complete=snap.result.get("scan_complete"),
            outcome=snap.result.get("outcome"),
        )
        if snap.result is not None
        else None
    )
    return SyncJobStatusResponse(
        job_id=snap.job_id,
        status=snap.status,
        phase=snap.phase,
        current_file=snap.current_file,
        processed_files=snap.processed_files,
        total_files=snap.total_files,
        detail=snap.detail,
        result=res,
        error=snap.error,
        started_at=snap.started_at,
        updated_at=snap.updated_at,
    )


@router.get("/tree", response_model=VaultTreeResponse)
async def get_vault_tree(
    container: AppContainer = Depends(get_container),
) -> VaultTreeResponse:
    """List indexed collections and files for the left sidebar."""
    tree = await container.store.get_vault_tree()
    return VaultTreeResponse(**tree)


@router.post("/inspect", response_model=KnowledgeInspectionResponse)
async def inspect_vault(
    container: AppContainer = Depends(get_container),
) -> KnowledgeInspectionResponse:
    """Inspect Vault changes without calling model providers."""
    maintenance = KnowledgeMaintenance(
        store=container.store, connector=container.vault_sync.connector
    )
    return KnowledgeInspectionResponse(**(await maintenance.inspect()))


@router.get("/inspect", response_model=KnowledgeInspectionResponse | None)
async def get_last_inspection(
    container: AppContainer = Depends(get_container),
) -> KnowledgeInspectionResponse | None:
    maintenance = KnowledgeMaintenance(
        store=container.store, connector=container.vault_sync.connector
    )
    result = await maintenance.last_inspection()
    return KnowledgeInspectionResponse(**result) if result is not None else None


@router.post("/sync/start", status_code=202, response_model=SyncJobStatusResponse)
async def start_vault_sync(
    container: AppContainer = Depends(get_container),
) -> SyncJobStatusResponse:
    """Start asynchronous background vault sync (single-flight; returns 202 immediately)."""
    snap = await _get_sync_jobs(container).start_sync()
    return _to_job_response(snap)


@router.get("/sync/status", response_model=SyncJobStatusResponse)
async def get_vault_sync_status(
    container: AppContainer = Depends(get_container),
) -> SyncJobStatusResponse:
    """Poll current or most recent asynchronous vault sync job progress."""
    snap = await _get_sync_jobs(container).get_status()
    return _to_job_response(snap)


@router.post("/sync", response_model=SyncResponse)
async def sync_vault(
    container: AppContainer = Depends(get_container),
) -> SyncResponse:
    """Synchronous compatibility endpoint (shares active background job if already running)."""
    jobs = _get_sync_jobs(container)
    current = await jobs.get_status()
    if current.status == "running":
        done = await jobs.wait_for_current()
        if done.result is not None:
            return _to_job_response(done).result  # type: ignore[return-value]
        # A persisted running job may be owned by another process or interrupted.
        # Neither case authorizes an automatic second sync or paid provider call.
        raise MyRAGError(
            "Không thể xác định kết quả đồng bộ hiện tại; không tự chạy lại.",
            status_code=409,
            error_code="sync_outcome_unknown",
        )

    settings = await container.store.get_all_settings()
    if str(settings.get("docs_update_mode", "command_only")) == "auto_detect":
        docs_rep = await container.conflict_resolver.run_docs_update()
        report = docs_rep.sync
    else:
        report = await container.vault_sync.sync()
    return SyncResponse(
        added=report.added,
        updated=report.updated,
        deleted=report.deleted,
        unchanged=report.unchanged,
        skipped=report.skipped,
        errors=report.errors,
        duration_ms=round(report.duration_ms, 2),
        scan_complete=report.scan_complete,
        outcome="completed_with_errors"
        if report.errors or not report.scan_complete
        else "completed",
    )


@router.get("/gdrive/status", response_model=GDriveStatusResponse)
async def get_gdrive_status(
    container: AppContainer = Depends(get_container),
) -> GDriveStatusResponse:
    """Return Google Drive 1-way mirror configuration & sync cursor state (never secrets)."""
    cfg = container.settings
    folder_ids = cfg.gdrive_folder_ids_list
    configured = bool(cfg.google_drive_credentials_file.strip() and folder_ids)
    states = await container.store.list_gdrive_states()
    return GDriveStatusResponse(configured=configured, folder_ids=folder_ids, states=states)


@router.post("/gdrive/sync", response_model=GDriveSyncResponse)
async def sync_gdrive_mirror(
    container: AppContainer = Depends(get_container),
) -> GDriveSyncResponse:
    """Mirror configured Google Drive folders 1-way into `Vault/gdrive/` then sync Vault."""
    rep = await container.gdrive_mirror.sync_folders(container.settings.gdrive_folder_ids_list)
    return GDriveSyncResponse(
        folders_synced=rep.folders_synced,
        downloaded=rep.downloaded,
        exported=rep.exported,
        deleted=rep.deleted,
        unchanged=rep.unchanged,
        errors=rep.errors,
        vault_sync=SyncResponse(
            added=rep.vault_sync.added,
            updated=rep.vault_sync.updated,
            deleted=rep.vault_sync.deleted,
            unchanged=rep.vault_sync.unchanged,
            skipped=rep.vault_sync.skipped,
            errors=rep.vault_sync.errors,
            duration_ms=round(rep.vault_sync.duration_ms, 2),
            scan_complete=rep.vault_sync.scan_complete,
            outcome=(
                "completed_with_errors"
                if rep.vault_sync.errors or not rep.vault_sync.scan_complete
                else "completed"
            ),
        ),
        duration_ms=round(rep.duration_ms, 2),
    )


@router.get("/chunks/{chunk_id}", response_model=ChunkDetailResponse)
async def get_chunk_detail(
    chunk_id: int,
    container: AppContainer = Depends(get_container),
) -> ChunkDetailResponse:
    """Return full chunk content and location metadata for the Citation Inspector."""
    chunk = await container.store.get_chunk_by_id(chunk_id)
    page_img_url = (
        f"/api/vault/pages/{chunk.file_id}/{chunk.page_start}"
        if chunk.page_image_rel_path and chunk.page_start is not None
        else None
    )
    return ChunkDetailResponse(
        id=chunk.id,
        file_id=chunk.file_id,
        rel_path=chunk.rel_path,
        title=chunk.title,
        collection=chunk.collection,
        chunk_index=chunk.chunk_index,
        content=chunk.content,
        token_count=chunk.token_count,
        page_start=chunk.page_start,
        page_end=chunk.page_end,
        section_path=chunk.section_path,
        line_start=chunk.line_start,
        line_end=chunk.line_end,
        page_image_url=page_img_url,
    )


def _resolve_cached_page_path(index_dir: Path, rel: str) -> Path | None:
    cache_root = (index_dir / "page_cache").resolve()
    target = (index_dir / rel).resolve()
    if not target.is_relative_to(cache_root) or not target.exists():
        return None
    return target


@router.get("/pages/{file_id}/{page_num}")
async def get_vault_page_image(
    file_id: str,
    page_num: int,
    container: AppContainer = Depends(get_container),
) -> FileResponse:
    """Serve cached upright PNG preview of a PDF page strictly from `index_dir/page_cache`."""
    rel = await container.store.get_page_image_rel_path(file_id, page_num)
    target = await asyncio.to_thread(
        _resolve_cached_page_path, container.settings.myrag_index_dir, rel
    )
    if target is None:
        raise NotFoundError(f"Page image not found on disk for {file_id} p.{page_num}")
    return FileResponse(str(target), media_type="image/png")


@router.get("/tabular/{file_id}/{sheet_name}", response_model=TabularPreviewResponse)
async def get_tabular_preview(
    file_id: str,
    sheet_name: str,
    row_index: int = Query(default=1, ge=1),
    radius: int = Query(default=5, ge=0, le=12),
    container: AppContainer = Depends(get_container),
) -> TabularPreviewResponse:
    """Return surrounding DuckDB rows around `row_index` for spreadsheet Citation Inspector."""
    sheet = await container.store.get_tabular_sheet(file_id, sheet_name)
    win = await container.tabular_store.fetch_row_window(
        sheet["table_name"], row_center=row_index, radius=radius
    )
    column_headers: dict[str, str] = {"row_index": "Dòng"}
    for col_meta in sheet.get("columns", []):
        if isinstance(col_meta, dict):
            sql_name = str(col_meta.get("sql_name") or "").strip()
            header = str(col_meta.get("header") or "").strip()
            if sql_name and header:
                column_headers[sql_name] = header
    return TabularPreviewResponse(
        file_id=file_id,
        sheet_name=sheet_name,
        table_name=sheet["table_name"],
        highlight_row=row_index,
        columns=win.columns,
        column_headers=column_headers,
        rows=win.rows,
    )


@router.get("/trees/{file_id}", response_model=DocumentTreeResponse)
async def get_document_tree(
    file_id: str,
    container: AppContainer = Depends(get_container),
) -> DocumentTreeResponse:
    """Return the structured section/page navigation tree built for a Vault file."""
    tree = await container.store.get_document_tree(file_id)
    if tree is None:
        raise NotFoundError(f"Document navigation tree not found for file {file_id}")
    return DocumentTreeResponse(**tree)
