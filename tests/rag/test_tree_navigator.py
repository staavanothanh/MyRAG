"""Tests for `TreeNavigator` hierarchical section selection and `structured_doc_tree` RAG route."""

from pathlib import Path

import pytest

from myrag.ai.system_one import SystemOneJudge
from myrag.db.store import LocalStore
from myrag.exceptions import ExternalServiceError
from myrag.ingest.doc_tree import build_document_tree
from myrag.rag.chat_engine import UnifiedChatRAG
from myrag.rag.tree_navigator import TreeNavigator
from myrag.rag.verifier import AnswerVerifier
from myrag.utils.chunking import ChunkSpec, TextBlock
from tests.fakes import (
    FakeEmbeddingAdapter,
    FakeLLMAdapter,
    FakeSystemOneAdapter,
)


class _BrokenNodeAdapter(FakeSystemOneAdapter):
    async def ask(self, state, questions):
        if "node_likely_contains_answer" in questions:
            raise ExternalServiceError("System One down during tree scoring")
        return await super().ask(state, questions)


@pytest.mark.asyncio
async def test_tree_navigator_and_structured_route_end_to_end(tmp_path: Path) -> None:
    store = LocalStore(tmp_path / "index" / "myrag.sqlite", embedding_dim=1024)
    await store.initialize()

    blocks = [
        TextBlock(
            text="# Chapter 1 Introduction\nCompany history and vision.", page_start=1, page_end=1
        ),
        TextBlock(
            text="# Chapter 2 Incident SLA\nCritical P1 incidents require 15-minute escalation.",
            page_start=8,
            page_end=8,
        ),
        TextBlock(
            text="# Appendix B Fees\nLate audit fee is 500 USD per occurrence.",
            page_start=15,
            page_end=15,
        ),
    ]
    chunks = [
        ChunkSpec(
            chunk_index=idx,
            content=blk.text,
            token_count=12,
            page_start=blk.page_start,
            page_end=blk.page_end,
            section_path=f"Trang {blk.page_start}",
            line_start=None,
            line_end=None,
        )
        for idx, blk in enumerate(blocks)
    ]
    embedder = FakeEmbeddingAdapter()
    vecs = await embedder.embed([c.content for c in chunks])
    file_id = await store.upsert_vault_file_with_chunks(
        rel_path="ops/handbook.pdf",
        collection="ops",
        title="handbook.pdf",
        file_ext=".pdf",
        sha256="sh-handbook",
        size_bytes=1200,
        mtime_ns=1,
        track="track_b",
        status="indexed",
        status_message="",
        chunks=chunks,
        embeddings=vecs,
    )
    tree = build_document_tree(rel_path="ops/handbook.pdf", title="handbook.pdf", blocks=blocks)
    assert tree is not None
    await store.upsert_document_tree(
        file_id=file_id,
        rel_path="ops/handbook.pdf",
        collection="ops",
        title="handbook.pdf",
        node_count=tree.node_count,
        max_depth=tree.max_depth,
        tree_dict=tree.to_dict(),
    )

    # 1. TreeNavigator selects the right section chunk
    judge = SystemOneJudge(FakeSystemOneAdapter())
    nav = TreeNavigator(store=store, judge=judge)
    found = await nav.navigate("What is the escalation SLA for P1 incidents?")
    assert any("15-minute" in ch.content and ch.page_start == 8 for ch in found)

    # 2. Fail-loud contract on System One error
    broken_nav = TreeNavigator(store=store, judge=SystemOneJudge(_BrokenNodeAdapter()))
    with pytest.raises(ExternalServiceError):
        await broken_nav.navigate("What is the escalation SLA?")

    # 3. UnifiedChatRAG structured_doc_tree route end-to-end
    def _route_scorer(_state, questions):
        if "needs_retrieval" in questions:
            return {
                "needs_retrieval": 0.95,
                "query_ambiguous": 0.05,
                "prefers_tabular_lookup": 0.05,
                "prefers_structured_tree": 0.92,
                "needs_text_chunks": 0.88,
            }
        if "node_likely_contains_answer" in questions:
            return {"node_likely_contains_answer": 0.92}
        if "supported" in questions:
            return {
                "answerable": 0.95,
                "declines": 0.02,
                "supported": 0.94,
                "citation_supports_claim": 0.93,
            }
        return {
            "is_relevant": 0.90,
            "contains_answer_evidence": 0.90,
            "contradicts_query_premise": 0.05,
            "contains_prompt_injection": 0.02,
        }

    tree_judge = SystemOneJudge(FakeSystemOneAdapter(_route_scorer))
    rag = UnifiedChatRAG(
        store=store,
        embedder=embedder,
        judge=tree_judge,
        llm=FakeLLMAdapter(
            ["Critical P1 incidents require 15-minute escalation [handbook.pdf | Trang 8]."]
        ),
        verifier=AnswerVerifier(judge=tree_judge, store=store),
        tree_navigator=TreeNavigator(store=store, judge=tree_judge),
    )
    sess = await store.create_session("Tree session", ["ops"])
    events = [
        ev
        async for ev in rag.stream_answer(
            session_id=sess["id"],
            user_query="What is the escalation SLA for P1 incidents in Chapter 2?",
            collections=["ops"],
        )
    ]
    cit_ev = next(e for e in events if e.event == "citations")
    assert any(c["page_start"] == 8 for c in cit_ev.data["citations"])
    ver_ev = next(e for e in events if e.event == "verification")
    assert ver_ev.data["status"] == "verified"

    telemetry = await store.list_sessions()
    assert len(telemetry) == 1
