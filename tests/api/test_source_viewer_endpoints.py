"""Tests for upgraded source viewer APIs (preview, tabular, PDF, context, raw)."""

import json
import zipfile
from pathlib import Path

import pymupdf
from fastapi.testclient import TestClient

from myrag.ai.system_one import SystemOneJudge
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


def _build_two_sheet_xlsx(path: Path) -> None:
    content_types = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" '
        'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        '<Override PartName="/xl/worksheets/sheet2.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        "</Types>"
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="xl/workbook.xml"/>'
        "</Relationships>"
    )
    wb = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets>'
        '<sheet name="Rates" sheetId="1" r:id="rId1"/>'
        '<sheet name="Notes" sheetId="2" r:id="rId2"/>'
        "</sheets>"
        "</workbook>"
    )
    wb_rels = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        'Target="worksheets/sheet1.xml"/>'
        '<Relationship Id="rId2" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        'Target="worksheets/sheet2.xml"/>'
        "</Relationships>"
    )
    sheet1 = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        "<sheetData>"
        '<row r="1">'
        '<c r="A1" t="inlineStr"><is><t>Code</t></is></c>'
        '<c r="B1" t="inlineStr"><is><t>Value</t></is></c>'
        "</row>"
        '<row r="2">'
        '<c r="A2" t="inlineStr"><is><t>A-100</t></is></c>'
        '<c r="B2" t="inlineStr"><is><t>5%</t></is></c>'
        "</row>"
        '<row r="3">'
        '<c r="A3" t="inlineStr"><is><t>A-200</t></is></c>'
        '<c r="B3" t="inlineStr"><is><t>10%</t></is></c>'
        "</row>"
        "</sheetData>"
        "</worksheet>"
    )
    sheet2 = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        "<sheetData>"
        '<row r="1">'
        '<c r="A1" t="inlineStr"><is><t>Topic</t></is></c>'
        '<c r="B1" t="inlineStr"><is><t>Detail</t></is></c>'
        "</row>"
        '<row r="2">'
        '<c r="A2" t="inlineStr"><is><t>Rule 1</t></is></c>'
        '<c r="B2" t="inlineStr"><is><t>Keep docs 5 years</t></is></c>'
        "</row>"
        "</sheetData>"
        "</worksheet>"
    )
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", rels)
        zf.writestr("xl/workbook.xml", wb)
        zf.writestr("xl/_rels/workbook.xml.rels", wb_rels)
        zf.writestr("xl/worksheets/sheet1.xml", sheet1)
        zf.writestr("xl/worksheets/sheet2.xml", sheet2)


def _build_container(tmp_path: Path) -> AppContainer:
    vault_dir = tmp_path / "vault"
    index_dir = tmp_path / "index"
    (vault_dir / "docs").mkdir(parents=True, exist_ok=True)

    (vault_dir / "docs" / "long_guide.md").write_text(
        "# Section 1\nIntro paragraph alpha.\n\n"
        "# Section 2\nMiddle paragraph beta about key rotation.\n\n"
        "# Section 3\nClosing paragraph gamma.\n",
        encoding="utf-8",
    )

    doc = pymupdf.open()
    p1 = doc.new_page()
    p1.insert_text((72, 72), "Page one header summary.")
    p2 = doc.new_page()
    p2.insert_text((72, 120), "Page two special clause retention 730 days mandatory.")
    (vault_dir / "docs" / "native_track_c.pdf").write_bytes(doc.tobytes())
    doc.close()

    _build_two_sheet_xlsx(vault_dir / "docs" / "tariff.xlsx")

    cfg = MyRAGSettings(
        LLM_API_KEY="fake-llm",
        DECISION_MODEL_API_KEY="fake-s1",
        EMBEDDING_MODEL_API_KEY="fake-emb",
        MYRAG_VAULT_DIR=vault_dir,
        MYRAG_INDEX_DIR=index_dir,
        MYRAG_CHUNK_SIZE=45,
        MYRAG_CHUNK_OVERLAP=0,
    )
    store = LocalStore(cfg.sqlite_path, embedding_dim=1024)
    tabular_store = TabularStore(cfg.duckdb_path)
    embedder = FakeEmbeddingAdapter()
    llm = FakeLLMAdapter(["Retention is 730 days [native_track_c.pdf | Trang 2]."])
    judge = SystemOneJudge(FakeSystemOneAdapter())
    vault_sync = VaultSync(
        connector=LocalFolderConnector(vault_dir),
        store=store,
        embedder=embedder,
        tabular_store=tabular_store,
        pdf_track=None,  # Native PDF uses Track C (no pre-rendered page_cache)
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
        llm=llm,
        judge=judge,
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
        chat_rag=chat_rag,
        gdrive_mirror=gdrive_mirror,
        memory_manager=memory_manager,
        conflict_resolver=conflict_resolver,
    )


