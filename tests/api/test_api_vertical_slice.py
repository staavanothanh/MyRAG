"""End-to-end FastAPI vertical slice tests covering all MyRAG modules and routers."""

import json
from pathlib import Path

import pymupdf
from fastapi.testclient import TestClient
from loguru import logger

from myrag.ai.system_one import SystemOneJudge
from myrag.api.dependencies import AppContainer
from myrag.api.main import create_app
from myrag.config import MyRAGSettings
from myrag.db.store import LocalStore
from myrag.db.tabular_store import TabularStore
from myrag.exceptions import ExternalServiceError, NotFoundError, RateLimitError, format_user_error
from myrag.ingest.gdrive_mirror import GDriveChange, GDriveRemoteFile, GoogleDriveMirror
from myrag.ingest.track_b_pdf import LayoutVisionPDFTrack
from myrag.ingest.vault_sync import LocalFolderConnector, VaultSync
from myrag.rag.chat_engine import UnifiedChatRAG
from myrag.rag.conflict_resolver import ConflictResolver
from myrag.rag.memory_manager import MemoryManager
from myrag.rag.tabular_query import TabularQueryEngine
from myrag.rag.tree_navigator import TreeNavigator
from myrag.rag.verifier import AnswerVerifier
from tests.fakes import FakeEmbeddingAdapter, FakeLLMAdapter, FakeSystemOneAdapter


class _NoopDriveClient:
    async def get_start_page_token(self) -> str:
        return "tok_init"

    async def list_folder_files(self, folder_id: str) -> list[GDriveRemoteFile]:
        return []

    async def list_changes(self, page_token: str) -> tuple[list[GDriveChange], str]:
        return [], page_token

    async def download_file(self, file_id: str) -> bytes:
        return b""

    async def export_file(self, file_id: str, export_mime: str) -> bytes:
        return b""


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
    memory_manager = MemoryManager(
        store=store, embedder=embedder, judge=judge, llm=llm, vault_dir=vault_dir
    )
    conflict_resolver = ConflictResolver(
        store=store, vault_sync=vault_sync, embedder=embedder, judge=judge
    )
    gdrive_mirror = GoogleDriveMirror(
        client=_NoopDriveClient(),
        store=store,
        vault_sync=vault_sync,
        vault_dir=vault_dir,
    )
    chat_rag = UnifiedChatRAG(
        store=store,
        embedder=embedder,
        judge=judge,
        llm=llm,
        tabular_engine=tab_engine,
        verifier=verifier,
        memory_manager=memory_manager,
        conflict_resolver=conflict_resolver,
        tree_navigator=TreeNavigator(store=store, judge=judge),
    )
    return AppContainer(
        settings=cfg,
        store=store,
        tabular_store=tabular_store,
        embedder=embedder,
        llm=llm,
        judge=judge,
        vault_sync=vault_sync,
        memory_manager=memory_manager,
        conflict_resolver=conflict_resolver,
        gdrive_mirror=gdrive_mirror,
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
        assert tab_resp.json()["column_headers"]["row_index"] == "Dòng"
        assert tab_resp.json()["column_headers"]["item_code"] == "item_code"

        # 3. Create, rename, and stream SSE response scoped by collections & explicit file_ids
        sess = client.post("/api/chat/sessions", json={"title": "Cuộc trò chuyện mới"}).json()
        renamed = client.patch(
            f"/api/chat/sessions/{sess['id']}",
            json={"title": "Phiên kiểm toán"},
        )
        assert renamed.status_code == 200
        assert renamed.json()["title"] == "Phiên kiểm toán"

        md_file = next(f for f in tree["collections"][0]["files"] if f["title"].endswith(".md"))
        scoped_resp = client.post(
            "/api/chat/stream",
            json={
                "session_id": sess["id"],
                "query": "Audit logs retained 365 days?",
                "file_ids": [pdf_file["id"]],
            },
        )
        assert scoped_resp.status_code == 200
        scoped_evts = _parse_sse(scoped_resp.text)
        scoped_cits = next(d["citations"] for n, d in scoped_evts if n == "citations")
        assert all(c["file_id"] == pdf_file["id"] for c in scoped_cits)
        assert all(c["file_id"] != md_file["id"] for c in scoped_cits)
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
            json={
                "memory_mode": "suggest",
                "docs_update_mode": "auto_detect",
                "daily_budget_usd": 5.0,
            },
        )
        assert upd.status_code == 200
        assert upd.json()["memory_mode"] == "suggest"
        assert upd.json()["docs_update_mode"] == "auto_detect"

        # 5. Phase 3 endpoints: /memory command, /api/memories CRUD, /docs-update, GDrive status
        mem_sse = client.post(
            "/api/chat/stream",
            json={"session_id": sess["id"], "query": "/memory Always cite exact line numbers"},
        )
        assert mem_sse.status_code == 200
        mem_evts = _parse_sse(mem_sse.text)
        assert any(n == "memory_event" for n, _ in mem_evts)

        mems = client.get("/api/memories").json()
        assert len(mems) == 1
        assert "Always cite exact line numbers" in mems[0]["content"]

        upd_mem = client.put(
            f"/api/memories/{mems[0]['id']}",
            json={"content": "Always cite page or line spans", "category": "style"},
        )
        assert upd_mem.status_code == 200
        assert upd_mem.json()["category"] == "style"
        assert client.delete(f"/api/memories/{mems[0]['id']}").status_code == 204
        assert client.get("/api/memories").json() == []

        docs_sse = client.post(
            "/api/chat/stream",
            json={"session_id": sess["id"], "query": "/docs-update"},
        )
        assert docs_sse.status_code == 200
        assert any("docs-update" in str(d) for _, d in _parse_sse(docs_sse.text))

        assert client.get("/api/conflicts").status_code == 200
        assert client.get("/api/conflicts/pending-diff").json()["total_changes"] == 0
        assert client.get("/api/vault/gdrive/status").json()["configured"] is False

        # 6. Phase 4 endpoints: security posture & telemetry calibration summary
        sec_res = client.get("/api/settings/security")
        assert sec_res.status_code == 200
        assert sec_res.json()["remote_access_mode"] == "local_only"
        tel_res = client.get("/api/telemetry/summary")
        assert tel_res.status_code == 200
        assert tel_res.json()["total_calls"] >= 1


