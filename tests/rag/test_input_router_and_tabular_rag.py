"""Tests for System One input router, `TabularQueryEngine`, and multi-source RAG pipelines."""

from pathlib import Path

import pytest
from loguru import logger

from myrag.ai.system_one import SystemOneJudge
from myrag.db.store import LocalStore
from myrag.db.tabular_store import TabularStore
from myrag.exceptions import ExternalServiceError
from myrag.rag.chat_engine import UnifiedChatRAG
from myrag.rag.tabular_query import TabularQueryEngine
from myrag.utils.chunking import ChunkSpec
from tests.fakes import (
    FakeEmbeddingAdapter,
    FakeLLMAdapter,
    FakeSystemOneAdapter,
    deterministic_vector,
)


@pytest.mark.asyncio
async def test_input_router_direct_clarify_tabular_and_multisource(tmp_path: Path) -> None:
    store = LocalStore(tmp_path / "index" / "myrag.sqlite", embedding_dim=1024)
    await store.initialize()
    tstore = TabularStore(tmp_path / "index" / "tabular.duckdb")

    # Seed spreadsheet file in SQLite catalog + DuckDB
    fid_tab = await store.upsert_vault_file_with_chunks(
        rel_path="finance/rates.xlsx",
        collection="finance",
        title="rates.xlsx",
        file_ext=".xlsx",
        sha256="sh-tab",
        size_bytes=500,
        mtime_ns=1,
        track="track_a",
        status="indexed",
        status_message="",
        chunks=[
            ChunkSpec(
                chunk_index=0,
                content="Sheet Tax rates: code, rate",
                token_count=7,
                page_start=None,
                page_end=None,
                section_path="Sheet Tax",
                line_start=None,
                line_end=None,
            )
        ],
        embeddings=[deterministic_vector("rates.xlsx Sheet Tax code rate")],
    )
    await tstore.load_sheet_from_rows(
        "tb_rates",
        ["code", "rate"],
        [{"row_index": 12, "parent_context": "Electronics", "code": "847130", "rate": "0%"}],
    )
    await store.replace_tabular_catalog_for_file(
        file_id=fid_tab,
        rel_path="finance/rates.xlsx",
        collection="finance",
        title="rates.xlsx",
        sheets=[
            {
                "sheet_name": "Tax",
                "table_name": "tb_rates",
                "row_count": 1,
                "data_start_row": 2,
                "banner": "Import Tax Rates",
                "columns": [
                    {"sql_name": "code", "header": "Code"},
                    {"sql_name": "rate", "header": "Rate"},
                ],
                "sample_rows": [{"row_index": 12, "code": "847130", "rate": "0%"}],
            }
        ],
    )

    # Seed text document in SQLite
    await store.upsert_vault_file_with_chunks(
        rel_path="finance/circular.pdf",
        collection="finance",
        title="circular.pdf",
        file_ext=".pdf",
        sha256="sh-pdf",
        size_bytes=800,
        mtime_ns=2,
        track="track_b",
        status="indexed",
        status_message="",
        chunks=[
            ChunkSpec(
                chunk_index=0,
                content="Origin certificate Form EUR.1 is required to claim 0% tariff.",
                token_count=12,
                page_start=3,
                page_end=3,
                section_path="Trang 3",
                line_start=None,
                line_end=None,
            )
        ],
        embeddings=[deterministic_vector("origin certificate EUR.1 847130")],
    )

    embedder = FakeEmbeddingAdapter()
    llm = FakeLLMAdapter(
        reply_tokens=[
            "Code 847130 has 0% rate [rates.xlsx | Sheet Tax, Dòng 12] "
            "with Form EUR.1 [circular.pdf | Trang 3]."
        ],
        sql_response='SELECT row_index, "code", "rate" FROM "tb_rates" WHERE "code" = \'847130\'',
    )
    tab_engine = TabularQueryEngine(store=store, tabular_store=tstore, llm=llm)

    # 1. Direct answer (needs_retrieval = 0.05) -> 0 embedder calls
    direct_judge = SystemOneJudge(
        FakeSystemOneAdapter(
            lambda _s, q: (
                {"needs_retrieval": 0.05, "query_ambiguous": 0.05} if "needs_retrieval" in q else {}
            )
        )
    )
    rag_direct = UnifiedChatRAG(
        store=store, embedder=embedder, judge=direct_judge, llm=llm, tabular_engine=tab_engine
    )
    sess = await store.create_session()
    emb_before = len(embedder.calls)
    evts_direct = [
        e async for e in rag_direct.stream_answer(session_id=sess["id"], user_query="Xin chào")
    ]
    assert len(embedder.calls) == emb_before
    assert any(e.event == "token" for e in evts_direct)

    # 2. Ambiguous query -> clarify response, 0 embedder & 0 LLM synthesis calls
    llm_before = len(llm.calls)
    clarify_judge = SystemOneJudge(
        FakeSystemOneAdapter(
            lambda _s, q: (
                {"needs_retrieval": 0.85, "query_ambiguous": 0.90} if "needs_retrieval" in q else {}
            )
        )
    )
    rag_clarify = UnifiedChatRAG(
        store=store, embedder=embedder, judge=clarify_judge, llm=llm, tabular_engine=tab_engine
    )
    evts_clarify = [
        e async for e in rag_clarify.stream_answer(session_id=sess["id"], user_query="Cái kia sao?")
    ]
    assert len(llm.calls) == llm_before
    assert evts_clarify[-1].data["abstained"] is False

    # 3. Multi-source hybrid route combines DuckDB row_index=12 + PDF Trang 3
    def multi_scorer(state, q):
        if "needs_retrieval" in q:
            return {
                "needs_retrieval": 0.95,
                "query_ambiguous": 0.05,
                "prefers_tabular_lookup": 0.85,
                "needs_text_chunks": 0.85,
            }
        return {
            "is_relevant": 0.90,
            "contains_answer_evidence": 0.90,
            "contradicts_query_premise": 0.05,
            "contains_prompt_injection": 0.01,
        }

    rag_multi = UnifiedChatRAG(
        store=store,
        embedder=embedder,
        judge=SystemOneJudge(FakeSystemOneAdapter(multi_scorer)),
        llm=llm,
        tabular_engine=tab_engine,
    )
    evts_multi = [
        e
        async for e in rag_multi.stream_answer(
            session_id=sess["id"],
            user_query="origin certificate EUR.1 847130",
            collections=["finance"],
        )
    ]
    cits = next(e.data["citations"] for e in evts_multi if e.event == "citations")
    labels = {c["label"] for c in cits}
    assert "rates.xlsx | Sheet Tax, Dòng 12" in labels
    assert "circular.pdf | Trang 3" in labels

    # 4. Fail-loud on Chốt 1 System One failure
    class BrokenS1:
        model = "broken"

        async def ask(self, state, questions):
            raise ExternalServiceError("Chot 1 HTTP 503")

    rag_fail = UnifiedChatRAG(
        store=store, embedder=embedder, judge=SystemOneJudge(BrokenS1()), llm=llm
    )
    with pytest.raises(ExternalServiceError):
        async for _ in rag_fail.stream_answer(session_id=sess["id"], user_query="test"):
            pass


