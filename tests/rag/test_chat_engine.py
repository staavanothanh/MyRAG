"""Tests for `UnifiedChatRAG` streaming pipeline, zero-token abstention, and slash commands."""

from pathlib import Path

import pytest

from myrag.ai.system_one import SystemOneJudge
from myrag.db.store import LocalStore
from myrag.rag.chat_engine import UnifiedChatRAG
from myrag.utils.chunking import ChunkSpec
from tests.fakes import (
    FakeEmbeddingAdapter,
    FakeLLMAdapter,
    FakeSystemOneAdapter,
    deterministic_vector,
)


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
