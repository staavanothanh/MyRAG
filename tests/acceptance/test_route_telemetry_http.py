"""HTTP telemetry reflects real stream traces without inflating model call counts."""

import asyncio
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from myrag.api.dependencies import get_container
from myrag.api.routers.chat import router as chat_router
from myrag.api.routers.telemetry import router as telemetry_router
from tests.acceptance.test_full_doc_stream_coverage import make_container


def test_route_http_summary_after_real_chat_stream(tmp_path):
    container, session, _llm = asyncio.run(
        make_container(tmp_path, 1, "Answer [manual.pdf | Trang 1].")
    )
    app = FastAPI()
    app.include_router(chat_router)
    app.include_router(telemetry_router)
    app.dependency_overrides[get_container] = lambda: container
    with TestClient(app) as client:
        before = client.get("/api/telemetry/routes")
        assert before.status_code == 200
        assert before.json() == {"days": 30, "total_requests": 0, "routes": []}
        response = client.post(
            "/api/chat/stream", json={"session_id": session["id"], "query": "Count all items"}
        )
        assert response.status_code == 200
        assert "event: done" in response.text
        summary = client.get("/api/telemetry/routes?days=1")
        assert summary.status_code == 200
        body = summary.json()
        assert body["days"] == body["total_requests"] == 1
        (route,) = body["routes"]
        assert route["action"] == "retrieve"
        assert route["count"] == route["completed"] == route["ttft_samples"] == 1
        assert route["incomplete"] == route["planner_wasted_calls"] == 0
        assert route["planner_calls"] == 1
        for key in (
            "p50_latency_ms",
            "p95_latency_ms",
            "p50_ttft_ms",
            "p95_ttft_ms",
            "p50_planner_ms",
            "p95_planner_ms",
        ):
            assert isinstance(route[key], (int, float)) and route[key] >= 0
        assert "Count all items" not in summary.text
        assert "manual.pdf" not in summary.text
        assert "Answer" not in summary.text
        for days in [0, 366, "invalid"]:
            assert client.get(f"/api/telemetry/routes?days={days}").status_code == 422

    async def check_model_counts():
        s1 = await container.store.get_telemetry_summary()
        assert s1["total_calls"] > 0
        assert all(row["gate"] != "route_request" for row in s1["recent_rows"])

    asyncio.run(check_model_counts())


def test_route_http_keeps_missing_and_failed_samples_honest(tmp_path):
    async def seed():
        container, _session, _llm = await make_container(tmp_path, 1, "Unused")
        for action, outcome, elapsed, ttft in [
            ("direct", "completed", 30, 10),
            ("direct", "failed", 9999, None),
            ("clarify", "incomplete", 9000, None),
        ]:
            await container.store.log_route_telemetry(
                session_id=None,
                metadata={
                    "executed_action": action,
                    "outcome": outcome,
                    "total_latency_ms": elapsed,
                    "ttft_ms": ttft,
                    "planner_calls": 0,
                    "planner_wasted_calls": 0,
                },
            )
        return SimpleNamespace(store=container.store)

    container = asyncio.run(seed())
    app = FastAPI()
    app.include_router(telemetry_router)
    app.dependency_overrides[get_container] = lambda: container
    with TestClient(app) as client:
        response = client.get("/api/telemetry/routes")
    assert response.status_code == 200
    assert response.json()["total_requests"] == 3
    routes = {r["action"]: r for r in response.json()["routes"]}
    assert routes["direct"]["count"] == 2
    assert routes["direct"]["p95_latency_ms"] == 30
    assert routes["direct"]["incomplete"] == 1
    assert routes["clarify"]["p50_latency_ms"] is None
    assert routes["clarify"]["p95_ttft_ms"] is None
