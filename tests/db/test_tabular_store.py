"""Tests for `TabularStore` (DuckDB read-only SQL), sheet catalog, and PDF page cache."""

from pathlib import Path

import pytest

from myrag.db.store import LocalStore
from myrag.db.tabular_store import TabularStore
from myrag.exceptions import DatabaseOperationError, InvalidInputError
from myrag.utils.chunking import ChunkSpec
from tests.fakes import deterministic_vector


@pytest.mark.asyncio
async def test_tabular_store_load_readonly_query_and_safety_guard(tmp_path: Path) -> None:
    duck_path = tmp_path / "index" / "tabular.duckdb"
    tstore = TabularStore(duck_path)

    loaded = await tstore.load_sheet_from_rows(
        table_name="tb_test_rates",
        columns=["code", "desc", "rate"],
        rows=[
            {
                "row_index": 5,
                "parent_context": "Group A",
                "code": "847130",
                "desc": "Laptop",
                "rate": "0%",
            },
            {
                "row_index": 6,
                "parent_context": "Group A",
                "code": "851713",
                "desc": "Phone",
                "rate": "5%",
            },
            {
                "row_index": 7,
                "parent_context": "Group B",
                "code": "852872",
                "desc": "TV",
                "rate": "10%",
            },
        ],
    )
    assert loaded == 3

    res = await tstore.query_readonly(
        'SELECT row_index, "code", "rate" FROM "tb_test_rates" WHERE "code" = \'851713\';'
    )
    assert res.columns == ["row_index", "code", "rate"]
    assert res.row_count == 1
    assert res.rows[0]["row_index"] == 6
    assert res.rows[0]["rate"] == "5%"

    win = await tstore.fetch_row_window("tb_test_rates", row_center=6, radius=1)
    assert [r["row_index"] for r in win.rows] == [5, 6, 7]

    res_norm = await tstore.query_readonly(
        'SELECT row_index, "code", "rate" FROM "tb_test_rates" '
        "WHERE REPLACE(\"code\", '.', '') = '851713';"
    )
    assert res_norm.row_count == 1
    assert res_norm.rows[0]["row_index"] == 6

    for unsafe in [
        'DROP TABLE "tb_test_rates"',
        'DELETE FROM "tb_test_rates"',
        "REPLACE INTO \"tb_test_rates\" VALUES (1, 'x', 'y', 'z', '1%')",
        "SELECT 1; DROP TABLE tb_test_rates",
        "COPY (SELECT 1) TO 'evil.csv'",
        "PRAGMA database_list",
    ]:
        with pytest.raises(InvalidInputError):
            await tstore.query_readonly(unsafe)

    await tstore.drop_tables(["tb_test_rates"])
    with pytest.raises(DatabaseOperationError):
        await tstore.query_readonly('SELECT * FROM "tb_test_rates"')


@pytest.mark.asyncio
async def test_local_store_tabular_catalog_and_page_cache(tmp_path: Path) -> None:
    store = LocalStore(tmp_path / "index" / "myrag.sqlite", embedding_dim=1024)
    await store.initialize()

    file_id = await store.upsert_vault_file_with_chunks(
        rel_path="sheets/sample.xlsx",
        collection="sheets",
        title="sample.xlsx",
        file_ext=".xlsx",
        sha256="sha-xlsx",
        size_bytes=1234,
        mtime_ns=10,
        track="track_a",
        status="indexed",
        status_message="",
        chunks=[
            ChunkSpec(
                chunk_index=0,
                content="Sheet Rates columns: code, rate",
                token_count=8,
                page_start=None,
                page_end=None,
                section_path="Rates",
                line_start=None,
                line_end=None,
                page_image_rel_path="page_cache/abc/p0001.png",
            )
        ],
        embeddings=[deterministic_vector("Sheet Rates code rate")],
    )

    detail = await store.get_chunk_by_id(1)
    assert detail.page_image_rel_path == "page_cache/abc/p0001.png"

    await store.replace_tabular_catalog_for_file(
        file_id=file_id,
        rel_path="sheets/sample.xlsx",
        collection="sheets",
        title="sample.xlsx",
        sheets=[
            {
                "sheet_name": "Rates",
                "table_name": "tb_sample_rates",
                "row_count": 3,
                "data_start_row": 5,
                "banner": "Tariff Table",
                "columns": [{"sql_name": "code", "header": "Item Code"}],
                "sample_rows": [{"row_index": 5, "code": "847130"}],
            }
        ],
    )
    cat = await store.list_tabular_catalog(collections=["sheets"])
    assert len(cat) == 1
    assert cat[0]["table_name"] == "tb_sample_rates"
    assert len(await store.list_tabular_catalog(file_ids=[file_id])) == 1
    assert await store.list_tabular_catalog(file_ids=["nonexistent-file-id"]) == []
    assert await store.get_tabular_table_names_for_file("sheets/sample.xlsx") == ["tb_sample_rates"]

    sheet_meta = await store.get_tabular_sheet(file_id, "Rates")
    assert sheet_meta["table_name"] == "tb_sample_rates"

    await store.upsert_page_cache(
        page_sha256="pg-hash-1",
        rel_path="docs/scan.pdf",
        page_num=1,
        png_rel_path="page_cache/doc1/p0001.png",
        ocr_markdown="# Heading\nScanned line",
        is_scanned=True,
        has_visual_content=False,
    )
    cached = await store.get_page_cache("pg-hash-1")
    assert cached is not None
    assert cached["ocr_markdown"] == "# Heading\nScanned line"
    assert cached["is_scanned"] is True
