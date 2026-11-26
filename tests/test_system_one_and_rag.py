"""Tests for SystemOneJudge Truth Table, fail-loud contract, and UnifiedChatRAG pipeline."""

from pathlib import Path

import pytest

from myrag.ai.system_one import SystemOneJudge, SystemOneThresholds
from myrag.db.store import LocalStore, RetrievedChunk
from myrag.exceptions import ExternalServiceError, RateLimitError
from myrag.rag.chat_engine import UnifiedChatRAG
from myrag.utils.chunking import ChunkSpec
from tests.fakes import (
    FakeEmbeddingAdapter,
    FakeLLMAdapter,
    FakeSystemOneAdapter,
    deterministic_vector,
)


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


@pytest.mark.asyncio
async def test_unified_chat_rag_happy_retry_abstain_and_slash(tmp_path: Path) -> None:
    store = LocalStore(tmp_path / "myrag.sqlite", embedding_dim=1024)
    await store.initialize()

    await store.upsert_vault_file_with_chunks(
        rel_path="policies/policy.md",
        collection="policies",
        title="policy.md",
        file_ext=".md",
        sha256="h1",
        size_bytes=100,
        mtime_ns=1,
        track="track_c",
        status="indexed",
        status_message="",
        chunks=[
            ChunkSpec(
                chunk_index=0,
                content="All API signing keys rotate every 90 days automatically.",
                token_count=10,
                page_start=None,
                page_end=None,
                section_path="Security",
                line_start=1,
                line_end=4,
            ),
            ChunkSpec(
                chunk_index=1,
                content="Unused filler paragraph about office snacks.",
                token_count=8,
                page_start=None,
                page_end=None,
                section_path="Snacks",
                line_start=5,
                line_end=7,
            ),
        ],
        embeddings=[
            deterministic_vector("rotate keys 90 days"),
            deterministic_vector("office snacks"),
        ],
    )

    embedder = FakeEmbeddingAdapter()
    llm = FakeLLMAdapter(["API keys rotate every 90 days [policy.md | Dòng 1-4]."])
    judge = SystemOneJudge(FakeSystemOneAdapter())
    rag = UnifiedChatRAG(
        store=store, embedder=embedder, judge=judge, llm=llm, initial_top_k=1, retry_top_k=5
    )

    session = await store.create_session()
    events = [
        evt
        async for evt in rag.stream_answer(
            session_id=session["id"],
            user_query="rotate keys 90 days",
            collections=["policies"],
        )
    ]
    evt_names = [e.event for e in events]
    assert "status" in evt_names
    assert "token" in evt_names
    assert "citations" in evt_names
    assert evt_names[-1] == "done"
    cit_event = next(e for e in events if e.event == "citations")
    assert cit_event.data["citations"][0]["label"] == "policy.md | Dòng 1-4"
    assert len(llm.calls) == 1

    # Zero-token safe abstention when System One rejects all passages
    llm_calls_before = len(llm.calls)
    reject_all_judge = SystemOneJudge(
        FakeSystemOneAdapter(
            lambda _s, q: (
                {
                    "needs_retrieval": 0.90,
                    "query_ambiguous": 0.05,
                    "prefers_tabular_lookup": 0.0,
                    "needs_text_chunks": 0.90,
                }
                if "needs_retrieval" in q
                else {
                    "is_relevant": 0.1,
                    "contains_answer_evidence": 0.1,
                    "contradicts_query_premise": 0.0,
                    "contains_prompt_injection": 0.0,
                }
            )
        )
    )
    rag_abstain = UnifiedChatRAG(
        store=store,
        embedder=embedder,
        judge=reject_all_judge,
        llm=llm,
        initial_top_k=1,
        retry_top_k=5,
    )
    abstain_events = [
        evt
        async for evt in rag_abstain.stream_answer(
            session_id=session["id"],
            user_query="unknown topic outside vault",
        )
    ]
    assert len(llm.calls) == llm_calls_before  # LLM was NEVER called
    assert abstain_events[-1].data["abstained"] is True

    # Slash-command interception uses 0 embedding/S1/LLM calls
    emb_before = len(embedder.calls)
    slash_events = [
        evt
        async for evt in rag.stream_answer(
            session_id=session["id"],
            user_query="/memory save preference",
        )
    ]
    assert len(embedder.calls) == emb_before
    assert len(llm.calls) == llm_calls_before
    assert slash_events[-1].data["slash_command"] == "/memory"
