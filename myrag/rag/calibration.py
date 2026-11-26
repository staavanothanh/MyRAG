"""Deterministic System One threshold calibration diagnostics from telemetry history."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from myrag.ai.system_one import SystemOneThresholds


def _clamp(val: float, low: float, high: float) -> float:
    return round(min(high, max(low, val)), 2)


def analyze_telemetry_and_recommend(
    summary: dict[str, Any],
    recent_rows: list[dict[str, Any]],
    current: SystemOneThresholds,
) -> dict[str, Any]:
    """Analyze telemetry metrics and recommend calibrated System One thresholds."""
    gates_map = {str(g["gate"]): g for g in (summary.get("gates") or [])}
    diagnostics: list[str] = []
    rec = SystemOneThresholds(**asdict(current))
    sample_size = int(summary.get("total_calls", 0))

    if sample_size == 0:
        diagnostics.append(
            "Chưa có dữ liệu telemetry trong kỳ; "
            "giữ nguyên ngưỡng mặc định đã hiệu chuẩn từ Phase 0e."
        )
        return {
            "recommended_thresholds": asdict(rec),
            "diagnostics": diagnostics,
            "sample_size": 0,
        }

    chot2_init = gates_map.get("chot2_initial")
    chot2_retry = gates_map.get("chot2_retry")
    if chot2_init and int(chot2_init["count"]) >= 3:
        retry_ratio = int(chot2_retry["count"]) / int(chot2_init["count"]) if chot2_retry else 0.0
        accept_rate = float(chot2_init["accept_rate"])
        if retry_ratio >= 0.40 or accept_rate < 0.15:
            rec.relevance = _clamp(rec.relevance - 0.05, 0.20, 0.70)
            rec.evidence = _clamp(rec.evidence - 0.05, 0.20, 0.70)
            diagnostics.append(
                f"Tỷ lệ kích hoạt retry Chốt 2 cao ({retry_ratio:.0%}) hoặc tỷ lệ chấp nhận thấp "
                f"({accept_rate:.0%}): đề xuất nới nhẹ ngưỡng relevance={rec.relevance} "
                f"và evidence={rec.evidence}."
            )
        if float(chot2_init["p95_latency_ms"]) > 1500.0:
            diagnostics.append(
                f"Độ trễ p95 của Chốt 2 là {chot2_init['p95_latency_ms']} ms (> 1500 ms); "
                "cân nhắc giảm kích thước batch hoặc kiểm tra kết nối Decision Model."
            )

    chot3_rows = list(
        summary.get("chot3_recent") or [r for r in recent_rows if r.get("gate") == "chot3_verifier"]
    )
    if len(chot3_rows) >= 3:
        caution_count = sum(
            1
            for r in chot3_rows
            if str((r.get("metadata") or {}).get("status", "")) == "caution"
            or float((r.get("metadata") or {}).get("risk", 0.0)) > current.verification_risk_max
        )
        caution_rate = caution_count / len(chot3_rows)
        if caution_rate >= 0.30:
            rec.evidence = _clamp(rec.evidence + 0.05, 0.20, 0.70)
            diagnostics.append(
                f"Tỷ lệ câu trả lời bị gắn cờ Caution ở Chốt 3 đạt {caution_rate:.0%}: "
                f"đề xuất siết ngưỡng evidence lên {rec.evidence} để giảm bằng chứng yếu."
            )

    if not diagnostics:
        diagnostics.append(
            "Các chỉ số độ trễ và tỷ lệ lọc System One đang ổn định trong vùng tối ưu."
        )

    return {
        "recommended_thresholds": asdict(rec),
        "diagnostics": diagnostics,
        "sample_size": sample_size,
    }
