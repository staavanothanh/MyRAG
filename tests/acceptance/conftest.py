"""Isolated real-workbook acceptance fixtures; no application settings or live services."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

import pytest

from myrag.db.store import LocalStore
from myrag.db.tabular_store import TabularStore
from myrag.ingest.vault_sync import LocalFolderConnector, VaultSync
from tests.fakes import FakeEmbeddingAdapter, FakeLLMAdapter


class CatalogSQLAdapter(FakeLLMAdapter):
    """Return a configured plan; generate SQL only from catalog offered to the model."""

    def __init__(self, *, title: str = "A.xlsx", sheet: str = "Data", row: int = 2):
        super().__init__()
        self.title = title
        self.sheet = sheet
        self.row = row
        self.sql_catalogs: list[list[dict[str, Any]]] = []

    async def complete(self, messages, **kwargs):
        self.calls.append(messages)
        prompt = messages[-1]["content"]
        if "Catalog:\n" in prompt:
            offered = json.loads(prompt.split("Catalog:\n", 1)[1].split("\n\nQuestion:", 1)[0])
            self.sql_catalogs.append(offered)
            return f'SELECT * FROM "{offered[0]["table_name"]}" WHERE row_index = {self.row}'
        return json.dumps(
            {
                "standalone_query": "Find the selected workbook value",
                "mode": "tabular",
                "intent": "lookup",
                "target_files": [self.title],
                "target_sheets": [self.sheet],
                "searches": [{"term": "item"}],
            }
        )


def write_workbook(path: Path, rows: list[list[str]], sheet: str = "Data") -> None:
    """Write a valid small OOXML workbook without additional spreadsheet dependencies."""
    ns = "http://schemas.openxmlformats.org"
    cells = []
    for row_index, row in enumerate(rows, 1):
        values = "".join(
            f'<c r="{chr(65 + col)}{row_index}" t="inlineStr"><is><t>{escape(value)}</t></is></c>'
            for col, value in enumerate(row)
        )
        cells.append(f'<row r="{row_index}">{values}</row>')
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(
            "[Content_Types].xml",
            (
                f'<Types xmlns="{ns}/package/2006/content-types">'
                '<Default Extension="rels" '
                'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                '<Default Extension="xml" ContentType="application/xml"/>'
                '<Override PartName="/xl/workbook.xml" '
                'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                '<Override PartName="/xl/worksheets/sheet1.xml" '
                'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                "</Types>"
            ),
        )
        z.writestr(
            "_rels/.rels",
            (
                f'<Relationships xmlns="{ns}/package/2006/relationships">'
                f'<Relationship Id="rId1" Type="{ns}/officeDocument/2006/'
                'relationships/officeDocument" '
                'Target="xl/workbook.xml"/>'
                "</Relationships>"
            ),
        )
        z.writestr(
            "xl/workbook.xml",
            (
                f'<workbook xmlns="{ns}/spreadsheetml/2006/main" '
                f'xmlns:r="{ns}/officeDocument/2006/relationships">'
                f'<sheets><sheet name="{escape(sheet)}" sheetId="1" r:id="rId1"/>'
                "</sheets></workbook>"
            ),
        )
        z.writestr(
            "xl/_rels/workbook.xml.rels",
            (
                f'<Relationships xmlns="{ns}/package/2006/relationships">'
                f'<Relationship Id="rId1" Type="{ns}/officeDocument/2006/relationships/worksheet" '
                'Target="worksheets/sheet1.xml"/>'
                "</Relationships>"
            ),
        )
        z.writestr(
            "xl/worksheets/sheet1.xml",
            (
                f'<worksheet xmlns="{ns}/spreadsheetml/2006/main">'
                f"<sheetData>{''.join(cells)}</sheetData></worksheet>"
            ),
        )


class OrderedStore(LocalStore):
    """Exercise both DB result orders without replacing ingestion or catalog contents."""

    reverse_catalog = False

    async def list_tabular_catalog(self, collections=None, file_ids=None):
        actual = await super().list_tabular_catalog(collections=collections, file_ids=file_ids)
        return list(reversed(actual)) if self.reverse_catalog else actual


@pytest.fixture(params=[False, True], ids=["catalog-forward", "catalog-reversed"])
async def workbook_pair(tmp_path, request):
    vault = tmp_path / "vault"
    vault.mkdir()
    for title, value in [("A.xlsx", "11"), ("B.xlsx", "97")]:
        write_workbook(vault / title, [["Item", "Description", "Value"], ["item", "Widget", value]])
    originals = {p.name: p.read_bytes() for p in vault.iterdir()}
    store = OrderedStore(tmp_path / "index" / "myrag.sqlite", embedding_dim=1024)
    store.reverse_catalog = request.param
    await store.initialize()
    tstore = TabularStore(tmp_path / "index" / "myrag.duckdb")
    syncer = VaultSync(
        connector=LocalFolderConnector(vault),
        store=store,
        embedder=FakeEmbeddingAdapter(),
        tabular_store=tstore,
        index_dir=tmp_path / "index",
    )
    report = await syncer.sync()
    assert report.errors == []
    assert report.added == 2
    yield store, tstore, vault, syncer
    assert {p.name: p.read_bytes() for p in vault.iterdir()} == originals
