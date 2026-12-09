"""Seam 1 tests: 0% AI Local Search (`POST /api/vault/search`) & `chat_sessions.mode`."""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from myrag.ai.system_one import SystemOneAdapter, SystemOneJudge
from myrag.api.dependencies import AppContainer
from myrag.api.main import create_app
from myrag.config import MyRAGSettings
from myrag.db.store import LocalStore
from myrag.db.tabular_store import TabularStore
from myrag.ingest.gdrive_mirror import GDriveChange, GDriveRemoteFile, GoogleDriveMirror
from myrag.ingest.vault_sync import LocalFolderConnector, VaultSync
from myrag.rag.chat_engine import UnifiedChatRAG
from myrag.rag.conflict_resolver import ConflictResolver
from myrag.rag.memory_manager import MemoryManager
from myrag.rag.tabular_query import TabularQueryEngine
from myrag.rag.tree_navigator import TreeNavigator
from myrag.rag.verifier import AnswerVerifier
from myrag.search.local_search import LocalVaultSearchService
from myrag.utils.chunking import ChunkSpec
from tests.fakes import FakeEmbeddingAdapter, deterministic_vector


class _NoopDriveClient:
    async def get_start_page_token(self) -> str:
        return "tok"

    async def list_folder_files(self, folder_id: str) -> list[GDriveRemoteFile]:
        return []

    async def list_changes(self, page_token: str) -> tuple[list[GDriveChange], str]:
        return [], page_token

    async def download_file(self, file_id: str) -> bytes:
        return b""

    async def export_file(self, file_id: str, export_mime: str) -> bytes:
        return b""


class _FailIfCalledEmbeddingAdapter:
    async def embed(self, texts: list[str]) -> list[list[float]]:
        raise AssertionError(f"EmbeddingAdapter MUST NOT be called during local search: {texts}")


class _FailIfCalledLLMAdapter:
    async def complete(self, messages: list[dict[str, str]], **_kwargs: Any) -> str:
        raise AssertionError(f"LLMAdapter.complete MUST NOT be called: {messages}")

    async def stream_complete(self, messages: list[dict[str, str]], **_kwargs: Any) -> Any:
        raise AssertionError(f"LLMAdapter.stream_complete MUST NOT be called: {messages}")
        yield ""

    async def complete_with_image(self, prompt: str, _image_bytes: bytes, **_kwargs: Any) -> str:
        raise AssertionError(f"LLMAdapter.complete_with_image MUST NOT be called: {prompt}")


class _FailIfCalledSystemOneAdapter(SystemOneAdapter):
    model = "fail/system-one"

    async def ask(
        self,
        state: dict[str, Any],
        questions: dict[str, dict[str, str]],
    ) -> dict[str, float]:
        raise AssertionError(f"SystemOneAdapter MUST NOT be called: {state} | {questions}")


