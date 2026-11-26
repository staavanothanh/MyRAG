"""Safe non-secret settings inspection and runtime preference updates."""

from dataclasses import asdict
from typing import Any

from fastapi import APIRouter, Depends

from myrag.ai.system_one import resolve_runtime_thresholds
from myrag.api.dependencies import AppContainer, get_container
from myrag.api.schemas import (
    S1ThresholdsSchema,
    SecurityPostureResponse,
    SettingsResponse,
    SettingsUpdateRequest,
)
from myrag.api.security import build_security_posture

router = APIRouter(prefix="/api/settings", tags=["settings"])


def _build_settings_response(container: AppContainer, stored: dict[str, Any]) -> SettingsResponse:
    cfg = container.settings
    resolved = resolve_runtime_thresholds(
        stored.get("s1_thresholds"),
        base=container.judge.thresholds,
        env_overrides={
            "injection": cfg.myrag_s1_injection_threshold,
            "relevance": cfg.myrag_s1_relevance_threshold,
            "evidence": cfg.myrag_s1_evidence_threshold,
            "contradiction": cfg.myrag_s1_contradiction_threshold,
        },
    )
    return SettingsResponse(
        llm_model=cfg.myrag_llm_model,
        llm_optional_free_model=cfg.myrag_llm_optional_free_model,
        llm_base_url=cfg.llm_base_url,
        llm_key_configured=bool(cfg.llm_api_key.strip()),
        llm_reasoning_enabled=bool(
            stored.get("llm_reasoning_enabled", cfg.myrag_llm_reasoning_enabled)
        ),
        system_one_model=cfg.myrag_system_one_model,
        decision_model_base_url=cfg.decision_model_base_url,
        decision_key_configured=bool(cfg.decision_model_api_key.strip()),
        embedding_model=cfg.myrag_embedding_model,
        embedding_model_base_url=cfg.embedding_model_base_url,
        embedding_key_configured=bool(cfg.embedding_model_api_key.strip()),
        vault_dir=str(cfg.myrag_vault_dir),
        index_dir=str(cfg.myrag_index_dir),
        chunk_size=cfg.myrag_chunk_size,
        chunk_overlap=cfg.myrag_chunk_overlap,
        memory_mode=str(stored.get("memory_mode", cfg.myrag_memory_mode)),
        docs_update_mode=str(stored.get("docs_update_mode", cfg.myrag_docs_update_mode)),
        daily_budget_usd=float(stored.get("daily_budget_usd", cfg.myrag_daily_budget_usd)),
        openrouter_data_collection=cfg.myrag_openrouter_data_collection,
        gdrive_configured=bool(
            cfg.google_drive_credentials_file.strip() and cfg.gdrive_folder_ids_list
        ),
        gdrive_folder_ids=cfg.gdrive_folder_ids_list,
        s1_thresholds=S1ThresholdsSchema(**asdict(resolved)),
    )


@router.get("", response_model=SettingsResponse)
async def get_app_settings(
    container: AppContainer = Depends(get_container),
) -> SettingsResponse:
    """Return active model roles, key-configured booleans, and runtime modes (never raw keys)."""
    stored = await container.store.get_all_settings()
    return _build_settings_response(container, stored)


@router.put("", response_model=SettingsResponse)
async def update_app_settings(
    payload: SettingsUpdateRequest,
    container: AppContainer = Depends(get_container),
) -> SettingsResponse:
    """Persist mutable runtime settings in `app_settings`."""
    updates: dict[str, Any] = {}
    if payload.memory_mode is not None:
        updates["memory_mode"] = payload.memory_mode
    if payload.docs_update_mode is not None:
        updates["docs_update_mode"] = payload.docs_update_mode
    if payload.daily_budget_usd is not None:
        updates["daily_budget_usd"] = payload.daily_budget_usd
    if payload.llm_reasoning_enabled is not None:
        updates["llm_reasoning_enabled"] = payload.llm_reasoning_enabled
    if payload.s1_thresholds is not None:
        updates["s1_thresholds"] = payload.s1_thresholds.model_dump()

    stored = (
        await container.store.update_settings(updates)
        if updates
        else await container.store.get_all_settings()
    )
    return _build_settings_response(container, stored)


@router.get("/security", response_model=SecurityPostureResponse)
async def get_security_posture(
    container: AppContainer = Depends(get_container),
) -> SecurityPostureResponse:
    """Return non-secret remote access & Zero Trust security posture audit."""
    return SecurityPostureResponse(**build_security_posture(container.settings))
