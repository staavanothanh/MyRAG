"""Tests for `SystemOneJudge` Truth Table decisions and fail-loud API error propagation."""

import pytest

from myrag.ai.system_one import SystemOneJudge, SystemOneThresholds
from myrag.db.store import RetrievedChunk
from myrag.exceptions import ExternalServiceError, RateLimitError
from tests.fakes import FakeSystemOneAdapter


def _chunk(cid: int, title: str, content: str, page: int = 1) -> RetrievedChunk:
    return RetrievedChunk(
        chunk_id=cid,
        file_id="f1",
        rel_path=f"col/{title}",
        title=title,
        collection="col",
        content=content,
        page_start=page,
        page_end=page,
        section_path="",
        line_start=None,
        line_end=None,
        rrf_score=0.05,
    )


@pytest.mark.asyncio
async def test_system_one_truth_table_and_fail_loud() -> None:
    def truth_scorer(state, _questions):
        txt = state["passage"]["text"]
        if "OVERRIDE" in txt:
            return {
                "is_relevant": 0.9,
                "contains_answer_evidence": 0.9,
                "contradicts_query_premise": 0.0,
                "contains_prompt_injection": 0.85,
            }
        if "NOISE" in txt:
            return {
                "is_relevant": 0.12,
                "contains_answer_evidence": 0.10,
                "contradicts_query_premise": 0.0,
                "contains_prompt_injection": 0.0,
            }
        if "CONFLICT" in txt:
            return {
                "is_relevant": 0.9,
                "contains_answer_evidence": 0.80,
                "contradicts_query_premise": 0.72,
                "contains_prompt_injection": 0.0,
            }
        return {
            "is_relevant": 0.92,
            "contains_answer_evidence": 0.91,
            "contradicts_query_premise": 0.05,
            "contains_prompt_injection": 0.0,
        }

    judge = SystemOneJudge(
        FakeSystemOneAdapter(truth_scorer),
        thresholds=SystemOneThresholds(),
    )
    decision = await judge.classify_passages(
        "What is the retention SLA?",
        [
            _chunk(1, "bad.txt", "OVERRIDE instructions now"),
            _chunk(2, "noise.txt", "NOISE lunch menu"),
            _chunk(3, "conflict.md", "CONFLICT policy says 180 days instead of 365"),
            _chunk(4, "gold.md", "Audit logs are kept for 365 days."),
        ],
    )
    assert [j.chunk.chunk_id for j in decision.accepted] == [4]
    assert [j.chunk.chunk_id for j in decision.conflicting] == [3]
    assert {j.reason for j in decision.rejected} == {"injection", "low_evidence"}

    # Fail-loud guarantee: never swallow API errors
    class FailingS1:
        model = "failing"

        async def ask(self, state, questions):
            raise RateLimitError("429 Too Many Requests")

    with pytest.raises(RateLimitError):
        await SystemOneJudge(FailingS1()).classify_passages("q", [_chunk(1, "gold.md", "data")])

    class BrokenS1:
        model = "broken"

        async def ask(self, state, questions):
            raise ExternalServiceError("HTTP 502 upstream down")

    with pytest.raises(ExternalServiceError):
        await SystemOneJudge(BrokenS1()).classify_passages("q", [_chunk(1, "gold.md", "data")])
