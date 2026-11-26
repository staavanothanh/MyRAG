"""Health endpoint exposing non-secret system status."""

from fastapi import APIRouter, Depends

from myrag.api.dependencies import AppContainer, get_container
from myrag.api.schemas import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/api/health", response_model=HealthResponse)
async def get_health(container: AppContainer = Depends(get_container)) -> HealthResponse:
    """Return SQLite readiness, vault presence, counts, and active model IDs."""
    stats = await container.store.get_stats()
    cfg = container.settings
    return HealthResponse(
        status="ok",
        db_ok=True,
        vault_dir=str(cfg.myrag_vault_dir),
        vault_exists=cfg.myrag_vault_dir.exists(),
        file_count=stats["file_count"],
        chunk_count=stats["chunk_count"],
        session_count=stats["session_count"],
        llm_model=cfg.myrag_llm_model,
        system_one_model=cfg.myrag_system_one_model,
        embedding_model=cfg.myrag_embedding_model,
    )