def test_source_viewer_endpoints_all_formats(tmp_path: Path) -> None:
    container = _build_container(tmp_path)
    app = create_app(container=container)

    with TestClient(app) as client:
        sync_resp = client.post("/api/vault/sync")
        assert sync_resp.status_code == 200
        assert sync_resp.json()["added"] == 3

        tree = client.get("/api/vault/tree").json()
        files_by_title = {
            f["title"]: f for col in tree["collections"] for f in col["files"]
        }
        pdf_file = files_by_title["native_track_c.pdf"]
        xlsx_file = files_by_title["tariff.xlsx"]

        # 1. Track C native PDF renders PNG on-demand & returns highlight bboxes in /meta
        page2_png = client.get(f"/api/vault/pages/{pdf_file['id']}/2?width=1240")
        assert page2_png.status_code == 200
        assert page2_png.headers["content-type"] == "image/png"
        assert page2_png.content[:4] == b"\x89PNG"

        # Find chunk on page 2 by streaming a chat query
        sess = client.post("/api/chat/sessions", json={"title": "Test"}).json()
        stream_res = client.post(
            "/api/chat/stream",
            json={
                "session_id": sess["id"],
                "query": "What is the retention rule on page two?",
                "file_ids": [pdf_file["id"]],
            },
        )
        assert stream_res.status_code == 200
        messages = client.get(f"/api/chat/sessions/{sess['id']}/messages").json()
        assistant_msg = next(m for m in messages if m["role"] == "assistant")
        assert len(assistant_msg["citations"]) >= 1
        pdf_cit = assistant_msg["citations"][0]
        assert pdf_cit["page_image_url"] == f"/api/vault/pages/{pdf_file['id']}/2"

        meta_res = client.get(
            f"/api/vault/pages/{pdf_file['id']}/2/meta?chunk_id={pdf_cit['chunk_id']}"
        )
        assert meta_res.status_code == 200
        meta_json = meta_res.json()
        assert meta_json["total_pages"] == 2
        assert meta_json["is_ocr"] is False
        assert len(meta_json["highlights"]) >= 1

        # 2. Historical citation preview verifies PDF chunk and returns generation
        hist_pdf = client.get(
            f"/api/vault/historical-citations/{assistant_msg['id']}/0/preview"
        )
        assert hist_pdf.status_code == 200
        hist_pdf_json = hist_pdf.json()
        assert hist_pdf_json["verified"] is True
        assert hist_pdf_json["generation"]
        assert hist_pdf_json["total_pages"] == 2
        assert hist_pdf_json["page_image_url"] == f"/api/vault/pages/{pdf_file['id']}/2"

        # 3. Tabular preview returns available_sheets, total_rows, window bounds
        tab_res = client.get(
            f"/api/vault/tabular/{xlsx_file['id']}/Rates?row_index=2&radius=15"
        )
        assert tab_res.status_code == 200
        tab_json = tab_res.json()
        assert tab_json["available_sheets"] == ["Rates", "Notes"]
        assert tab_json["total_rows"] >= 2
        assert tab_json["target_row"] == 2
        assert tab_json["window_start"] is not None

        # Historical preview for tabular citation
        hist_tab_msg_id = "msg-tab-test"
        import asyncio

        asyncio.run(
            container.store.add_message(
                session_id=sess["id"],
                role="assistant",
                content="Rate is 5%.",
                citations=[
                    {
                        "source_type": "tabular",
                        "chunk_id": -1,
                        "file_id": xlsx_file["id"],
                        "title": "tariff.xlsx",
                        "rel_path": xlsx_file["rel_path"],
                        "collection": "docs",
                        "label": "tariff.xlsx | Sheet Rates, Row 2",
                        "sheet_name": "Rates",
                        "row_index": 2,
                        "excerpt": "A-100 | 5%",
                        "content": "A-100 | 5%",
                    }
                ],
                metadata={},
            )
        )
        msgs_after = client.get(f"/api/chat/sessions/{sess['id']}/messages").json()
        hist_tab_msg_id = msgs_after[-1]["id"]
        hist_tab = client.get(
            f"/api/vault/historical-citations/{hist_tab_msg_id}/0/preview"
        )
        assert hist_tab.status_code == 200
        hist_tab_json = hist_tab.json()
        assert hist_tab_json["verified"] is True
        assert hist_tab_json["tabular_preview"]["available_sheets"] == ["Rates", "Notes"]

        # 4. Chunk context window endpoint for Markdown/DOCX/TXT
        md_file = files_by_title["long_guide.md"]
        chunks_md = asyncio.run(container.store.list_chunks_for_file(md_file["id"], limit=10))
        mid_chunk = chunks_md[len(chunks_md) // 2]
        mid_id = int(mid_chunk.get("chunk_id") or mid_chunk.get("id"))
        ctx_res = client.get(f"/api/vault/chunks/{mid_id}/context?radius=2")
        assert ctx_res.status_code == 200
        ctx_json = ctx_res.json()
        assert ctx_json["file_ext"] == ".md"
        assert ctx_json["total_chunks"] == len(chunks_md)
        assert ctx_json["target_chunk_id"] == mid_id
        assert len(ctx_json["chunks"]) == len(chunks_md)

        # 5. Raw file endpoint serves read-only file & rejects out-of-range/missing
        raw_res = client.get(f"/api/vault/files/{pdf_file['id']}/raw")
        assert raw_res.status_code == 200
        assert raw_res.content[:4] == b"%PDF"

        missing_hist = client.get(
            f"/api/vault/historical-citations/{hist_tab_msg_id}/99/preview"
        )
        assert missing_hist.status_code == 404
        assert json.loads(missing_hist.text)