def test_chat_stream_and_api_errors_log_to_terminal_and_return_friendly_messages(
    tmp_path: Path,
) -> None:
    container = _build_test_container(tmp_path)

    class _FailingSystemOne:
        model = "failing/clef-flash"

        def __init__(self, err: Exception) -> None:
            self._err = err

        async def ask(self, state, questions):
            raise self._err

    failing_err = ExternalServiceError(
        'System One HTTP 400: {"error":{"message":"Invalid input: expected record at criteria"}}'
    )
    broken_judge = SystemOneJudge(_FailingSystemOne(failing_err))  # type: ignore[arg-type]
    container.judge = broken_judge
    container.chat_rag.judge = broken_judge

    app = create_app(container)
    captured_err: list[str] = []
    sink_id = logger.add(lambda msg: captured_err.append(str(msg)), level="ERROR")
    try:
        with TestClient(app) as client:
            sess = client.post("/api/chat/sessions", json={"title": "Err test"}).json()
            resp = client.post(
                "/api/chat/stream",
                json={"session_id": sess["id"], "query": "Thông tư 33/2026 ban hành khi nào?"},
            )
            assert resp.status_code == 200
            events = _parse_sse(resp.text)
            err_evt = next(d for n, d in events if n == "error")
            assert err_evt["error_code"] == "external_service_error"
            assert '{"error"' not in err_evt["detail"]
            assert "expected record" not in err_evt["detail"]
            assert "System One" in err_evt["detail"]
            assert any(
                sess["id"] in log_line and "expected record" in log_line
                for log_line in captured_err
            )

            rate_judge = SystemOneJudge(
                _FailingSystemOne(RateLimitError("System One rate limit exceeded (HTTP 429)"))
            )  # type: ignore[arg-type]
            container.chat_rag.judge = rate_judge
            resp_429 = client.post(
                "/api/chat/stream",
                json={"session_id": sess["id"], "query": "Test rate limit"},
            )
            assert resp_429.status_code == 200
            err_429 = next(d for n, d in _parse_sse(resp_429.text) if n == "error")
            assert err_429["error_code"] == "rate_limit_error"
            assert "429" in err_429["detail"]
            assert '{"error"' not in err_429["detail"]
            assert any("HTTP 429" in log_line for log_line in captured_err)
    finally:
        logger.remove(sink_id)

    assert format_user_error(NotFoundError("Session xyz not found")) == "Session xyz not found"
