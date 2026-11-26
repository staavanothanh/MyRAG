"""Slice 3.2 TDD tests for MemoryManager (/memory 3 modes, dedup, supersession, memories.md)."""

from pathlib import Path

import pytest

from myrag.ai.system_one import SystemOneJudge
from myrag.db.store import LocalStore
from myrag.rag.memory_manager import MemoryManager
from tests.fakes import FakeEmbeddingAdapter, FakeLLMAdapter, FakeSystemOneAdapter


@pytest.mark.asyncio
async def test_memory_manager_slash_dedup_supersede_and_modes(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir(parents=True)
    store = LocalStore(tmp_path / "index" / "myrag.sqlite", embedding_dim=1024)
    await store.initialize()

    embedder = FakeEmbeddingAdapter()
    llm = FakeLLMAdapter(["User prefers VND integers in export reports."])

    def mem_scorer(state, questions):
        if "contains_durable_user_fact" in questions:
            return {"contains_durable_user_fact": 0.90}
        if "duplicates_existing" in questions:
            new_m = str(state["new_memory"]).lower()
            old_m = str(state["existing_memory"]).lower()
            if "usd" in new_m and "vnd" in old_m:
                return {
                    "duplicates_existing": 0.05,
                    "contradicts_existing": 0.85,
                    "supersedes_existing": 0.88,
                }
            if "exact duplicate" in new_m and "exact duplicate" in old_m:
                return {
                    "duplicates_existing": 0.95,
                    "contradicts_existing": 0.0,
                    "supersedes_existing": 0.0,
                }
            return {
                "duplicates_existing": 0.05,
                "contradicts_existing": 0.05,
                "supersedes_existing": 0.05,
            }
        return {}

    judge = SystemOneJudge(FakeSystemOneAdapter(mem_scorer))
    mgr = MemoryManager(store=store, embedder=embedder, judge=judge, llm=llm, vault_dir=vault)

    # 1. `/memory <content>` saves + exports Vault/.memory/memories.md
    sess = await store.create_session()
    out1 = await mgr.handle_slash_command(
        "/memory Exact duplicate rule currency VND", session_id=sess["id"], recent_messages=[]
    )
    assert out1.event_type == "saved"
    assert mgr.markdown_path.exists()
    assert "Exact duplicate rule currency VND" in mgr.markdown_path.read_text(encoding="utf-8")

    # 2. Duplicate skipped by System One
    out_dup = await mgr.handle_slash_command(
        "/memory Exact duplicate rule currency VND!", session_id=sess["id"], recent_messages=[]
    )
    assert out_dup.event_type == "duplicate"
    assert len(await store.list_memories(status="active")) == 1

    # 3. Superseding memory replaces old VND preference with USD
    out_sup = await mgr.handle_slash_command(
        "/memory Exact duplicate rule switch to USD", session_id=sess["id"], recent_messages=[]
    )
    assert out_sup.event_type == "superseded"
    active_mems = await store.list_memories(status="active")
    assert len(active_mems) == 1
    assert "USD" in active_mems[0]["content"]

    # 4. `/memory list` & `/memory forget <prefix>`
    listed = await mgr.handle_slash_command(
        "/memory list", session_id=sess["id"], recent_messages=[]
    )
    assert "USD" in listed.reply_text

    short_id = str(active_mems[0]["id"])[:8]
    forgot = await mgr.handle_slash_command(
        f"/memory forget {short_id}", session_id=sess["id"], recent_messages=[]
    )
    assert forgot.event_type == "forgotten"
    assert await store.list_memories(status="active") == []

    # 5. Post-turn modes: command_only -> 0 calls; suggest -> proposal; auto -> auto_saved
    s1_calls_before = len(judge.adapter.calls)  # type: ignore[attr-defined]
    assert (
        await mgr.evaluate_post_turn(
            query="q", answer="a", session_id=sess["id"], mode="command_only"
        )
        is None
    )
    assert len(judge.adapter.calls) == s1_calls_before  # type: ignore[attr-defined]

    sug = await mgr.evaluate_post_turn(
        query="Always format reports in VND", answer="Noted", session_id=sess["id"], mode="suggest"
    )
    assert sug is not None and sug["event_type"] == "suggested"

    auto_res = await mgr.evaluate_post_turn(
        query="Always format reports in VND", answer="Noted", session_id=sess["id"], mode="auto"
    )
    assert auto_res is not None and auto_res["event_type"] == "auto_saved"
    assert len(await store.list_memories(status="active")) == 1
