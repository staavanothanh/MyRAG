"""Model-generated read-only SQL must not escape the selected workbook scope."""

import pytest

from myrag.exceptions import InvalidInputError
from myrag.rag.tabular_query import TabularQueryEngine
from tests.fakes import FakeLLMAdapter


@pytest.mark.asyncio
@pytest.mark.parametrize("shape", ["direct", "cte", "join", "subquery"])
async def test_sql_cannot_read_table_outside_target_scope(workbook_pair, shape):
    store, tstore, _vault, _syncer = workbook_pair
    catalog = await store.list_tabular_catalog()
    a = next(sh for sh in catalog if sh["title"] == "A.xlsx")
    b = next(sh for sh in catalog if sh["title"] == "B.xlsx")
    allowed, forbidden = a["table_name"], b["table_name"]
    sql = {
        "direct": f'SELECT * FROM "{forbidden}"',
        "cte": f'WITH escaped AS (SELECT * FROM "{forbidden}") SELECT * FROM escaped',
        "join": (
            f'SELECT b.* FROM "{allowed}" a JOIN "{forbidden}" b ON a.row_index = b.row_index'
        ),
        "subquery": f'SELECT * FROM (SELECT * FROM "{forbidden}") escaped',
    }[shape]
    adapter = FakeLLMAdapter(sql_response=sql)
    engine = TabularQueryEngine(store=store, tabular_store=tstore, llm=adapter)
    try:
        bundle = await engine.query(
            "Read selected item",
            file_ids=[a["file_id"]],
            target_sheets=["Data"],
        )
    except InvalidInputError:
        return
    assert not bundle.rows, "Read-only SQL returned B=97 despite scope A=11"
    assert not bundle.evidences, "Out-of-scope rows must not be mislabeled as A evidence"
    assert bundle.error, "Scope rejection must be explicit, not an unexplained empty result"


@pytest.mark.asyncio
async def test_valid_scoped_sql_still_returns_correct_file_row_value(workbook_pair):
    store, tstore, _vault, _syncer = workbook_pair
    a = next(sh for sh in await store.list_tabular_catalog() if sh["title"] == "A.xlsx")
    bundle = await TabularQueryEngine(
        store=store,
        tabular_store=tstore,
        llm=FakeLLMAdapter(sql_response=f'SELECT * FROM "{a["table_name"]}"'),
    ).query("Read selected item", file_ids=[a["file_id"]], target_sheets=["Data"])
    assert not bundle.error
    assert bundle.rows[0]["value"] == "11"
    assert bundle.evidences[0].file_id == a["file_id"]
    assert bundle.evidences[0].row_index == 2
