"""System version, update check, patch staging, and graceful restart endpoints."""

from __future__ import annotations

import asyncio
import os
import signal
from pathlib import Path

from fastapi import APIRouter, Depends, Request

from myrag import __version__
from myrag.api.dependencies import AppContainer, get_container
from myrag.api.schemas import (
    PendingUpdateSchema,
    SystemUpdateCheckResponse,
    SystemUpdateRestartResponse,
    SystemUpdateStageRequest,
    SystemVersionResponse,
)
from myrag.exceptions import InvalidInputError
from myrag.updater import (
    download_and_stage_update,
    fetch_remote_manifest,
    is_newer_version,
    is_portable_install,
    mark_restart_requested,
    read_pending_update,
    resolve_app_root,
    stage_update_zip_bytes,
)

router = APIRouter(prefix="/api/system", tags=["system"])


def _to_pending_schema(app_root_path: Path) -> PendingUpdateSchema | None:
    pending = read_pending_update(app_root_path)
    if pending is None:
        return None
    return PendingUpdateSchema(
        version=pending.version,
        notes=pending.notes,
        sha256=pending.sha256,
        staged_at=pending.staged_at,
        source=pending.source,
        files_count=pending.files_count,
    )


def _trigger_graceful_restart() -> None:
    """Signal the running process to shut down so the portable launcher applies & restarts."""
    try:
        os.kill(os.getpid(), signal.SIGTERM)
    except OSError:
        signal.raise_signal(signal.SIGINT)


@router.get("/version", response_model=SystemVersionResponse)
async def get_system_version(
    container: AppContainer = Depends(get_container),
) -> SystemVersionResponse:
    """Return current app version, update manifest status, and any staged patch."""
    cfg = container.settings
    app_root = resolve_app_root(cfg.myrag_app_root)
    return SystemVersionResponse(
        current_version=__version__,
        manifest_configured=bool(cfg.myrag_update_manifest_url.strip()),
        is_portable=is_portable_install(app_root),
        pending_update=_to_pending_schema(app_root),
    )


@router.post("/update/check", response_model=SystemUpdateCheckResponse)
async def check_for_updates(
    container: AppContainer = Depends(get_container),
) -> SystemUpdateCheckResponse:
    """Check `MYRAG_UPDATE_MANIFEST_URL` for a newer version."""
    cfg = container.settings
    manifest_url = cfg.myrag_update_manifest_url.strip()
    if not manifest_url:
        return SystemUpdateCheckResponse(
            current_version=__version__,
            manifest_configured=False,
            update_available=False,
        )

    manifest = await fetch_remote_manifest(manifest_url)
    return SystemUpdateCheckResponse(
        current_version=__version__,
        manifest_configured=True,
        latest_version=manifest.version,
        update_available=is_newer_version(manifest.version, __version__),
        notes=manifest.notes,
        download_url=manifest.download_url,
        sha256=manifest.sha256,
        published_at=manifest.published_at,
    )


@router.post("/update/stage", response_model=PendingUpdateSchema)
async def stage_manifest_update(
    payload: SystemUpdateStageRequest | None = None,
    container: AppContainer = Depends(get_container),
) -> PendingUpdateSchema:
    """Download the patch `.zip` from the configured manifest and stage it safely."""
    cfg = container.settings
    manifest_url = cfg.myrag_update_manifest_url.strip()
    if not manifest_url:
        raise InvalidInputError("Chưa cấu hình MYRAG_UPDATE_MANIFEST_URL để tải cập nhật tự động")

    manifest = await fetch_remote_manifest(manifest_url)
    if (
        payload is not None
        and payload.expected_version
        and payload.expected_version.strip() != manifest.version
    ):
        raise InvalidInputError("Phiên bản trên máy chủ vừa thay đổi, vui lòng kiểm tra lại")

    app_root = resolve_app_root(cfg.myrag_app_root)
    pending = await download_and_stage_update(
        manifest,
        app_root=app_root,
    )
    return PendingUpdateSchema(
        version=pending.version,
        notes=pending.notes,
        sha256=pending.sha256,
        staged_at=pending.staged_at,
        source=pending.source,
        files_count=pending.files_count,
    )


@router.post("/update/upload", response_model=PendingUpdateSchema)
async def upload_patch_update(
    request: Request,
    container: AppContainer = Depends(get_container),
) -> PendingUpdateSchema:
    """Accept a raw `.zip` patch payload and stage it safely without touching user data."""
    zip_bytes = await request.body()
    app_root = resolve_app_root(container.settings.myrag_app_root)
    pending = await asyncio.to_thread(
        stage_update_zip_bytes,
        zip_bytes,
        app_root=app_root,
        source="upload",
    )
    return PendingUpdateSchema(
        version=pending.version,
        notes=pending.notes,
        sha256=pending.sha256,
        staged_at=pending.staged_at,
        source=pending.source,
        files_count=pending.files_count,
    )


@router.post("/update/restart", response_model=SystemUpdateRestartResponse)
async def restart_for_update(
    request: Request,
    container: AppContainer = Depends(get_container),
) -> SystemUpdateRestartResponse:
    """Mark restart requested and shut down cleanly so the portable launcher applies the patch."""
    app_root = resolve_app_root(container.settings.myrag_app_root)
    pending = read_pending_update(app_root)
    if pending is None:
        raise InvalidInputError("Chưa có gói cập nhật nào được chuẩn bị sẵn")

    mark_restart_requested(app_root)
    portable = is_portable_install(app_root)
    restart_fn = getattr(request.app.state, "update_restart_callback", None)
    if callable(restart_fn):
        restart_fn()
        return SystemUpdateRestartResponse(
            restarting=True,
            portable=portable,
            message=f"Đang khởi động lại để áp dụng phiên bản {pending.version}…",
        )

    if portable:
        loop = asyncio.get_running_loop()
        loop.call_later(0.4, _trigger_graceful_restart)
        return SystemUpdateRestartResponse(
            restarting=True,
            portable=True,
            message=f"Đang áp dụng bản cập nhật {pending.version} và khởi động lại…",
        )

    return SystemUpdateRestartResponse(
        restarting=False,
        portable=False,
        message=(
            f"Đã chuẩn bị sẵn bản {pending.version}. "
            "Hãy khởi động lại ứng dụng bằng Start-MyRAG.bat để hoàn tất."
        ),
    )
