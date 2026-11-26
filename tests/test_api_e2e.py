"""End-to-end FastAPI vertical slice tests covering Phase 1 + Phase 2 preview/SSE flows."""

import json
from pathlib import Path

import pymupdf
from fastapi.testclient import TestClient

from myrag.ai.system_one import SystemOneJudge
from myrag.api.dependencies import AppContainer
from myrag.api.main import create_app
from myrag.config import MyRAGSettings
from myrag.db.store import LocalStore
from myrag.db.tabular_store import TabularStore
from myrag.ingest.track_b_pdf import LayoutVisionPDFTrack
from myrag.ingest.vault_sync import LocalFolderConnector, VaultSync
from myrag.rag.chat_engine import UnifiedChatRAG
from myrag.rag.tabular_query import TabularQueryEngine
from myrag.rag.verifier import AnswerVerifier
from tests.fakes import FakeEmbeddingAdapter, FakeLLMAdapter, FakeSystemOneAdapter


def _build_test_container(tmp_path: Path) -> AppContainer:
    vault_dir = tmp_path / "vault"
    index_dir = tmp_path / "index"
    (vault_dir / "legal").mkdir(parents=True, exist_ok=True)
    (vault_dir / "legal" / "rules.md").write_text(
        "# Retention\nAudit logs must be retained for 365 days.\n",
        encoding="utf-8",
    )

    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Regulation PDF page one retention rule exceeds 365 days clearly.")
    pdf_bytes = doc.tobytes()
    doc.close()
    (vault_dir / "legal" / "handbook.pdf").write_bytes(pdf_bytes)

    (vault_dir / "legal" / "rates.csv").write_text(
        "item_code,rate\nHS-8471,0%\n",
        encoding="utf-8",
    )

    cfg = MyRAGSettings(
        LLM_API_KEY="fake-llm-secret",
        DECISION_MODEL_API_KEY="fake-s1-secret",
        EMBEDDING_MODEL_API_KEY="fake-emb-secret",
        MYRAG_VAULT_DIR=vault_dir,
        MYRAG_INDEX_DIR=index_dir,
    )
    store = LocalStore(cfg.sqlite_path, embedding_dim=1024)
    tabular_store = TabularStore(cfg.duckdb_path)
    embedder = FakeEmbeddingAdapter()
    llm = FakeLLMAdapter(["Audit logs must be retained for 365 days [rules.md | Dòng 1-2]."])
    judge = SystemOneJudge(FakeSystemOneAdapter())
    pdf_track = LayoutVisionPDFTrack(store=store, llm=llm, judge=judge, index_dir=index_dir)
    vault_sync = VaultSync(
        connector=LocalFolderConnector(vault_dir),
        store=store,
        embedder=embedder,
        tabular_store=tabular_store,
        pdf_track=pdf_track,
        index_dir=index_dir,
    )
    tab_engine = TabularQueryEngine(store=store, tabular_store=tabular_store, llm=llm)
    verifier = AnswerVerifier(judge=judge, store=store)
    chat_rag = UnifiedChatRAG(
        store=store,
        embedder=embedder,
        judge=judge,
        llm=llm,
        tabular_engine=tab_engine,
        verifier=verifier,
    )
    return AppContainer(
        settings=cfg,
        store=store,
        tabular_store=tabular_store,
        embedder=embedder,
        llm=llm,
        judge=judge,
        vault_sync=vault_sync,
        chat_rag=chat_rag,
    )


def _parse_sse(raw_text: str) -> list[tuple[str, dict]]:
    out = []
    for block in raw_text.strip().split("\n\n"):
        event = "message"
        data = {}
        for line in block.splitlines():
            if line.startswith("event:"):
                event = line[6:].strip()
            elif line.startswith("data:"):
                data = json.loads(line[5:].strip())
        out.append((event, data))
    return out


def test_full_api_vertical_slice(tmp_path: Path) -> None:
    app = create_app(_build_test_container(tmp_path))
    with TestClient(app) as client:
        # 1. Health
        h = client.get("/api/health")
        assert h.status_code == 200
        assert h.json()["status"] == "ok"

        # 2. Vault sync (.md + .pdf + .csv) & tree
        sync_resp = client.post("/api/vault/sync")
        assert sync_resp.status_code == 200
        assert sync_resp.json()["added"] == 3

        tree = client.get("/api/vault/tree").json()
        assert tree["total_files"] == 3
        pdf_file = next(f for f in tree["collections"][0]["files"] if f["title"] == "handbook.pdf")
        csv_file = next(f for f in tree["collections"][0]["files"] if f["title"] == "rates.csv")

        # 2b. Page PNG & Tabular preview endpoints
        img_resp = client.get(f"/api/vault/pages/{pdf_file['id']}/1")
        assert img_resp.status_code == 200
        assert img_resp.headers["content-type"] == "image/png"

        tab_resp = client.get(f"/api/vault/tabular/{csv_file['id']}/CSV?row_index=2")
        assert tab_resp.status_code == 200
        assert tab_resp.json()["rows"][0]["item_code"] == "HS-8471"

        # 3. Create chat session & stream SSE response (including Chốt 3 verification)
        sess = client.post("/api/chat/sessions", json={"title": "Cuộc trò chuyện mới"}).json()
        stream_resp = client.post(
            "/api/chat/stream",
            json={
                "session_id": sess["id"],
                "query": "Audit logs retained 365 days?",
                "collections": ["legal"],
            },
        )
        assert stream_resp.status_code == 200
        events = _parse_sse(stream_resp.text)
        names = [name for name, _ in events]
        assert "status" in names
        assert "token" in names
        assert "citations" in names
        assert "verification" in names
        assert names[-1] == "done"

        ver_evt = next(d for n, d in events if n == "verification")
        assert ver_evt["status"] == "verified"

        cit = next(d["citations"][0] for n, d in events if n == "citations")
        chunk_detail = client.get(f"/api/vault/chunks/{cit['chunk_id']}")
        assert chunk_detail.status_code == 200
        assert "365 days" in chunk_detail.json()["content"]

        # 4. Settings never expose raw secret keys
        settings_res = client.get("/api/settings")
        assert settings_res.status_code == 200
        body_text = settings_res.text
        assert "fake-llm-secret" not in body_text
        assert "fake-s1-secret" not in body_text
        assert "fake-emb-secret" not in body_text
        assert settings_res.json()["llm_key_configured"] is True

        upd = client.put(
            "/api/settings",
            json={"memory_mode": "confirm", "daily_budget_usd": 5.0},
        )
        assert upd.status_code == 200
        assert upd.json()["memory_mode"] == "confirm"
        assert upd.json()["daily_budget_usd"] == 5.0
