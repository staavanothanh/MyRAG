"""Regression coverage for identical sheet names in independent workbooks."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pytest

from myrag.db.store import LocalStore
from myrag.db.tabular_store import TabularStore
from myrag.ingest.vault_sync import LocalFolderConnector, VaultSync
from myrag.rag.tabular_query import TabularQueryEngine
from tests.fakes import FakeEmbeddingAdapter
from tests.ingest.test_track_a_tabular import _build_minimal_xlsx_with_merged_header


def _workbook(path: Path, value: str) -> None:
    _build_minimal_xlsx_with_merged_header(path)
    original = path.read_bytes()
    out = io.BytesIO()
    with (
        zipfile.ZipFile(io.BytesIO(original)) as source,
        zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as target,
    ):
        for item in source.infolist():
            data = source.read(item.filename)
            if item.filename == "xl/workbook.xml":
                data = data.replace(b'name="Rates"', b'name="Data"')
            if item.filename == "xl/worksheets/sheet1.xml":
                data = data.replace(b"Portable laptops", value.encode("utf-8"))
            target.writestr(item, data)
    path.write_bytes(out.getvalue())


@pytest.mark.asyncio
async def test_two_workbooks_same_sheet_do_not_collide_in_duckdb(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    _workbook(vault / "a.xlsx", "- Alpha")
    _workbook(vault / "b.xlsx", "- Bravo")
    store = LocalStore(tmp_path / "index" / "test.sqlite", embedding_dim=1024)
    await store.initialize()
    tstore = TabularStore(tmp_path / "index" / "test.duckdb")
    report = await VaultSync(
        connector=LocalFolderConnector(vault),
        store=store,
        embedder=FakeEmbeddingAdapter(),
        tabular_store=tstore,
        index_dir=tmp_path / "index",
    ).sync()
    assert report.errors == []
    catalog = await store.list_tabular_catalog()
    assert len(catalog) == 2
    assert {row["sheet_name"] for row in catalog} == {"Data"}
    assert len({row["file_id"] for row in catalog}) == 2
    assert len({row["table_name"] for row in catalog}) == 2
    for entry, expected in zip(catalog, ("Alpha", "Bravo"), strict=True):
        result = await tstore.query_readonly(f'SELECT * FROM "{entry["table_name"]}"')
        assert any(expected in str(row) for row in result.rows)


@pytest.mark.parametrize("reverse", [False, True])
def test_ambiguous_bare_sheet_name_never_selects_a_workbook(reverse: bool) -> None:
    catalog = [
        {
            "file_id": fid,
            "title": f"{fid}.xlsx",
            "sheet_name": "Data",
            "table_name": fid,
            "row_count": 1,
            "banner": "",
            "columns": [],
            "sample_rows": [],
        }
        for fid in ("a", "b")
    ]
    if reverse:
        catalog.reverse()
    selected = TabularQueryEngine._select_candidate_catalog(catalog, "Data", ["Data"])
    assert selected == []
