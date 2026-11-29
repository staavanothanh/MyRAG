"""System One telemetry inspection and threshold calibration endpoints."""

from dataclasses import asdict

from fastapi import APIRouter, Depends, Query

from myrag.ai.system_one import SystemOneThresholds, resolve_runtime_thresholds
from myrag.api.dependencies import AppContainer, get_container
from myrag.api.schemas import (
    CalibrationApplyResponse,
    S1ThresholdsSchema,
    TelemetryGateStats,
    TelemetrySummaryResponse,
)
from myrag.rag.calibration import analyze_telemetry_and_recommend

router = APIRouter(prefix="/api/telemetry", tags=["telemetry"])


def _active_thresholds(container: AppContainer, stored: dict[str, object]) -> SystemOneThresholds:
    cfg = container.settings
    return resolve_runtime_thresholds(
        stored.get("s1_thresholds"),
        base=container.judge.thresholds,
        env_overrides={
            "injection": cfg.myrag_s1_injection_threshold,
            "relevance": cfg.myrag_s1_relevance_threshold,
            "evidence": cfg.myrag_s1_evidence_threshold,
            "contradiction": cfg.myrag_s1_contradiction_threshold,
        },
    )


@router.get("/summary", response_model=TelemetrySummaryResponse)
async def get_telemetry_summary(
    days: int = Query(default=30, ge=1, le=365),
    container: AppContainer = Depends(get_container),
) -> TelemetrySummaryResponse:
    """Return aggregated System One latency/accept metrics and calibration suggestions."""
    summary = await container.store.get_telemetry_summary(days=days)
    stored = await container.store.get_all_settings()
    current = _active_thresholds(container, stored)
    rec = analyze_telemetry_and_recommend(summary, summary["recent_rows"], current)
    return TelemetrySummaryResponse(
        days=int(summary["days"]),
        total_calls=int(summary["total_calls"]),
        gates=[TelemetryGateStats(**g) for g in summary["gates"]],
        recent_rows=summary["recent_rows"],
        active_thresholds=S1ThresholdsSchema(**asdict(current)),
        recommended_thresholds=S1ThresholdsSchema(**rec["recommended_thresholds"]),
        diagnostics=list(rec["diagnostics"]),
    )


@router.get("/routes")
async def get_route_telemetry(
    days: int = Query(default=30, ge=1, le=365),
    container: AppContainer = Depends(get_container),
) -> dict[str, object]:
    """Return request p50/p95, TTFT and planner usage, separate from System One calls."""
    return await container.store.get_route_telemetry_summary(days=days)


@router.post("/apply-calibration", response_model=CalibrationApplyResponse)
async def apply_telemetry_calibration(
    payload: S1ThresholdsSchema,
    container: AppContainer = Depends(get_container),
) -> CalibrationApplyResponse:
    """Persist calibrated System One thresholds to `app_settings['s1_thresholds']`."""
    dumped = payload.model_dump()
    await container.store.update_settings({"s1_thresholds": dumped})
    return CalibrationApplyResponse(
        applied_thresholds=payload,
        message="Đã cập nhật bộ ngưỡng System One vào cài đặt hệ thống.",
    )