async def _seed_local_search_data(
    store: LocalStore,
    tabular_store: TabularStore,
) -> dict[str, Any]:
    await store.initialize()

    # 1. Document with Vietnamese đ/Đ, accented vs unaccented, and punctuation codes
    fid_policy = await store.upsert_vault_file_with_chunks(
        rel_path="legal/quy_dinh.md",
        collection="legal",
        title="quy_dinh.md",
        file_ext=".md",
        sha256="sha-policy",
        size_bytes=500,
        mtime_ns=1,
        track="track_c",
        status="indexed",
        status_message="",
        chunks=[
            ChunkSpec(
                chunk_index=0,
                content=(
                    "Điều khoản đặc biệt về thanh toán theo Nghị định 33/2026/NĐ-CP "
                    "của ông Đặng Văn B đối với mã chất 111-15-9."
                ),
                token_count=24,
                page_start=None,
                page_end=None,
                section_path="Điều 1",
                line_start=1,
                line_end=3,
            ),
            ChunkSpec(
                chunk_index=1,
                content="dieu khoan dac biet ban nhap khong dau trong tai lieu phu.",
                token_count=12,
                page_start=None,
                page_end=None,
                section_path="Phụ lục",
                line_start=4,
                line_end=5,
            ),
        ],
        embeddings=[
            deterministic_vector("dieu khoan dac biet 33/2026"),
            deterministic_vector("dieu khoan dac biet khong dau"),
        ],
    )

    # 2. PDF document with page_start and distractor numbers (33 + 2026 separated)
    fid_pdf = await store.upsert_vault_file_with_chunks(
        rel_path="certs/giay_phep.pdf",
        collection="certs",
        title="giay_phep.pdf",
        file_ext=".pdf",
        sha256="sha-pdf",
        size_bytes=800,
        mtime_ns=2,
        track="track_b",
        status="indexed",
        status_message="",
        chunks=[
            ChunkSpec(
                chunk_index=0,
                content="Danh mục 8308.90.10 áp dụng mức thuế ưu đãi đặc biệt và mã 111-15-9.",
                token_count=16,
                page_start=2,
                page_end=2,
                section_path="Trang 2",
                line_start=None,
                line_end=None,
            ),
            ChunkSpec(
                chunk_index=1,
                content="Báo cáo năm 2026 có tổng cộng 33 mục kiểm tra định kỳ.",
                token_count=14,
                page_start=3,
                page_end=3,
                section_path="Trang 3",
                line_start=None,
                line_end=None,
            ),
        ],
        embeddings=[
            deterministic_vector("8308.90.10"),
            deterministic_vector("2026 33"),
        ],
    )

    # 3. Archived document and non-indexed error document (must NEVER appear)
    fid_archived = await store.upsert_vault_file_with_chunks(
        rel_path="legal/old_rules.md",
        collection="legal",
        title="old_rules.md",
        file_ext=".md",
        sha256="sha-arch",
        size_bytes=120,
        mtime_ns=3,
        track="track_c",
        status="indexed",
        status_message="",
        chunks=[
            ChunkSpec(
                chunk_index=0,
                content="Điều khoản đặc biệt cũ mã 33/2026 đã hết hiệu lực.",
                token_count=12,
                page_start=None,
                page_end=None,
                section_path="Cũ",
                line_start=1,
                line_end=2,
            )
        ],
        embeddings=[deterministic_vector("old")],
    )
    with store._connect() as conn:
        conn.execute(
            "UPDATE vault_files SET lifecycle_status = 'archived', effective_note = 'old' "
            "WHERE id = ?",
            (fid_archived,),
        )
        conn.commit()

    await store.upsert_vault_file_with_chunks(
        rel_path="legal/broken.pdf",
        collection="legal",
        title="broken.pdf",
        file_ext=".pdf",
        sha256="sha-err",
        size_bytes=50,
        mtime_ns=4,
        track="track_c",
        status="error",
        status_message="corrupt",
        chunks=[
            ChunkSpec(
                chunk_index=0,
                content="Điều khoản đặc biệt lỗi chưa index hoàn chỉnh.",
                token_count=10,
                page_start=1,
                page_end=1,
                section_path="Err",
                line_start=None,
                line_end=None,
            )
        ],
        embeddings=[deterministic_vector("err")],
    )

    # 4. Tabular workbook (multi-sheet, parent_context-only row, track_a summary chunk)
    fid_tab = await store.upsert_vault_file_with_chunks(
        rel_path="tariffs/bieu_thue.xlsx",
        collection="tariffs",
        title="bieu_thue.xlsx",
        file_ext=".xlsx",
        sha256="sha-tab",
        size_bytes=2000,
        mtime_ns=5,
        track="track_a",
        status="indexed",
        status_message="",
        chunks=[
            ChunkSpec(
                chunk_index=0,
                content="Workbook summary mentioning 8308.90.10 and Điều khoản đặc biệt.",
                token_count=10,
                page_start=None,
                page_end=None,
                section_path="Sheet Rates",
                line_start=1,
                line_end=2,
            )
        ],
        embeddings=[deterministic_vector("summary")],
    )
    sheet_cols = [
        {"sql_name": "code", "header": "Mã hàng"},
        {"sql_name": "desc", "header": "Mô tả"},
        {"sql_name": "rate", "header": "Thuế suất"},
        {"sql_name": "note", "header": "Ghi chú"},
    ]
    rows: list[dict[str, Any]] = []
    # Row 1: parent_context-only match for "8308.90.10"
    rows.append(
        {
            "row_index": 1,
            "parent_row_index": None,
            "parent_context": "Nhóm 8308.90.10 phụ kiện kim loại đặc biệt",
            "code": "SUB-01",
            "desc": "Chi tiết con không lặp mã",
            "rate": "5%",
            "note": "Áp dụng chung",
        }
    )
    # Row 2: direct cell match for "8308.90.10"
    rows.append(
        {
            "row_index": 2,
            "parent_row_index": 1,
            "parent_context": "Chương 83",
            "code": "8308.90.10",
            "desc": "Khóa móc bằng kim loại cơ bản — Điều khoản đặc biệt Đặng Văn B",
            "rate": "0%",
            "note": "Ưu đãi 33/2026",
        }
    )
    # Rows 3..14: 12 more rows matching "8308.90.10" (14 total on Rates <= per_sheet_cap=15)
    for idx in range(3, 15):
        rows.append(
            {
                "row_index": idx,
                "parent_row_index": None,
                "parent_context": "",
                "code": f"8308.90.10-{idx}",
                "desc": f"Mục hàng phụ số {idx}",
                "rate": "3%",
                "note": "Khác",
            }
        )
    extra_rows = [
        {
            "row_index": idx,
            "parent_row_index": None,
            "parent_context": "",
            "code": f"8308.90.10-E{idx}",
            "desc": f"Dòng sheet phụ {idx}",
            "rate": "2%",
            "note": "Sheet 2",
        }
        for idx in range(1, 21)
    ]
    table_name = "sheet_bieu_thue_rates"
    extra_table = "sheet_bieu_thue_extra"
    await tabular_store.load_sheet_from_rows(
        table_name,
        ["code", "desc", "rate", "note"],
        rows,
    )
    await tabular_store.load_sheet_from_rows(
        extra_table,
        ["code", "desc", "rate", "note"],
        extra_rows,
    )
    await store.replace_tabular_catalog_for_file(
        file_id=fid_tab,
        rel_path="tariffs/bieu_thue.xlsx",
        collection="tariffs",
        title="bieu_thue.xlsx",
        sheets=[
            {
                "sheet_name": "Rates",
                "table_name": table_name,
                "row_count": len(rows),
                "data_start_row": 2,
                "banner": "Biểu thuế nhập khẩu",
                "columns": sheet_cols,
                "sample_rows": rows[:2],
            },
            {
                "sheet_name": "Extra",
                "table_name": extra_table,
                "row_count": len(extra_rows),
                "data_start_row": 2,
                "banner": "Phụ lục",
                "columns": sheet_cols,
                "sample_rows": extra_rows[:2],
            },
        ],
    )
    return {
        "fid_policy": fid_policy,
        "fid_pdf": fid_pdf,
        "fid_archived": fid_archived,
        "fid_tab": fid_tab,
    }


