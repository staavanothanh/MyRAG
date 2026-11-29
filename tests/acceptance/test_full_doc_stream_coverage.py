"""Full-doc synthesis, verification SSE and persisted evidence share one coverage truth."""

import asyncio
import json
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from myrag.ai.system_one import SystemOneJudge
from myrag.api.dependencies import get_container
from myrag.api.routers.chat import router
from myrag.db.store import LocalStore
from myrag.rag.chat_engine import UnifiedChatRAG
from myrag.rag.query_planner import QueryPlanner
from myrag.rag.verifier import AnswerVerifier
from myrag.utils.chunking import ChunkSpec
from tests.fakes import FakeEmbeddingAdapter, FakeLLMAdapter, FakeSystemOneAdapter


class FullDocLLM(FakeLLMAdapter):
    def __init__(self, answer):
        super().__init__([answer])
        self.synthesis_messages = []

    async def complete(self, messages, **kwargs):
        self.calls.append(messages)
        return json.dumps(
            {
                "standalone_query": "Count all items in manual.pdf",
                "mode": "full_doc",
                "intent": "count",
                "target_files": ["manual.pdf"],
                "target_sheets": [],
            }
        )

    async def stream_complete(self, messages, **kwargs):
        self.synthesis_messages.append(messages)
        for token in self.reply_tokens:
            yield token


async def make_container(tmp_path, count, answer):
    store = LocalStore(tmp_path / "myrag.sqlite", embedding_dim=1024)
    await store.initialize()
    embedder = FakeEmbeddingAdapter()
    chunks = [
        ChunkSpec(
            chunk_index=p - 1,
            content=f"evidence-marker-{p:02d}: item value = 10.",
            token_count=12,
            page_start=p,
            page_end=p,
            section_path=f"Page {p}",
            line_start=None,
            line_end=None,
        )
        for p in range(1, count + 1)
    ]
    await store.upsert_vault_file_with_chunks(
        rel_path="docs/manual.pdf",
        collection="docs",
        title="manual.pdf",
        file_ext=".pdf",
        sha256="fixture-hash",
        size_bytes=100,
        mtime_ns=1,
        track="track_b",
        status="indexed",
        status_message="",
        chunks=chunks,
        embeddings=await embedder.embed([c.content for c in chunks]),
    )
    session = await store.create_session()
    llm = FullDocLLM(answer)
    adapter = FakeSystemOneAdapter(
        lambda _state, _questions: {
            "needs_retrieval": 0.99,
            "query_ambiguous": 0.01,
            "needs_text_chunks": 0.99,
            "contains_prompt_injection": 0.01,
            "answerable": 0.99,
            "declines": 0.01,
            "supported": 0.99,
            "citation_supports_claim": 0.99,
        }
    )
    judge = SystemOneJudge(adapter)
    rag = UnifiedChatRAG(
        store=store,
        embedder=embedder,
        llm=llm,
        judge=judge,
        query_planner=QueryPlanner(llm=llm),
        verifier=AnswerVerifier(store=store, judge=judge),
    )
    return SimpleNamespace(store=store, chat_rag=rag), session, llm


def parse_sse(text):
    events = []
    for block in text.strip().split("\n\n"):
        lines = block.splitlines()
        name = next(line[7:] for line in lines if line.startswith("event: "))
        payload = next(line[6:] for line in lines if line.startswith("data: "))
        events.append((name, json.loads(payload)))
    return events


@pytest.mark.parametrize("count", [1, 20], ids=["complete", "sparse-citation-partial"])
def test_full_doc_sse_and_persistence_account_for_all_used_evidence(tmp_path, count):
    answer = "There are 999 items [manual.pdf | Trang 1]."
    container, session, llm = asyncio.run(make_container(tmp_path, count, answer))
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_container] = lambda: container
    with TestClient(app) as client:
        response = client.post(
            "/api/chat/stream",
            json={
                "session_id": session["id"],
                "query": "Count all items in manual.pdf",
            },
        )
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        events = parse_sse(response.text)
        assert not [e for e in events if e[0] == "error"]
        assert next(data for name, data in events if name == "done")["abstained"] is False
        report = next(data for name, data in events if name == "verification")
        messages_response = client.get(f"/api/chat/sessions/{session['id']}/messages")
        assert messages_response.status_code == 200
        saved = next(m for m in messages_response.json() if m["role"] == "assistant")
        assert saved["metadata"]["verification"] == report
        assert saved["metadata"]["total_doc_chunks"] == count
        synthesis = "\n".join(m["content"] for m in llm.synthesis_messages[0])
        assert all(f"evidence-marker-{p:02d}" in synthesis for p in range(1, count + 1))
        coverage = report["coverage"]
        assert coverage["total"] == count, (
            "Citation sampling must not shrink verification denominator"
        )
        assert coverage["checked"] == min(count, 16)
        assert report["status"] == ("caution" if count > 16 else "verified")


@pytest.mark.parametrize(
    "verification",
    [
        {"status": "verified", "risk": 0.01, "reason": "legacy"},
        {
            "status": "caution",
            "risk": 0.01,
            "reason": "partial",
            "coverage": {
                "checked": 16,
                "total": 20,
                "answer_checked_chars": 30,
                "answer_total_chars": 30,
            },
        },
    ],
)
def test_message_api_preserves_legacy_and_partial_verification(tmp_path, verification):
    async def seed():
        store = LocalStore(tmp_path / "messages.sqlite", embedding_dim=1024)
        await store.initialize()
        session = await store.create_session()
        await store.add_message(
            session_id=session["id"],
            role="assistant",
            content="Fixture answer",
            metadata={"verification": verification},
            citations=[],
        )
        return store, session

    store, session = asyncio.run(seed())
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_container] = lambda: SimpleNamespace(store=store)
    with TestClient(app) as client:
        response = client.get(f"/api/chat/sessions/{session['id']}/messages")
    assert response.status_code == 200
    assert response.json()[0]["metadata"]["verification"] == verification
    if "coverage" not in verification:
        assert "coverage" not in response.json()[0]["metadata"]["verification"]
