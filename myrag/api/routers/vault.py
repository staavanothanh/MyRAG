"""Vault tree, sync, and chunk inspection endpoints."""

from fastapi import APIRouter, Depends

from myrag.api.dependencies import AppContainer, get_container
from myrag.api.schemas import ChunkDetailResponse, SyncResponse, VaultTreeResponse

router = APIRouter(prefix="/api/vault", tags=["vault"])


@router.get("/tree", response_model=VaultTreeResponse)
async def get_vault_tree(
    container: AppContainer = Depends(get_container),
) -> VaultTreeResponse:
    """List indexed collections and files for the left sidebar."""
    tree = await container.store.get_vault_tree()
    return VaultTreeResponse(**tree)


@router.post("/sync", response_model=SyncResponse)
async def sync_vault(
    container: AppContainer = Depends(get_container),
) -> SyncResponse:
    """Trigger incremental SHA-256 sync against the read-only local vault."""
    report = await container.vault_sync.sync()
    return SyncResponse(
        added=report.added,
        updated=report.updated,
        deleted=report.deleted,
        unchanged=report.unchanged,
        skipped=report.skipped,
        errors=report.errors,
        duration_ms=round(report.duration_ms, 2),
    )


@router.get("/chunks/{chunk_id}", response_model=ChunkDetailResponse)
async def get_chunk_detail(
    chunk_id: int,
    container: AppContainer = Depends(get_container),
) -> ChunkDetailResponse:
    """Return full chunk content and location metadata for the Citation Inspector."""
    chunk = await container.store.get_chunk_by_id(chunk_id)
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
    )
