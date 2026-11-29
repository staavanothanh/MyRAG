"""Deterministic route timing and persisted aggregation without provider calls."""

from pathlib import Path

import pytest

from myrag.db.store import LocalStore
from myrag.rag.route_metrics import RouteTrace


def test_trace_separates_gate_choice_execution_and_first_token() -> None:
    clock = iter([10.0, 10.15, 10.5])
    trace = RouteTrace(clock=lambda: next(clock))
    trace.chot1_action = "retrieve"
    trace.chot1_route = "hybrid"
    trace.executed_route = "tabular"
    trace.executed_action = "retrieve"
    trace.planner_calls = 1
    trace.planner_latency_ms = 80.0
    trace.mark_first_token()
    data = trace.finish(outcome="completed")
    assert data["ttft_ms"] == pytest.approx(150.0)
    assert data["total_latency_ms"] == pytest.approx(500.0)
    assert data["chot1_route"] == "hybrid"
    assert data["executed_route"] == "tabular"
    assert data["planner_wasted_calls"] == 0


def test_no_token_has_no_ttft_and_unused_planner_is_explicit() -> None:
    trace = RouteTrace(clock=lambda: 10.0)
    trace.executed_action = "clarify"
    trace.planner_calls = 1
    data = trace.finish(outcome="completed")
    assert data["ttft_ms"] is None
    assert data["planner_wasted_calls"] == 1


@pytest.mark.asyncio
async def test_route_aggregation_does_not_inflate_system_one_calls(tmp_path: Path) -> None:
    store = LocalStore(tmp_path / "index.sqlite", embedding_dim=1024)
    await store.initialize()
    assert (await store.get_route_telemetry_summary())["routes"] == []
    for action, elapsed, ttft, calls in [
        ("direct", 100.0, 40.0, 0),
        ("direct", 300.0, 80.0, 0),
        ("clarify", 50.0, None, 1),
        ("retrieve", 500.0, 250.0, 1),
    ]:
        await store.log_route_telemetry(
            session_id=None,
            metadata={
                "executed_action": action,
                "executed_route": action,
                "chot1_action": "retrieve" if calls else action,
                "chot1_route": "hybrid",
                "total_latency_ms": elapsed,
                "ttft_ms": ttft,
                "planner_latency_ms": calls * 20.0,
                "planner_calls": calls,
                "planner_wasted_calls": int(action == "clarify"),
                "outcome": "completed",
            },
        )
    summary = await store.get_route_telemetry_summary()
    assert summary["total_requests"] == 4
    by_action = {item["action"]: item for item in summary["routes"]}
    assert by_action["direct"]["p95_latency_ms"] == 300.0
    assert by_action["direct"]["p95_ttft_ms"] == 80.0
    assert by_action["clarify"]["ttft_samples"] == 0
    assert by_action["clarify"]["p50_ttft_ms"] is None
    assert by_action["clarify"]["planner_wasted_calls"] == 1
    assert by_action["retrieve"]["planner_calls"] == 1
    assert (await store.get_telemetry_summary())["total_calls"] == 0
