"""Adversarial selected-sheet SQL exercised through the tabular engine."""

import pytest

from myrag.rag.sheet_ref import SheetRef
from myrag.rag.tabular_query import TabularQueryEngine
from tests.acceptance.conftest import CatalogSQLAdapter
from tests.acceptance.conftest import workbook_pair as pair  # noqa: F401


@pytest.mark.asyncio
async def test_sql_literal_other_table_does_not_change_evidence_identity(pair):  # noqa: F811
    store, tstore, _vault, _syncer = pair
    catalog = await store.list_tabular_catalog()
    a = next(s for s in catalog if s["title"] == "A.xlsx")
    b = next(s for s in catalog if s["title"] == "B.xlsx")

    class Adapter(CatalogSQLAdapter):
        async def complete(self, messages, **kwargs):
            return f'''SELECT * FROM "{a["table_name"]}" WHERE '{b["table_name"]}' != '' '''

    engine = TabularQueryEngine(store=store, tabular_store=tstore, llm=Adapter())
    result = await engine.query(
        "compare files",
        target_sheets=[SheetRef(a["file_id"], "Data"), SheetRef(b["file_id"], "Data")],
    )
    assert result.evidences, result.error
    assert all(e.file_id == a["file_id"] and "11" in e.summary_line for e in result.evidences)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("template", "allowed"),
    [
        ('SELECT * FROM main."{a}"', False),
        ('SELECT * FROM memory.main."{a}"', False),
        ('WITH "{a}" AS (SELECT * FROM "{b}") SELECT * FROM "{a}"', False),
        ('WITH c AS (SELECT * FROM "{a}") SELECT * FROM c JOIN "{b}" ON true', False),
        ('SELECT * FROM "{a}" WHERE row_index IN (SELECT row_index FROM "{b}")', False),
        ("SELECT * FROM read_csv('no-file')", False),
        ('WITH c AS (SELECT * FROM "{a}") SELECT * FROM (SELECT * FROM c) x', True),
    ],
)
async def test_adversarial_sql_at_engine_boundary(pair, template, allowed):  # noqa: F811
    store, tstore, _vault, _syncer = pair
    catalog = await store.list_tabular_catalog()
    a = next(s for s in catalog if s["title"] == "A.xlsx")
    b = next(s for s in catalog if s["title"] == "B.xlsx")

    class Adapter(CatalogSQLAdapter):
        async def complete(self, messages, **kwargs):
            return template.format(a=a["table_name"], b=b["table_name"])

    engine = TabularQueryEngine(store=store, tabular_store=tstore, llm=Adapter())
    result = await engine.query("lookup", target_sheets=[SheetRef(a["file_id"], "Data")])
    if allowed:
        assert result.evidences and all(e.file_id == a["file_id"] for e in result.evidences)
    else:
        assert result.error and not result.evidences
