"""Request telemetry records public routing outcomes without extra AI calls."""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from myrag.ai.system_one import SystemOneJudge
from myrag.exceptions import ExternalServiceError
from myrag.rag.chat_engine import ChatStreamEvent, UnifiedChatRAG
from myrag.rag.query_planner import QueryPlan
from tests.acceptance.test_full_doc_stream_coverage import make_container
from tests.fakes import FakeSystemOneAdapter


@pytest.mark.asyncio
@pytest.mark.parametrize("action", ["direct", "clarify", "retrieve"])
async def test_public_stream_persists_one_trace_per_action(tmp_path, action):
    container, session, llm = await make_container(tmp_path, 20, "Answer [manual.pdf | Trang 1].")
    rag = container.chat_rag
    if action != "retrieve":
        rag.judge = SystemOneJudge(
            FakeSystemOneAdapter(
                lambda _s, _q: {
                    "needs_retrieval": 0.01 if action == "direct" else 0.99,
                    "query_ambiguous": 0.99 if action == "clarify" else 0.01,
                    "needs_text_chunks": 0.99,
                }
            )
        )
    events = [e async for e in rag.stream_answer(session_id=session["id"], user_query="Question")]
    assert events[-1].event == "done"
    summary = await container.store.get_route_telemetry_summary()
    assert summary["total_requests"] == 1
    record = summary["routes"][0]
    assert record["action"] == action
    assert record["completed"] == 1
    assert record["ttft_samples"] == 1
    assert record["planner_calls"] == int(action == "retrieve")
    assert record["planner_wasted_calls"] == 0
    assert record["p50_latency_ms"] >= record["p50_ttft_ms"] >= 0
    logs = await container.store.list_system_one_telemetry()
    trace = next(item["metadata"] for item in logs if item["gate"] == "route_request")
    assert trace["chot1_action"] == action
    assert trace["executed_route"] == ("full_doc" if action == "retrieve" else action)
    if action == "retrieve":
        assert trace["citation_count"] == 20
        payload = next(e.data["citations"] for e in events if e.event == "citations")
        expected_bytes = len(json.dumps(payload, ensure_ascii=False).encode())
        assert trace["citation_payload_bytes"] == expected_bytes
    assert len(llm.synthesis_messages) == int(action != "clarify")


@pytest.mark.asyncio
async def test_planner_refusal_records_changed_action_and_unused_call(tmp_path):
    container, session, _ = await make_container(tmp_path, 1, "Answer")
    container.chat_rag.query_planner = SimpleNamespace(
        plan=AsyncMock(
            return_value=QueryPlan(
                standalone_query="Question", reasoning="unknown target", invalid_target=True
            )
        )
    )
    events = [
        e
        async for e in container.chat_rag.stream_answer(
            session_id=session["id"], user_query="Question"
        )
    ]
    assert events[-1].data["route"] == "clarify"
    record = (await container.store.get_route_telemetry_summary())["routes"][0]
    assert record["action"] == "clarify"
    assert record["planner_calls"] == record["planner_wasted_calls"] == 1


@pytest.mark.asyncio
async def test_stream_failure_and_close_are_not_completed_samples():
    class BrokenRAG(UnifiedChatRAG):
        async def _stream_answer(self, **kwargs):
            yield ChatStreamEvent("status", {"message": "Working"})
            raise ExternalServiceError("Provider failed")

    rag = object.__new__(BrokenRAG)
    rag.store = SimpleNamespace(log_route_telemetry=AsyncMock())
    with pytest.raises(ExternalServiceError):
        _ = [e async for e in rag.stream_answer(session_id="s", user_query="Question")]
    metadata = rag.store.log_route_telemetry.await_args.kwargs["metadata"]
    assert metadata["outcome"] != "completed"
    assert metadata["ttft_ms"] is None
    rag.store.log_route_telemetry.reset_mock()
    stream = rag.stream_answer(session_id="s", user_query="Question")
    await anext(stream)
    await stream.aclose()
    rag.store.log_route_telemetry.assert_awaited_once()
    assert rag.store.log_route_telemetry.await_args.kwargs["metadata"]["outcome"] == "incomplete"