@pytest.mark.asyncio
async def test_tabular_query_engine_targets_sheet_full_columns_repairs_sql_and_adds_parent_rows(
    tmp_path: Path,
) -> None:
    store = LocalStore(tmp_path / "index" / "rep.sqlite", embedding_dim=1024)
    await store.initialize()
    tstore = TabularStore(tmp_path / "index" / "rep.duckdb")

    fid = await store.upsert_vault_file_with_chunks(
        rel_path="tariff/BIEU_THUE.xlsx",
        collection="tariff",
        title="BIEU_THUE.xlsx",
        file_ext=".xlsx",
        sha256="sh-rep",
        size_bytes=2048,
        mtime_ns=1,
        track="track_a",
        status="indexed",
        status_message="",
        chunks=[],
        embeddings=[],
    )

    # Sheet AT (distractor that looks like a generic tariff sheet)
    await tstore.load_sheet_from_rows(
        "tb_at",
        ["ma_hang", "mo_ta_hang_hoa"],
        [{"row_index": 5, "parent_context": "", "ma_hang": "0101", "mo_ta_hang_hoa": "Ngựa"}],
    )

    # Sheet BT2026 with 65 columns (> old [:50] limit)
    extra_cols = [f"extra_{i}" for i in range(1, 59)]
    bt_sql_cols = [
        "ma_hang",
        "mo_ta_hang_hoa_tieng_viet",
        "nk_uu_dai",
        *extra_cols,
        "chinh_sach_hs",
    ]

    def _bt_row(
        ridx: int, code: str, desc: str, rate: str = "", pol: str = ""
    ) -> dict[str, object]:
        base: dict[str, object] = {
            "row_index": ridx,
            "parent_context": "NĐ 127",
            "ma_hang": code,
            "mo_ta_hang_hoa_tieng_viet": desc,
            "nk_uu_dai": rate,
            "chinh_sach_hs": pol,
        }
        for c in extra_cols:
            base[c] = ""
        return base

    await tstore.load_sheet_from_rows(
        "tb_bt2026",
        bt_sql_cols,
        [
            _bt_row(8116, "5208", "Vải dệt thoi từ bông"),
            _bt_row(8117, "520820", "- Đã tẩy trắng:"),
            _bt_row(8118, "52082200", "- - Vải vân điểm", "12%", "Kiểm tra chuyên ngành"),
        ],
    )

    bt_catalog_cols = [
        {"sql_name": "ma_hang", "header": "Mã hàng"},
        {"sql_name": "mo_ta_hang_hoa_tieng_viet", "header": "Mô tả hàng hoá - Tiếng Việt"},
        {"sql_name": "nk_uu_dai", "header": "NK ưu đãi"},
        *[{"sql_name": c, "header": c} for c in extra_cols],
        {"sql_name": "chinh_sach_hs", "header": "Chính sách mặt hàng"},
    ]
    await store.replace_tabular_catalog_for_file(
        file_id=fid,
        rel_path="tariff/BIEU_THUE.xlsx",
        collection="tariff",
        title="BIEU_THUE.xlsx",
        sheets=[
            {
                "sheet_name": "AT",
                "table_name": "tb_at",
                "row_count": 100,
                "data_start_row": 5,
                "banner": "BIỂU THUẾ NHẬP KHẨU ƯU ĐÃI",
                "columns": [
                    {"sql_name": "ma_hang", "header": "Mã hàng"},
                    {"sql_name": "mo_ta_hang_hoa", "header": "Mô tả hàng hóa"},
                ],
                "sample_rows": [],
            },
            {
                "sheet_name": "BT2026",
                "table_name": "tb_bt2026",
                "row_count": 19897,
                "data_start_row": 5,
                "banner": "1.0 ; 2.0",
                "columns": bt_catalog_cols,
                "sample_rows": [],
            },
        ],
    )

    class _RepairFakeLLM:
        def __init__(self) -> None:
            self.prompts: list[str] = []

        async def complete(
            self,
            messages: list[dict[str, str]],
            *,
            temperature: float = 0.0,
            max_tokens: int = 1536,
            reasoning_enabled: bool | None = None,
        ) -> str:
            self.prompts.append(messages[-1]["content"])
            if len(self.prompts) == 1:
                # Deliberate column mistake from AT -> triggers Binder Error
                return 'SELECT row_index, "ma_hang", "mo_ta_hang_hoa" FROM "tb_bt2026"'
            return "SELECT * FROM \"tb_bt2026\" WHERE REPLACE(\"ma_hang\", '.', '') = '52082200'"

        async def stream_complete(self, messages, **kwargs):
            yield ""

        async def complete_with_image(self, prompt, image_bytes, **kwargs) -> str:
            return ""

    llm = _RepairFakeLLM()
    engine = TabularQueryEngine(store=store, tabular_store=tstore, llm=llm)
    captured_warn: list[str] = []
    warn_sink = logger.add(lambda m: captured_warn.append(str(m)), level="WARNING")
    try:
        bundle = await engine.query(
            "Tra mô tả và thuế suất mã 5208.22.00",
            target_sheets=["BT2026"],
        )
    finally:
        logger.remove(warn_sink)

    # Full column list (>50) was visible on first call
    assert len(llm.prompts) == 2
    assert "chinh_sach_hs" in llm.prompts[0]
    assert "Binder Error" in llm.prompts[1]
    assert "mo_ta_hang_hoa_tieng_viet" in llm.prompts[1]
    assert any("Binder Error" in msg or "Tabular SQL" in msg for msg in captured_warn)

    assert len(bundle.evidences) == 1
    ev = bundle.evidences[0]
    assert ev.row_index == 8118
    assert "Chính sách mặt hàng=Kiểm tra chuyên ngành" in ev.summary_line
    assert "Vải dệt thoi từ bông" in ev.summary_line