def _build_zero_ai_container(tmp_path: Path, *, password: str = "") -> AppContainer:
    vault_dir = tmp_path / "vault"
    index_dir = tmp_path / "index"
    vault_dir.mkdir(parents=True, exist_ok=True)
    index_dir.mkdir(parents=True, exist_ok=True)

    cfg = MyRAGSettings(
        LLM_API_KEY="",
        DECISION_MODEL_API_KEY="",
        EMBEDDING_MODEL_API_KEY="",
        MYRAG_VAULT_DIR=vault_dir,
        MYRAG_INDEX_DIR=index_dir,
        MYRAG_APP_PASSWORD=password,
    )
    store = LocalStore(cfg.sqlite_path, embedding_dim=1024)
    tabular_store = TabularStore(cfg.duckdb_path)
    embedder: Any = _FailIfCalledEmbeddingAdapter()
    llm: Any = _FailIfCalledLLMAdapter()
    judge = SystemOneJudge(_FailIfCalledSystemOneAdapter())
    vault_sync = VaultSync(
        connector=LocalFolderConnector(vault_dir),
        store=store,
        embedder=FakeEmbeddingAdapter(),
        tabular_store=tabular_store,
        pdf_track=None,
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
    chat_rag = UnifiedChatRAG(
        store=store,
        embedder=embedder,
        judge=judge,
        llm=llm,
        tabular_store=tabular_store,
        tabular_engine=tab_engine,
        verifier=verifier,
        memory_manager=memory_manager,
        conflict_resolver=conflict_resolver,
        tree_navigator=TreeNavigator(store=store, judge=judge),
    )
    gdrive_mirror = GoogleDriveMirror(
        client=_NoopDriveClient(),
        store=store,
        vault_sync=vault_sync,
        vault_dir=vault_dir,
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


def test_local_search_module_has_zero_ai_imports() -> None:
    src_path = Path(__file__).resolve().parents[2] / "myrag" / "search" / "local_search.py"
    tree = ast.parse(src_path.read_text(encoding="utf-8"))
    forbidden_modules = {"myrag.ai", "myrag.rag"}
    forbidden_names = {
        "UnifiedChatRAG",
        "ChatEngine",
        "SystemOneJudge",
        "QueryPlanner",
        "LLMAdapter",
        "EmbeddingAdapter",
    }
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            for mod in forbidden_modules:
                assert not node.module.startswith(mod), f"Forbidden import {node.module}"
            for alias in node.names:
                assert alias.name not in forbidden_names
        elif isinstance(node, ast.Import):
            for alias in node.names:
                for mod in forbidden_modules:
                    assert not alias.name.startswith(mod), f"Forbidden import {alias.name}"


async def test_local_search_zero_ai_vietnamese_codes_diversity_and_sessions(
    tmp_path: Path,
) -> None:
    container = _build_zero_ai_container(tmp_path)
    seeded = await _seed_local_search_data(container.store, container.tabular_store)
    app = create_app(container)

    with TestClient(app) as client:
        # 1. Vietnamese accented & accentless đ/Đ matching + diacritic ranking bonus
        r_acc = client.post("/api/vault/search", json={"query": "Điều khoản đặc biệt Đặng Văn B"})
        assert r_acc.status_code == 200
        body_acc = r_acc.json()
        assert body_acc["engine"] == "local_fts_duckdb"
        assert body_acc["counts"]["document"] >= 1
        assert body_acc["counts"]["tabular"] >= 1
        # Archived & error files must never appear
        returned_fids = {h["file_id"] for h in body_acc["results"]}
        assert seeded["fid_archived"] not in returned_fids
        assert "broken.pdf" not in {h["title"] for h in body_acc["results"]}
        # Plain text snippet & matched_terms (no HTML markup)
        for hit in body_acc["results"]:
            assert "<mark" not in hit["snippet"] and "<script" not in hit["snippet"]

        # Unaccented query must still find Vietnamese đ/Đ in both SQLite & DuckDB
        r_unacc = client.post("/api/vault/search", json={"query": "dieu khoan dac biet dang van b"})
        assert r_unacc.status_code == 200
        body_unacc = r_unacc.json()
        assert body_unacc["counts"]["document"] >= 1
        assert body_unacc["counts"]["tabular"] >= 1

        # Exact diacritic query ranks accented chunk ahead of accentless chunk
        r_diac = client.post(
            "/api/vault/search",
            json={
                "query": "Điều khoản đặc biệt",
                "source_kind": "document",
                "file_ids": [seeded["fid_policy"]],
            },
        )
        assert r_diac.status_code == 200
        doc_hits = r_diac.json()["results"]
        assert len(doc_hits) == 2
        assert "Điều khoản đặc biệt" in doc_hits[0]["snippet"]
        assert doc_hits[0]["score"] > doc_hits[1]["score"]

        # 2. Code/punctuation matching: "33/2026" must NOT match distractor "năm 2026 có 33 mục"
        r_code = client.post("/api/vault/search", json={"query": "33/2026"})
        assert r_code.status_code == 200
        code_hits = r_code.json()["results"]
        assert len(code_hits) >= 2
        assert all(
            "33/2026" in (h["snippet"] + " " + (h.get("parent_context") or "")) for h in code_hits
        )
        assert not any("Báo cáo năm 2026" in h["snippet"] for h in code_hits)

        r_cas = client.post("/api/vault/search", json={"query": "111-15-9"})
        assert r_cas.status_code == 200
        assert {h["file_id"] for h in r_cas.json()["results"]} == {
            seeded["fid_policy"],
            seeded["fid_pdf"],
        }

        # 3. File diversity in source_kind="all" & direct cell vs parent_context ranking
        r_div = client.post(
            "/api/vault/search",
            json={"query": "8308.90.10", "source_kind": "all", "limit": 5},
        )
        assert r_div.status_code == 200
        div_body = r_div.json()
        assert div_body["counts"]["tabular"] == 29  # 14 on Rates + 15 capped on Extra
        assert div_body["counts"]["document"] == 1
        top_kinds = [h["kind"] for h in div_body["results"][:3]]
        assert "tabular" in top_kinds and "document" in top_kinds

        # Tabular-only: direct cell match (row 2) outranks parent_context-only (row 1)
        r_tab = client.post(
            "/api/vault/search",
            json={"query": "8308.90.10", "source_kind": "tabular"},
        )
        assert r_tab.status_code == 200
        tab_hits = r_tab.json()["results"]
        assert all(h["kind"] == "tabular" for h in tab_hits)
        rates_hits = [h for h in tab_hits if h["sheet_name"] == "Rates"]
        extra_hits = [h for h in tab_hits if h["sheet_name"] == "Extra"]
        assert len(extra_hits) == 15
        direct_row = next(h for h in rates_hits if h["row_index"] == 2)
        pctx_row = next(h for h in rates_hits if h["row_index"] == 1)
        assert direct_row["score"] > pctx_row["score"]
        assert pctx_row["parent_context"] and "8308.90.10" in pctx_row["parent_context"]
        assert "Mã hàng" in direct_row["matched_columns"]
        assert any(c["matched"] and c["value"] == "8308.90.10" for c in direct_row["row_cells"])

        # Document-only filter must exclude track_a tabular summary chunks
        r_doc = client.post(
            "/api/vault/search",
            json={"query": "8308.90.10", "source_kind": "document"},
        )
        assert r_doc.status_code == 200
        assert [h["file_id"] for h in r_doc.json()["results"]] == [seeded["fid_pdf"]]
        assert (
            r_doc.json()["results"][0]["page_image_url"]
            == f"/api/vault/pages/{seeded['fid_pdf']}/2"
        )

        # 4. Collection & file_id scoping + pagination
        r_scope = client.post(
            "/api/vault/search",
            json={"query": "111-15-9", "collections": ["certs"]},
        )
        assert [h["file_id"] for h in r_scope.json()["results"]] == [seeded["fid_pdf"]]

        r_page = client.post(
            "/api/vault/search",
            json={"query": "8308.90.10", "source_kind": "tabular", "limit": 3, "offset": 3},
        )
        assert len(r_page.json()["results"]) == 3

        # 5. SQL injection inputs are neutralized cleanly (and DuckDB table stays intact)
        for payload in [
            "' OR 1=1 --",
            "'; DROP TABLE missing_table_xyz; --",
            "'; DROP TABLE sheet_bieu_thue_rates; --",
            "1' UNION SELECT name FROM sqlite_master --",
        ]:
            r_inj = client.post("/api/vault/search", json={"query": payload})
            assert r_inj.status_code == 200
            if "sheet_bieu_thue_rates" not in payload:
                assert r_inj.json()["results"] == []
        # Confirm DuckDB table was NOT dropped by injection payload
        r_still_there = client.post(
            "/api/vault/search",
            json={"query": "8308.90.10", "source_kind": "tabular"},
        )
        assert r_still_there.status_code == 200
        assert r_still_there.json()["counts"]["tabular"] == 29

        # 6. Session mode separation & 0% AI search logging
        s_search = client.post("/api/chat/sessions", json={"mode": "search"}).json()
        assert s_search["mode"] == "search"
        assert s_search["title"] == "Tra cứu mới"

        s_chat = client.post("/api/chat/sessions", json={"title": "Hỏi AI", "mode": "chat"}).json()
        assert s_chat["mode"] == "chat"

        only_search = client.get("/api/chat/sessions?mode=search").json()
        assert [s["id"] for s in only_search] == [s_search["id"]]
        only_chat = client.get("/api/chat/sessions?mode=chat").json()
        assert [s["id"] for s in only_chat] == [s_chat["id"]]

        # Search logged into search session auto-titles it & persists local_search message
        r_logged = client.post(
            "/api/vault/search",
            json={"query": "33/2026", "session_id": s_search["id"]},
        )
        assert r_logged.status_code == 200
        assert r_logged.json()["session_id"] == s_search["id"]

        updated_search_sess = client.get("/api/chat/sessions?mode=search").json()[0]
        assert updated_search_sess["title"] == "33/2026"

        msgs = client.get(f"/api/chat/sessions/{s_search['id']}/messages").json()
        assert len(msgs) == 1
        assert msgs[0]["metadata"]["entry_kind"] == "local_search"
        assert len(msgs[0]["metadata"]["results"]) >= 2

        # Cross-mode guardrails
        bad_search = client.post(
            "/api/vault/search",
            json={"query": "33/2026", "session_id": s_chat["id"]},
        )
        assert bad_search.status_code == 400

        bad_chat = client.post(
            "/api/chat/stream",
            json={"session_id": s_search["id"], "query": "Xin chào"},
        )
        assert bad_chat.status_code == 400


async def test_local_search_enforces_auth_gate(tmp_path: Path) -> None:
    container = _build_zero_ai_container(tmp_path, password="strong-local-password")
    await container.store.initialize()
    app = create_app(container)
    with TestClient(app) as client:
        unauth = client.post("/api/vault/search", json={"query": "test"})
        assert unauth.status_code == 401

        authed = client.post(
            "/api/vault/search",
            headers={"Authorization": "Bearer strong-local-password"},
            json={"query": "test"},
        )
        assert authed.status_code == 200


async def test_local_search_skips_missing_duckdb_table_without_500(tmp_path: Path) -> None:
    """Missing DuckDB tables in SQLite must not fail search across valid sheets or FTS5."""
    container = _build_zero_ai_container(tmp_path)
    seeded = await _seed_local_search_data(container.store, container.tabular_store)

    # Register an extra sheet in SQLite whose physical table does NOT exist in DuckDB
    fid_orphan = await container.store.upsert_vault_file_with_chunks(
        rel_path="sheets/orphan.xlsx",
        collection="root",
        title="orphan.xlsx",
        file_ext=".xlsx",
        sha256="hash-orphan",
        size_bytes=512,
        mtime_ns=99,
        track="track_a",
        status="indexed",
        status_message="",
        chunks=[],
        embeddings=[],
    )
    await container.store.replace_tabular_catalog_for_file(
        file_id=fid_orphan,
        rel_path="sheets/orphan.xlsx",
        collection="root",
        title="orphan.xlsx",
        sheets=[
            {
                "sheet_name": "MISSING_SHEET",
                "table_name": "tb_missing_orphan_sheet",
                "row_count": 42,
                "data_start_row": 2,
                "banner": "",
                "columns": [{"col_index": 0, "header": "Mô tả", "sql_name": "col_1"}],
                "sample_rows": [],
            }
        ],
    )

    app = create_app(container)
    with TestClient(app) as client:
        resp = client.post("/api/vault/search", json={"query": "8308.90.10"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["counts"]["tabular"] >= 1
        assert all(hit["file_id"] != fid_orphan for hit in data["results"])
        assert any(hit["file_id"] == seeded["fid_tab"] for hit in data["results"])


async def test_local_search_filter_switch_reuses_cache_and_skips_unused_engine(
    tmp_path: Path,
) -> None:
    """Switching filters reuses cache without duplicate turns and avoids running unused engines."""
    container = _build_zero_ai_container(tmp_path)
    seeded = await _seed_local_search_data(container.store, container.tabular_store)

    service = LocalVaultSearchService(store=container.store, tabular_store=container.tabular_store)
    container.local_search_service = service

    calls = {"doc": 0, "tab": 0}
    orig_doc = service._search_documents_sync
    orig_tab = service._search_tabular

    def tracked_doc(*args: Any, **kwargs: Any) -> Any:
        calls["doc"] += 1
        return orig_doc(*args, **kwargs)

    async def tracked_tab(*args: Any, **kwargs: Any) -> Any:
        calls["tab"] += 1
        return await orig_tab(*args, **kwargs)

    service._search_documents_sync = tracked_doc  # type: ignore[method-assign]
    service._search_tabular = tracked_tab  # type: ignore[method-assign]

    app = create_app(container)
    with TestClient(app) as client:
        sess = client.post("/api/chat/sessions", json={"mode": "search"}).json()
        sid = sess["id"]

        # 1. Initial "all" search writes 1 history turn and invokes each engine once
        r_all = client.post(
            "/api/vault/search",
            json={
                "query": "8308.90.10",
                "session_id": sid,
                "source_kind": "all",
                "save_to_history": True,
            },
        )
        assert r_all.status_code == 200
        assert calls == {"doc": 1, "tab": 1}
        assert len(client.get(f"/api/chat/sessions/{sid}/messages").json()) == 1

        # 2. Switch to tabular & document with save_to_history=False -> 0 extra DB searches, 1 turn
        r_tab = client.post(
            "/api/vault/search",
            json={
                "query": "8308.90.10",
                "session_id": sid,
                "source_kind": "tabular",
                "file_ids": [seeded["fid_tab"]],
                "save_to_history": False,
            },
        )
        assert r_tab.status_code == 200
        assert r_tab.json()["counts"]["tabular"] == 29
        assert all(h["kind"] == "tabular" for h in r_tab.json()["results"])
        assert calls == {"doc": 1, "tab": 1}

        r_doc = client.post(
            "/api/vault/search",
            json={
                "query": "8308.90.10",
                "session_id": sid,
                "source_kind": "document",
                "file_ids": [seeded["fid_pdf"]],
                "save_to_history": False,
            },
        )
        assert r_doc.status_code == 200
        assert [h["file_id"] for h in r_doc.json()["results"]] == [seeded["fid_pdf"]]
        assert calls == {"doc": 1, "tab": 1}
        assert len(client.get(f"/api/chat/sessions/{sid}/messages").json()) == 1

        # 3. bypass_cache=True re-runs only needed engine while keeping history clean
        r_refresh = client.post(
            "/api/vault/search",
            json={
                "query": "8308.90.10",
                "session_id": sid,
                "source_kind": "document",
                "file_ids": [seeded["fid_pdf"]],
                "save_to_history": False,
                "bypass_cache": True,
            },
        )
        assert r_refresh.status_code == 200
        assert calls == {"doc": 2, "tab": 1}
        assert len(client.get(f"/api/chat/sessions/{sid}/messages").json()) == 1

        # 4. Vault change invalidates cache fingerprint automatically
        fid_new = await container.store.upsert_vault_file_with_chunks(
            rel_path="legal/supplement_8308.md",
            collection="legal",
            title="supplement_8308.md",
            file_ext=".md",
            sha256="sha-supp-8308",
            size_bytes=200,
            mtime_ns=77,
            track="track_c",
            status="indexed",
            status_message="",
            chunks=[
                ChunkSpec(
                    chunk_index=0,
                    content="Bổ sung hướng dẫn phân loại mã 8308.90.10 cho phụ kiện mới.",
                    token_count=12,
                    page_start=None,
                    page_end=None,
                    section_path="Mục 1",
                    line_start=1,
                    line_end=1,
                )
            ],
            embeddings=[deterministic_vector("8308.90.10 supplement")],
        )
        r_after_sync = client.post(
            "/api/vault/search",
            json={"query": "8308.90.10", "source_kind": "all"},
        )
        assert r_after_sync.status_code == 200
        assert any(h["file_id"] == fid_new for h in r_after_sync.json()["results"])
        assert calls == {"doc": 3, "tab": 2}

        # 5. Fresh query scoped to single source_kind never invokes the opposite engine
        service.clear_cache()
        r_doc_only = client.post(
            "/api/vault/search",
            json={"query": "111-15-9", "source_kind": "document"},
        )
        assert r_doc_only.status_code == 200
        assert calls == {"doc": 4, "tab": 2}

        r_tab_only = client.post(
            "/api/vault/search",
            json={"query": "8308.90.10", "source_kind": "tabular"},
        )
        assert r_tab_only.status_code == 200
        assert calls == {"doc": 4, "tab": 3}
