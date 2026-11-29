"""M3/M6 generic hierarchy behavior through real extraction and query evidence."""

import pytest

from myrag.db.store import LocalStore
from myrag.db.tabular_store import TabularStore
from myrag.ingest.track_a_tabular import extract_track_a
from myrag.ingest.vault_sync import LocalFolderConnector, VaultSync
from myrag.rag.tabular_query import TabularQueryEngine
from tests.acceptance.conftest import CatalogSQLAdapter, write_workbook
from tests.fakes import FakeEmbeddingAdapter


@pytest.mark.asyncio
async def test_ingest_note_does_not_become_parent_of_orphan():
    result = await extract_track_a(
        rel_path="inventory.csv",
        title="inventory.csv",
        file_ext=".csv",
        raw=(b"Item,Description,Value\n,Maintenance note only,\nleaf,- Orphan component,7\n"),
    )
    orphan = result.sheets[0].rows[-1]
    assert orphan["parent_context"] == "", "A note is not a real hierarchy root"


@pytest.mark.asyncio
async def test_ingest_three_depths_excludes_note_and_uses_all_structural_ancestors():
    result = await extract_track_a(
        rel_path="inventory.csv",
        title="inventory.csv",
        file_ext=".csv",
        raw=(
            b"Item,Description,Value,Owner\n"
            b",Maintenance note only,,\n"
            b"R,Warehouse assemblies,0,Team\n"
            b"A,- Mechanical assemblies,1,Team\n"
            b"B,- - Gear assemblies,2,Team\n"
            b"C,- - - Final component,3,Team\n"
        ),
    )
    parent = result.sheets[0].rows[-1]["parent_context"]
    assert "Maintenance note" not in parent
    assert all(
        text in parent
        for text in [
            "Warehouse assemblies",
            "Mechanical assemblies",
            "Gear assemblies",
        ]
    )
    assert "Final component" not in parent


@pytest.mark.asyncio
@pytest.mark.parametrize("selected_count", [1, 6], ids=["single-row", "six-rows"])
async def test_query_hierarchy_survives_thirty_siblings_and_result_size(tmp_path, selected_count):
    vault = tmp_path / "vault"
    vault.mkdir()
    rows = [
        ["Item", "Description", "Value", "Owner"],
        ["R", "Warehouse assemblies", "0", "Team"],
        ["A", "- Mechanical assemblies", "1", "Team"],
        ["B", "- - Gear assemblies", "2", "Team"],
    ]
    rows += [[f"C{i}", f"- - - Part {i}", str(i), "Team"] for i in range(30)]
    write_workbook(vault / "inventory.xlsx", rows)
    store = LocalStore(tmp_path / "index" / "myrag.sqlite", embedding_dim=1024)
    await store.initialize()
    tstore = TabularStore(tmp_path / "index" / "myrag.duckdb")
    sync = VaultSync(
        connector=LocalFolderConnector(vault),
        store=store,
        embedder=FakeEmbeddingAdapter(),
        tabular_store=tstore,
        index_dir=tmp_path / "index",
    )
    report = await sync.sync()
    assert not report.errors
    meta = (await store.list_tabular_catalog())[0]

    class LastRowsSQL(CatalogSQLAdapter):
        async def complete(self, messages, **kwargs):
            self.calls.append(messages)
            return (
                f'SELECT * FROM "{meta["table_name"]}" '
                f"WHERE row_index > {len(rows) - selected_count} ORDER BY row_index"
            )

    bundle = await TabularQueryEngine(
        store=store,
        tabular_store=tstore,
        llm=LastRowsSQL(),
    ).query("Find final components", target_sheets=["Data"])
    assert not bundle.error
    assert len(bundle.evidences) == selected_count
    for evidence in bundle.evidences:
        assert all(
            name in evidence.summary_line
            for name in [
                "Warehouse assemblies",
                "Mechanical assemblies",
                "Gear assemblies",
            ]
        ), evidence.summary_line


@pytest.mark.asyncio
async def test_ingest_parent_row_index_identifies_direct_parent():
    result = await extract_track_a(
        rel_path="parts.csv",
        title="parts.csv",
        file_ext=".csv",
        raw=(b"Item,Description,Value\nR,Assembly,0\nA,- Module,1\nB,- - Part,2\n"),
    )
    rows = result.sheets[0].rows
    assert rows[-1].get("parent_row_index") == rows[-2]["row_index"]
    assert rows[-2].get("parent_row_index") == rows[-3]["row_index"]
    assert rows[-3].get("parent_row_index") is None
