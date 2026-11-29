"""Reserved metadata never overwrites workbook cells; hierarchy scanning obeys its cap."""

import pytest

from myrag.db.store import LocalStore
from myrag.db.tabular_store import TabularStore
from myrag.ingest.vault_sync import LocalFolderConnector, VaultSync
from myrag.rag.hierarchy import resolve_parent_context
from tests.acceptance.conftest import write_workbook
from tests.fakes import FakeEmbeddingAdapter


@pytest.mark.asyncio
async def test_reserved_and_duplicate_headers_preserve_every_cell_through_ingest(tmp_path):
    vault = tmp_path / "vault"
    vault.mkdir()
    headers = ["row_index", "Row Index", "parent_row_index", "parent_context", "Value", "Value"]
    values = [
        "user-row-a",
        "user-row-b",
        "user-parent-id",
        "user-parent-text",
        "value-left",
        "value-right",
    ]
    path = vault / "metadata.xlsx"
    write_workbook(path, [headers, values])
    original = path.read_bytes()
    store = LocalStore(tmp_path / "index" / "myrag.sqlite", embedding_dim=1024)
    await store.initialize()
    tstore = TabularStore(tmp_path / "index" / "myrag.duckdb")
    report = await VaultSync(
        connector=LocalFolderConnector(vault),
        store=store,
        embedder=FakeEmbeddingAdapter(),
        tabular_store=tstore,
        index_dir=tmp_path / "index",
    ).sync()
    assert not report.errors
    assert report.added == 1
    (sheet,) = await store.list_tabular_catalog()
    columns = sheet["columns"]
    names = [c["sql_name"] for c in columns]
    assert len(names) == len(headers) == len(set(n.casefold() for n in names))
    assert not {"row_index", "parent_row_index", "parent_context"}.intersection(names)
    assert [c["header"] for c in columns] == headers
    result = await tstore.query_readonly(f'SELECT * FROM "{sheet["table_name"]}"')
    (row,) = result.rows
    assert row["row_index"] == 2
    assert row["parent_row_index"] is None
    assert row["parent_context"] == ""
    assert [row[n] for n in names] == values
    assert path.read_bytes() == original


@pytest.mark.asyncio
async def test_hierarchy_cap_never_invents_unseen_root(tmp_path):
    tstore = TabularStore(tmp_path / "hierarchy.duckdb")
    rows = [
        {"row_index": 2, "item": "ROOT", "description": "Warehouse assemblies"},
        {"row_index": 3, "item": "GROUP", "description": "- Mechanical assemblies"},
        {"row_index": 4, "item": "OLD", "description": "- - Previous part"},
        {"row_index": 5, "item": "LEAF", "description": "- - Current part"},
    ]
    await tstore.load_sheet_from_rows("inventory", ["item", "description"], rows)
    capped = await resolve_parent_context(
        tabular_store=tstore, table_name="inventory", row=rows[-1], scan_cap=1
    )
    complete = await resolve_parent_context(
        tabular_store=tstore, table_name="inventory", row=rows[-1], scan_cap=10
    )
    assert capped == [], "Equal-depth sibling is not a parent, root outside cap is unknown"
    assert complete == ["Warehouse assemblies", "Mechanical assemblies"]
