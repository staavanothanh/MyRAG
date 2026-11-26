"""Slice 2.2 TDD tests for Track A (.xlsx / .csv) ingestion into DuckDB + SQLite catalog."""

import io
import zipfile
from pathlib import Path

import pytest

from myrag.db.store import LocalStore
from myrag.db.tabular_store import TabularStore
from myrag.ingest.vault_sync import LocalFolderConnector, VaultSync
from tests.fakes import FakeEmbeddingAdapter


def _build_minimal_xlsx_with_merged_header(path: Path) -> None:
    """Create a real valid .xlsx zip with merged 2-row headers without requiring openpyxl."""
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
        '<sheets><sheet name="Rates" sheetId="1" r:id="rId1"/></sheets>'
        "</workbook>"
    )
    wb_rels = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        'Target="worksheets/sheet1.xml"/>'
        "</Relationships>"
    )
    # Row 1: wide banner A1:D1
    # Row 2-3: merged header (A2:A3 Code, B2:B3 Item Name, C2:D2 Tax Rate -> C3 2025, D3 2026)
    # Row 4-6: data rows (group + dash-indent children)
    sheet1 = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        "<sheetData>"
        '<row r="1"><c r="A1" t="inlineStr"><is><t>Annual Tariff Schedule</t></is></c></row>'
        '<row r="2">'
        '<c r="A2" t="inlineStr"><is><t>Code</t></is></c>'
        '<c r="B2" t="inlineStr"><is><t>Product</t></is></c>'
        '<c r="C2" t="inlineStr"><is><t>Tax Rate</t></is></c>'
        "</row>"
        '<row r="3">'
        '<c r="C3" t="inlineStr"><is><t>2025</t></is></c>'
        '<c r="D3" t="inlineStr"><is><t>2026</t></is></c>'
        "</row>"
        '<row r="4">'
        '<c r="A4" t="inlineStr"><is><t>8471</t></is></c>'
        '<c r="B4" t="inlineStr"><is><t>Computers</t></is></c>'
        "</row>"
        '<row r="5">'
        '<c r="A5" t="inlineStr"><is><t>847130</t></is></c>'
        '<c r="B5" t="inlineStr"><is><t>- Portable laptops</t></is></c>'
        '<c r="C5" t="inlineStr"><is><t>5%</t></is></c>'
        '<c r="D5" t="inlineStr"><is><t>0%</t></is></c>'
        "</row>"
        "</sheetData>"
        '<mergeCells count="4">'
        '<mergeCell ref="A1:D1"/>'
        '<mergeCell ref="A2:A3"/>'
        '<mergeCell ref="B2:B3"/>'
        '<mergeCell ref="C2:D2"/>'
        "</mergeCells>"
        "</worksheet>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", rels)
        zf.writestr("xl/workbook.xml", wb)
        zf.writestr("xl/_rels/workbook.xml.rels", wb_rels)
        zf.writestr("xl/worksheets/sheet1.xml", sheet1)
    path.write_bytes(buf.getvalue())


@pytest.mark.asyncio
async def test_vault_sync_track_a_xlsx_and_csv_lifecycle(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    (vault / "trade").mkdir(parents=True)
    xlsx_path = vault / "trade" / "schedule.xlsx"
    _build_minimal_xlsx_with_merged_header(xlsx_path)

    csv_path = vault / "trade" / "bom.csv"
    csv_path.write_text(
        "part_no,desc,qty\nPN-100,Resistor,50\nPN-200,Capacitor,20\n", encoding="utf-8"
    )

    store = LocalStore(tmp_path / "index" / "myrag.sqlite", embedding_dim=1024)
    await store.initialize()
    tstore = TabularStore(tmp_path / "index" / "tabular.duckdb")
    embedder = FakeEmbeddingAdapter()

    syncer = VaultSync(
        connector=LocalFolderConnector(vault),
        store=store,
        embedder=embedder,
        tabular_store=tstore,
        index_dir=tmp_path / "index",
    )
    report = await syncer.sync()
    assert report.added == 2
    assert report.errors == []

    catalog = await store.list_tabular_catalog(collections=["trade"])
    assert len(catalog) == 2
    rates_meta = next(c for c in catalog if c["sheet_name"] == "Rates")
    headers = [col["header"] for col in rates_meta["columns"]]
    assert "Tax Rate > 2025" in headers
    assert "Tax Rate > 2026" in headers

    sql_col_2026 = next(col["sql_name"] for col in rates_meta["columns"] if "2026" in col["header"])
    tbl = rates_meta["table_name"]
    qres = await tstore.query_readonly(
        f'SELECT row_index, parent_context, "{sql_col_2026}" FROM "{tbl}" WHERE "code" = \'847130\''
    )
    assert qres.row_count == 1
    assert qres.rows[0]["row_index"] == 5
    assert qres.rows[0][sql_col_2026] == "0%"

    # Delete CSV -> drops its DuckDB table cleanly
    csv_path.unlink()
    rep2 = await syncer.sync()
    assert rep2.deleted == 1
    cat_after = await store.list_tabular_catalog(collections=["trade"])
    assert len(cat_after) == 1
