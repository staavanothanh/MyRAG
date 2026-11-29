"""Document conflict inspection, `/docs-update` scan, and resolution endpoints."""

from fastapi import APIRouter, Depends, Query

from myrag.api.dependencies import AppContainer, get_container
from myrag.api.schemas import (
    ConflictItem,
    ConflictResolveRequest,
    DocsUpdateScanResponse,
    PendingDiffResponse,
    SyncResponse,
)

router = APIRouter(prefix="/api/conflicts", tags=["conflicts"])


@router.get("", response_model=list[ConflictItem])
async def list_conflicts(
    status: str | None = Query(default=None),
    container: AppContainer = Depends(get_container),
) -> list[ConflictItem]:
    """List pending or resolved document conflicts."""
    rows = await container.store.list_conflicts(status=status)
    return [ConflictItem(**r) for r in rows]


@router.get("/pending-diff", response_model=PendingDiffResponse)
async def get_pending_diff(
    container: AppContainer = Depends(get_container),
) -> PendingDiffResponse:
    """Fast Tier 1 Vault vs Manifest diff preview without triggering model calls."""
    preview = await container.conflict_resolver.preview_pending_diff()
    return PendingDiffResponse(
        added=preview.added,
        modified=preview.modified,
        deleted=preview.deleted,
        version_pairs=preview.version_pairs,
        total_changes=preview.total_changes,
    )


@router.post("/scan", response_model=DocsUpdateScanResponse)
async def scan_docs_update(
    container: AppContainer = Depends(get_container),
) -> DocsUpdateScanResponse:
    """Sync Vault and run Tier 2 System One conflict detection (`/docs-update`)."""
    rep = await container.conflict_resolver.run_docs_update()
    return DocsUpdateScanResponse(
        sync=SyncResponse(
            added=rep.sync.added,
            updated=rep.sync.updated,
            deleted=rep.sync.deleted,
            unchanged=rep.sync.unchanged,
            skipped=rep.sync.skipped,
            errors=rep.sync.errors,
            duration_ms=round(rep.sync.duration_ms, 2),
            scan_complete=rep.sync.scan_complete,
            outcome=(
                "completed_with_errors"
                if rep.sync.errors or not rep.sync.scan_complete
                else "completed"
            ),
        ),
        new_conflicts=[ConflictItem(**c) for c in rep.new_conflicts],
        total_pending_conflicts=rep.total_pending_conflicts,
    )


@router.post("/{conflict_id}/resolve", response_model=ConflictItem)
async def resolve_conflict(
    conflict_id: str,
    payload: ConflictResolveRequest,
    container: AppContainer = Depends(get_container),
) -> ConflictItem:
    """Apply user conflict resolution choice."""
    updated = await container.conflict_resolver.resolve(
        conflict_id,
        action=payload.action,
        note=payload.note,
    )
    return ConflictItem(**updated)
