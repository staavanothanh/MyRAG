"""Tests for telemetry aggregation, calibration recommendations, and telemetry/tree APIs."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from myrag.ai.system_one import SystemOneJudge, SystemOneThresholds
from myrag.api.dependencies import AppContainer
from myrag.api.main import create_app
from myrag.config import MyRAGSettings
from myrag.db.store import LocalStore
from myrag.db.tabular_store import TabularStore
from myrag.ingest.doc_tree import build_document_tree
from myrag.ingest.gdrive_mirror import GoogleDriveMirror
from myrag.ingest.vault_sync import LocalFolderConnector, VaultSync
from myrag.rag.calibration import analyze_telemetry_and_recommend
from myrag.rag.chat_engine import UnifiedChatRAG
from myrag.rag.conflict_resolver import ConflictResolver
from myrag.rag.memory_manager import MemoryManager
from myrag.rag.tree_navigator import TreeNavigator
from myrag.utils.chunking import ChunkSpec, TextBlock
from tests.fakes import (
    FakeEmbeddingAdapter,
    FakeLLMAdapter,
    FakeSystemOneAdapter,
    deterministic_vector,
)


@pytest.mark.asyncio
async def test_calibration_diagnostics_and_store_summary(tmp_path: Path) -> None:
    store = LocalStore(tmp_path / "index" / "myrag.sqlite", embedding_dim=1024)
    await store.initialize()

    # Empty telemetry keeps defaults cleanly
    empty_sum = await store.get_telemetry_summary(days=30)
    empty_rec = analyze_telemetry_and_recommend(
        empty_sum, empty_sum["recent_rows"], SystemOneThresholds()
    )
    assert empty_rec["sample_size"] == 0
    assert empty_rec["recommended_thresholds"]["relevance"] == 0.30

    # High Chốt 2 retry ratio + slow latency triggers downward nudge & latency note
    for i in range(4):
        await store.log_system_one_telemetry(
            session_id="s1",
            query=f"q{i}",
            gate="chot2_initial",
            model="fake/clef",
            candidate_count=10,
            accepted_count=1,
            conflicting_count=0,
            rejected_count=9,
            latency_ms=1700.0 if i == 0 else 250.0,
        )
    for i in range(2):
        await store.log_system_one_telemetry(
            session_id="s1",
            query=f"q{i}",
            gate="chot2_retry",
            model="fake/clef",
            candidate_count=20,
            accepted_count=2,
            conflicting_count=0,
            rejected_count=18,
            latency_ms=300.0,
        )

    summary = await store.get_telemetry_summary(days=30)
    assert summary["total_calls"] == 6
    rec = analyze_telemetry_and_recommend(summary, summary["recent_rows"], SystemOneThresholds())
    assert rec["recommended_thresholds"]["relevance"] == 0.25
    assert rec["recommended_thresholds"]["evidence"] == 0.25
    assert any("retry" in d.lower() for d in rec["diagnostics"])
    assert any("1500" in d for d in rec["diagnostics"])


def test_telemetry_security_and_tree_api_endpoints(tmp_path: Path) -> None:
    vault_dir = tmp_path / "vault"
    index_dir = tmp_path / "index"
    vault_dir.mkdir(parents=True, exist_ok=True)
    cfg = MyRAGSettings(
        LLM_API_KEY="fake-llm",
        DECISION_MODEL_API_KEY="fake-s1",
        EMBEDDING_MODEL_API_KEY="fake-emb",
        MYRAG_VAULT_DIR=vault_dir,
        MYRAG_INDEX_DIR=index_dir,
        MYRAG_REMOTE_ACCESS_MODE="lan_tailscale",
    )
    store = LocalStore(cfg.sqlite_path, embedding_dim=1024)
    tstore = TabularStore(cfg.duckdb_path)
    embedder = FakeEmbeddingAdapter()
    llm = FakeLLMAdapter()
    judge = SystemOneJudge(FakeSystemOneAdapter())
    vault_sync = VaultSync(
        connector=LocalFolderConnector(vault_dir),
        store=store,
        embedder=embedder,
        tabular_store=tstore,
        index_dir=index_dir,
    )
    mem_mgr = MemoryManager(
        store=store, embedder=embedder, judge=judge, llm=llm, vault_dir=vault_dir
    )
    conf_res = ConflictResolver(store=store, vault_sync=vault_sync, embedder=embedder, judge=judge)
    gdrive_mirror = GoogleDriveMirror(
        client=object(),  # type: ignore[arg-type]
        store=store,
        vault_sync=vault_sync,
        vault_dir=vault_dir,
    )
    container = AppContainer(
        settings=cfg,
        store=store,
        tabular_store=tstore,
        embedder=embedder,
        llm=llm,
        judge=judge,
        vault_sync=vault_sync,
        memory_manager=mem_mgr,
        conflict_resolver=conf_res,
        gdrive_mirror=gdrive_mirror,
        chat_rag=UnifiedChatRAG(
            store=store,
            embedder=embedder,
            judge=judge,
            llm=llm,
            tree_navigator=TreeNavigator(store=store, judge=judge),
        ),
    )

    with TestClient(create_app(container)) as client:
        sec = client.get("/api/settings/security")
        assert sec.status_code == 200
        sec_body = sec.json()
        assert sec_body["remote_access_mode"] == "lan_tailscale"
        assert sec_body["app_password_strong"] is False
        assert len(sec_body["warnings"]) >= 1

        tel = client.get("/api/telemetry/summary?days=30")
        assert tel.status_code == 200
        assert tel.json()["active_thresholds"]["tree_node"] == 0.30

        applied = client.post(
            "/api/telemetry/apply-calibration",
            json={
                "injection": 0.65,
                "relevance": 0.25,
                "evidence": 0.25,
                "contradiction": 0.50,
                "image_visual": 0.50,
                "needs_retrieval": 0.30,
                "query_ambiguous": 0.70,
                "verification_risk_max": 0.35,
                "tree_node": 0.35,
            },
        )
        assert applied.status_code == 200
        assert client.get("/api/settings").json()["s1_thresholds"]["tree_node"] == 0.35

        # Missing tree -> 404, after insert -> 200
        assert client.get("/api/vault/trees/nonexistent").status_code == 404

        import asyncio

        async def _seed_tree() -> str:
            blks = [
                TextBlock(text="# Section A\nAlpha content", line_start=1, line_end=2),
                TextBlock(text="# Section B\nBeta content", line_start=3, line_end=4),
            ]
            fid = await store.upsert_vault_file_with_chunks(
                rel_path="docs/long.md",
                collection="docs",
                title="long.md",
                file_ext=".md",
                sha256="sh-long",
                size_bytes=120,
                mtime_ns=1,
                track="track_c",
                status="indexed",
                status_message="",
                chunks=[
                    ChunkSpec(
                        chunk_index=0,
                        content="# Section A\nAlpha content",
                        token_count=6,
                        page_start=None,
                        page_end=None,
                        section_path="Section A",
                        line_start=1,
                        line_end=2,
                    )
                ],
                embeddings=[deterministic_vector("Alpha content")],
            )
            tr = build_document_tree(rel_path="docs/long.md", title="long.md", blocks=blks)
            assert tr is not None
            await store.upsert_document_tree(
                file_id=fid,
                rel_path="docs/long.md",
                collection="docs",
                title="long.md",
                node_count=tr.node_count,
                max_depth=tr.max_depth,
                tree_dict=tr.to_dict(),
            )
            return fid

        fid = asyncio.run(_seed_tree())
        tree_res = client.get(f"/api/vault/trees/{fid}")
        assert tree_res.status_code == 200
        assert tree_res.json()["node_count"] == 2
