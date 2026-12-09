"""Vault tree, sync, chunk inspection, and page/tabular preview endpoints."""

import asyncio
import mimetypes
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, Query
from fastapi.responses import FileResponse

from myrag.api.dependencies import AppContainer, get_container
from myrag.api.schemas import (
    ChunkContextResponse,
    ChunkDetailResponse,
    DocumentTreeResponse,
    GDriveStatusResponse,
    GDriveSyncResponse,
    HistoricalCitationPreviewResponse,
    KnowledgeInspectionResponse,
    PageMetaResponse,
    SyncJobStatusResponse,
    SyncResponse,
    TabularPreviewResponse,
    VaultSearchRequest,
    VaultSearchResponse,
    VaultTreeResponse,
)
from myrag.db.store import StoredChunk
from myrag.exceptions import InvalidInputError, MyRAGError, NotFoundError
from myrag.ingest.knowledge_maintenance import KnowledgeMaintenance
from myrag.ingest.sync_jobs import SyncJobSnapshot, VaultSyncJobManager
from myrag.ingest.track_b_pdf import inspect_pdf_page_meta, render_single_pdf_page_png
from myrag.search import LocalVaultSearchService

router = APIRouter(prefix="/api/vault", tags=["vault"])


def _get_sync_jobs(container: AppContainer) -> VaultSyncJobManager:
    if container.sync_jobs is None:
        container.sync_jobs = VaultSyncJobManager(
            store=container.store,
            vault_sync=container.vault_sync,
            conflict_resolver=container.conflict_resolver,
        )
    return container.sync_jobs


def _get_local_search_service(container: AppContainer) -> LocalVaultSearchService:
    if container.local_search_service is None:
        container.local_search_service = LocalVaultSearchService(
            store=container.store,
            tabular_store=container.tabular_store,
        )
    return container.local_search_service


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


@router.post("/search", response_model=VaultSearchResponse)
async def search_vault_local(
    payload: VaultSearchRequest,
    container: AppContainer = Depends(get_container),
) -> VaultSearchResponse:
    """Execute 100% local (0% AI) search across SQLite FTS5 and DuckDB TabularStore."""
    session: dict[str, Any] | None = None
    if payload.session_id is not None:
        session = await container.store.get_session(payload.session_id)
        if session.get("mode", "chat") != "search":
            raise InvalidInputError(
                "Chỉ có thể lưu lượt tra cứu vào phiên ở chế độ Tra cứu.",
                error_code="invalid_session_mode",
            )

    service = _get_local_search_service(container)
    resp = await service.search(
        query=payload.query,
        collections=payload.collections,
        file_ids=payload.file_ids,
        source_kind=payload.source_kind,
        limit=payload.limit,
        offset=payload.offset,
        session_id=payload.session_id,
        bypass_cache=payload.bypass_cache,
    )

    if payload.session_id is not None and session is not None and payload.save_to_history:
        prior_messages = await container.store.list_messages(payload.session_id, limit=1)
        if session["title"] in {"Tra cứu mới", "Cuộc trò chuyện mới"} and not prior_messages:
            short_title = payload.query[:60].strip()
            if len(payload.query) > 60:
                short_title += "…"
            await container.store.update_session(
                payload.session_id,
                title=short_title,
                collections=(
                    payload.collections
                    if payload.collections is not None
                    else session["collections"]
                ),
            )
        elif payload.collections is not None:
            await container.store.update_session(
                payload.session_id, collections=payload.collections
            )
        await container.store.add_message(
            session_id=payload.session_id,
            role="user",
            content=resp.query,
            citations=[],
            metadata={
                "entry_kind": "local_search",
                "query": resp.query,
                "source_kind": payload.source_kind,
                "collections": payload.collections,
                "file_ids": payload.file_ids,
                "matched_terms": resp.matched_terms,
                "elapsed_ms": resp.elapsed_ms,
                "engine": resp.engine,
                "counts": resp.counts.model_dump(),
                "results": [hit.model_dump() for hit in resp.results],
            },
        )

    return resp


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


def _validated_idempotency_key(raw_key: str | None) -> str | None:
    if raw_key is None:
        return None
    key = raw_key.strip()
    if not key or len(key) > 255 or any(ord(char) < 0x20 or ord(char) == 0x7F for char in key):
        raise InvalidInputError(
            "Idempotency-Key phải là chuỗi printable dài từ 1 đến 255 ký tự.",
            error_code="invalid_idempotency_key",
        )
    return key