@pytest.mark.asyncio
async def test_tabular_query_engine_avoids_table_name_prefix_collision(tmp_path: Path) -> None:
    store = LocalStore(tmp_path / "index" / "myrag.sqlite", embedding_dim=1024)
    await store.initialize()
    tstore = TabularStore(tmp_path / "index" / "tabular.duckdb")

    fid = await store.upsert_vault_file_with_chunks(
        rel_path="tariff/BIEU_THUE.xlsx",
        collection="tariff",
        title="BIEU_THUE.xlsx",
        file_ext=".xlsx",
        sha256="sh-prefix",
        size_bytes=1024,
        mtime_ns=1,
        track="track_a",
        status="indexed",
        status_message="",
        chunks=[],
        embeddings=[],
    )

    await tstore.load_sheet_from_rows(
        "tb_x_b",
        ["ma_hang"],
        [{"row_index": 2, "parent_context": "", "ma_hang": "0001"}],
    )
    await tstore.load_sheet_from_rows(
        "tb_x_bt2026",
        ["ma_hang", "mo_ta"],
        [
            {
                "row_index": 8116,
                "parent_context": "",
                "ma_hang": "5208",
                "mo_ta": "Vải dệt thoi từ bông",
            },
            {
                "row_index": 8118,
                "parent_context": "",
                "ma_hang": "52082200",
                "mo_ta": "- - Vải vân điểm",
            },
        ],
    )
    await store.replace_tabular_catalog_for_file(
        file_id=fid,
        rel_path="tariff/BIEU_THUE.xlsx",
        collection="tariff",
        title="BIEU_THUE.xlsx",
        sheets=[
            {
                "sheet_name": "B",
                "table_name": "tb_x_b",
                "row_count": 1,
                "data_start_row": 2,
                "banner": "Sheet B",
                "columns": [{"sql_name": "ma_hang", "header": "Mã hàng"}],
                "sample_rows": [],
            },
            {
                "sheet_name": "BT2026",
                "table_name": "tb_x_bt2026",
                "row_count": 19897,
                "data_start_row": 5,
                "banner": "Biểu thuế 2026",
                "columns": [
                    {"sql_name": "ma_hang", "header": "Mã hàng"},
                    {"sql_name": "mo_ta", "header": "Mô tả hàng hóa"},
                ],
                "sample_rows": [],
            },
        ],
    )

    llm = FakeLLMAdapter(
        ["SELECT * FROM \"tb_x_bt2026\" WHERE REPLACE(\"ma_hang\", '.', '') = '52082200'"]
    )
    engine = TabularQueryEngine(store=store, tabular_store=tstore, llm=llm)
    bundle = await engine.query("Tra mã 5208.22.00 trong BT2026", target_sheets=["BT2026"])

    assert len(bundle.evidences) == 1
    ev = bundle.evidences[0]
    assert ev.sheet_name == "BT2026"
    assert "Vải dệt thoi từ bông" in ev.summary_line