@router.post("/sync/start", status_code=202, response_model=SyncJobStatusResponse)
async def start_vault_sync(
    container: AppContainer = Depends(get_container),
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> SyncJobStatusResponse:
    """Start async sync; a keyed retry replays its durable job state."""
    snap = await _get_sync_jobs(container).start_sync(
        idempotency_key=_validated_idempotency_key(idempotency_key),
        request_payload={"endpoint": "/api/vault/sync/start"},
    )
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
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> SyncResponse:
    """Run sync compatibility flow; keyed retries replay completed durable results."""
    jobs = _get_sync_jobs(container)
    snap = await jobs.start_sync(
        idempotency_key=_validated_idempotency_key(idempotency_key),
        request_payload={"endpoint": "/api/vault/sync"},
    )
    done = await asyncio.shield(jobs.wait_for_job(snap.job_id))
    result = _to_job_response(done).result
    if result is None:
        raise MyRAGError(
            "Không thể xác định kết quả đồng bộ hiện tại; không tự chạy lại.",
            status_code=409,
            error_code="sync_outcome_unknown",
        )
    return result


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


def _chunk_to_detail(chunk: StoredChunk) -> ChunkDetailResponse:
    is_pdf = chunk.rel_path.lower().endswith(".pdf")
    page_img_url = (
        f"/api/vault/pages/{chunk.file_id}/{chunk.page_start}"
        if chunk.page_start is not None and (chunk.page_image_rel_path or is_pdf)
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


@router.get("/chunks/{chunk_id}", response_model=ChunkDetailResponse)
async def get_chunk_detail(
    chunk_id: int,
    container: AppContainer = Depends(get_container),
) -> ChunkDetailResponse:
    """Return full chunk content and location metadata for the Citation Inspector."""
    chunk = await container.store.get_chunk_by_id(chunk_id)
    return _chunk_to_detail(chunk)


@router.get("/chunks/{chunk_id}/context", response_model=ChunkContextResponse)
async def get_chunk_context(
    chunk_id: int,
    radius: int = Query(default=3, ge=0, le=10),
    center_index: int | None = Query(default=None, ge=0),
    container: AppContainer = Depends(get_container),
) -> ChunkContextResponse:
    """Return neighboring chunks around `chunk_id` (or `center_index`) for document preview."""
    target = await container.store.get_chunk_by_id(chunk_id)
    vf = await container.store.get_vault_file(target.file_id)
    eff_center = center_index if center_index is not None else target.chunk_index
    chunks, total = await container.store.get_chunks_window_by_index(
        target.file_id, eff_center, radius=radius
    )
    win_start = chunks[0].chunk_index if chunks else eff_center
    win_end = chunks[-1].chunk_index if chunks else eff_center
    return ChunkContextResponse(
        file_id=target.file_id,
        title=target.title,
        rel_path=target.rel_path,
        file_ext=str(vf.get("file_ext") or ""),
        total_chunks=total,
        target_chunk_id=target.id,
        target_chunk_index=target.chunk_index,
        window_start=win_start,
        window_end=win_end,
        chunks=[_chunk_to_detail(ch) for ch in chunks],
    )


def _resolve_cached_page_path(index_dir: Path, rel: str) -> Path | None:
    cache_root = (index_dir / "page_cache").resolve()
    target = (index_dir / rel).resolve()
    if not target.is_relative_to(cache_root) or not target.exists():
        return None
    return target


def _resolve_vault_file_sync(vault_dir: Path, rel_path: str) -> Path | None:
    vault_root = vault_dir.resolve()
    if not vault_root.is_dir():
        return None
    candidate = vault_root / rel_path
    cur = vault_root
    for part in Path(rel_path).parts:
        cur = cur / part
        if cur.is_symlink():
            return None
    resolved = candidate.resolve()
    if not resolved.is_relative_to(vault_root) or not resolved.is_file():
        return None
    return resolved


async def _resolve_vault_file_path(
    container: AppContainer, file_id: str
) -> tuple[dict[str, Any], Path]:
    vf = await container.store.get_vault_file(file_id)
    resolved = await asyncio.to_thread(
        _resolve_vault_file_sync, container.settings.myrag_vault_dir, str(vf["rel_path"])
    )
    if resolved is None:
        raise NotFoundError(f"Source file not accessible on disk for {file_id}")
    return vf, resolved


@router.get("/pages/{file_id}/{page_num}")
async def get_vault_page_image(
    file_id: str,
    page_num: int,
    width: int = Query(default=1240, ge=600, le=2400),
    container: AppContainer = Depends(get_container),
) -> FileResponse:
    """Serve cached or on-demand rendered PNG preview of a PDF page."""
    if page_num < 1:
        raise InvalidInputError("Page number must be >= 1")
    dpi = 210 if width >= 1500 else 150
    if dpi == 150:
        try:
            rel = await container.store.get_page_image_rel_path(file_id, page_num)
            target = await asyncio.to_thread(
                _resolve_cached_page_path, container.settings.myrag_index_dir, rel
            )
            if target is not None:
                return FileResponse(str(target), media_type="image/png")
        except NotFoundError:
            pass

    vf, resolved = await _resolve_vault_file_path(container, file_id)
    if str(vf.get("file_ext") or "").lower() != ".pdf":
        raise NotFoundError(f"Page image not available for non-PDF file {file_id}")
    raw = await asyncio.to_thread(resolved.read_bytes)
    try:
        rendered_path = await asyncio.to_thread(
            render_single_pdf_page_png,
            raw,
            rel_path=str(vf["rel_path"]),
            page_num=page_num,
            index_dir=container.settings.myrag_index_dir,
            dpi=dpi,
        )
    except ValueError as exc:
        raise NotFoundError(str(exc)) from exc
    return FileResponse(str(rendered_path), media_type="image/png")


@router.get("/pages/{file_id}/{page_num}/meta", response_model=PageMetaResponse)
async def get_vault_page_meta(
    file_id: str,
    page_num: int,
    chunk_id: int | None = Query(default=None),
    container: AppContainer = Depends(get_container),
) -> PageMetaResponse:
    """Return PDF page dimensions, total pages, and bounding boxes matching `chunk_id`."""
    if page_num < 1:
        raise InvalidInputError("Page number must be >= 1")
    vf, resolved = await _resolve_vault_file_path(container, file_id)
    if str(vf.get("file_ext") or "").lower() != ".pdf":
        raise NotFoundError(f"PDF metadata not available for non-PDF file {file_id}")
    snippet_text: str | None = None
    if chunk_id is not None and chunk_id > 0:
        try:
            ch = await container.store.get_chunk_by_id(chunk_id)
            if ch.file_id == file_id:
                snippet_text = ch.content
        except NotFoundError:
            snippet_text = None
    raw = await asyncio.to_thread(resolved.read_bytes)
    try:
        meta = await asyncio.to_thread(
            inspect_pdf_page_meta, raw, page_num=page_num, snippet_text=snippet_text
        )
    except ValueError as exc:
        raise NotFoundError(str(exc)) from exc
    return PageMetaResponse(file_id=file_id, **meta)


@router.get("/files/{file_id}/raw")
async def get_vault_raw_file(
    file_id: str,
    download: bool = Query(default=False),
    container: AppContainer = Depends(get_container),
) -> FileResponse:
    """Stream read-only original file from `MYRAG_VAULT_DIR` with path-traversal guards."""
    vf, resolved = await _resolve_vault_file_path(container, file_id)
    media_type, _ = mimetypes.guess_type(resolved.name)
    disp = "attachment" if download else "inline"
    return FileResponse(
        str(resolved),
        media_type=media_type or "application/octet-stream",
        filename=resolved.name if download else None,
        headers={"Content-Disposition": f'{disp}; filename="{resolved.name}"'},
    )


async def _build_tabular_preview(
    container: AppContainer,
    *,
    file_id: str,
    sheet_name: str,
    row_index: int,
    radius: int,
    target_row: int | None = None,
) -> TabularPreviewResponse:
    sheet = await container.store.get_tabular_sheet(file_id, sheet_name)
    available_sheets = await container.store.list_sheets_for_file(file_id)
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
    row_contexts: dict[str, str] = {}
    for row in win.rows:
        r_idx = row.get("row_index")
        p_ctx = str(row.get("parent_context") or "").strip()
        if r_idx is not None and p_ctx:
            row_contexts[str(r_idx)] = p_ctx
    win_start = (
        int(win.rows[0]["row_index"])
        if win.rows and win.rows[0].get("row_index") is not None
        else None
    )
    win_end = (
        int(win.rows[-1]["row_index"])
        if win.rows and win.rows[-1].get("row_index") is not None
        else None
    )
    total_rows = int(sheet.get("row_count") or 0)
    if win_end is not None and win_end > total_rows:
        total_rows = win_end
    return TabularPreviewResponse(
        file_id=file_id,
        sheet_name=sheet_name,
        table_name=sheet["table_name"],
        highlight_row=row_index,
        target_row=target_row if target_row is not None else row_index,
        total_rows=total_rows,
        window_start=win_start,
        window_end=win_end,
        available_sheets=available_sheets,
        columns=win.columns,
        column_headers=column_headers,
        row_contexts=row_contexts,
        rows=win.rows,
    )


@router.get("/tabular/{file_id}/{sheet_name}", response_model=TabularPreviewResponse)
async def get_tabular_preview(
    file_id: str,
    sheet_name: str,
    row_index: int = Query(default=1, ge=1),
    radius: int = Query(default=15, ge=0, le=25),
    target_row: int | None = Query(default=None, ge=1),
    container: AppContainer = Depends(get_container),
) -> TabularPreviewResponse:
    """Return surrounding DuckDB rows around `row_index` for spreadsheet Citation Inspector."""
    return await _build_tabular_preview(
        container,
        file_id=file_id,
        sheet_name=sheet_name,
        row_index=row_index,
        radius=radius,
        target_row=target_row,
    )


@router.get(
    "/historical-citations/{message_id}/{citation_index}/preview",
    response_model=HistoricalCitationPreviewResponse,
)
async def get_historical_citation_preview(
    message_id: str,
    citation_index: int,
    container: AppContainer = Depends(get_container),
) -> HistoricalCitationPreviewResponse:
    """Verify a stored citation against current Vault state and return best-available preview."""
    if citation_index < 0:
        raise InvalidInputError("citation_index must be >= 0")
    msg = await container.store.get_message_by_id(message_id)
    citations = msg.get("citations") or []
    if citation_index >= len(citations):
        raise NotFoundError(
            f"Citation index {citation_index} out of range for message {message_id}"
        )
    cit = citations[citation_index]
    file_id = str(cit.get("file_id") or "")
    source_type = str(cit.get("source_type") or "chunk")
    stored_content = str(cit.get("content") or cit.get("excerpt") or "") or None
    vf = await container.store.get_vault_file_optional(file_id) if file_id else None

    if vf is None or str(vf.get("lifecycle_status") or "active") != "active":
        return HistoricalCitationPreviewResponse(
            verified=False,
            generation=None,
            file_id=file_id or None,
            chunk_id=cit.get("chunk_id"),
            content=stored_content,
            page_image_url=None,
            tabular_preview=None,
            reason="Tài liệu đã bị xóa hoặc lưu trữ khỏi kho hiện tại.",
        )

    generation = f"{str(vf['sha256'])[:12]}:{vf['indexed_at']}"
    if source_type == "tabular":
        sheet_name = str(cit.get("sheet_name") or "")
        raw_row = cit.get("row_index")
        row_idx = int(raw_row) if isinstance(raw_row, int) and raw_row >= 1 else 1
        try:
            tab_preview = await _build_tabular_preview(
                container,
                file_id=file_id,
                sheet_name=sheet_name,
                row_index=row_idx,
                radius=15,
                target_row=row_idx,
            )
            return HistoricalCitationPreviewResponse(
                verified=True,
                generation=generation,
                file_id=file_id,
                chunk_id=cit.get("chunk_id"),
                content=stored_content,
                tabular_preview=tab_preview,
            )
        except NotFoundError:
            return HistoricalCitationPreviewResponse(
                verified=False,
                generation=generation,
                file_id=file_id,
                chunk_id=cit.get("chunk_id"),
                content=stored_content,
                tabular_preview=None,
                reason="Trang tính hoặc dòng trích dẫn không còn khớp với kho hiện tại.",
            )

    raw_cid = cit.get("chunk_id")
    chunk_id = int(raw_cid) if isinstance(raw_cid, int) and raw_cid > 0 else None
    is_pdf = str(vf.get("file_ext") or "").lower() == ".pdf"
    page_num = cit.get("page_start")
    resolved_content = stored_content
    resolved_page_url: str | None = (
        f"/api/vault/pages/{file_id}/{page_num}" if is_pdf and page_num is not None else None
    )
    verified = False
    reason: str | None = None

    if chunk_id is not None:
        try:
            chunk = await container.store.get_chunk_by_id(chunk_id)
            if chunk.file_id == file_id:
                resolved_content = chunk.content
                if is_pdf and chunk.page_start is not None:
                    resolved_page_url = f"/api/vault/pages/{file_id}/{chunk.page_start}"
                verified = (cit.get("rel_path") or chunk.rel_path) == str(vf["rel_path"])
            else:
                reason = "Mã chunk hiện trỏ sang tệp khác sau khi cập nhật kho."
        except NotFoundError:
            reason = "Đoạn trích gốc không còn tồn tại trong chỉ mục hiện tại."
    else:
        reason = "Không có mã đoạn trích hợp lệ để đối chiếu với kho."

    total_pages: int | None = None
    if is_pdf:
        resolved_path = await asyncio.to_thread(
            _resolve_vault_file_sync, container.settings.myrag_vault_dir, str(vf["rel_path"])
        )
        if resolved_path is not None:
            try:
                raw_pdf = await asyncio.to_thread(resolved_path.read_bytes)
                meta = await asyncio.to_thread(
                    inspect_pdf_page_meta,
                    raw_pdf,
                    page_num=int(page_num) if page_num is not None else 1,
                    snippet_text=None,
                )
                total_pages = int(meta["total_pages"])
            except Exception:
                total_pages = None

    return HistoricalCitationPreviewResponse(
        verified=verified,
        generation=generation,
        file_id=file_id,
        chunk_id=chunk_id,
        content=resolved_content,
        page_image_url=resolved_page_url,
        total_pages=total_pages,
        reason=reason,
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
