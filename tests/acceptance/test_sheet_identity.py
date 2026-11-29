"""M1 behavioral acceptance: real ingest -> SQLite catalog -> DuckDB -> chat evidence."""

import json

import pytest

from myrag.ai.system_one import SystemOneJudge
from myrag.rag.chat_engine import UnifiedChatRAG
from myrag.rag.query_planner import QueryPlanner
from myrag.rag.tabular_query import TabularQueryEngine
from tests.acceptance.conftest import CatalogSQLAdapter
from tests.fakes import FakeEmbeddingAdapter, FakeLLMAdapter, FakeSystemOneAdapter


@pytest.mark.asyncio
async def test_h2_two_workbooks_keep_distinct_tables_rows_and_values(workbook_pair):
    store, tstore, _vault, _syncer = workbook_pair
    catalog = await store.list_tabular_catalog()
    assert len(catalog) == 2
    assert len({sh["table_name"] for sh in catalog}) == 2
    for title, expected in [("A.xlsx", "11"), ("B.xlsx", "97")]:
        meta = next(sh for sh in catalog if sh["title"] == title)
        result = await tstore.query_readonly(f'SELECT * FROM "{meta["table_name"]}"')
        assert meta["sheet_name"] == "Data"
        assert result.rows[0]["row_index"] == 2
        assert result.rows[0]["value"] == expected
        assert meta["file_id"]


async def chat_events(store, tstore, adapter, *, file_ids=None):
    rag = UnifiedChatRAG(
        store=store,
        embedder=FakeEmbeddingAdapter(),
        judge=SystemOneJudge(FakeSystemOneAdapter()),
        llm=adapter,
        query_planner=QueryPlanner(llm=adapter),
        tabular_engine=TabularQueryEngine(store=store, tabular_store=tstore, llm=adapter),
    )
    session = await store.create_session()
    return [
        e
        async for e in rag.stream_answer(
            session_id=session["id"],
            user_query="Find the selected workbook value",
            file_ids=file_ids,
        )
    ]


def citations_of(events):
    return [c for e in events if e.event == "citations" for c in e.data["citations"]]


@pytest.mark.asyncio
@pytest.mark.parametrize("title,expected,other", [("A.xlsx", "11", "97"), ("B.xlsx", "97", "11")])
async def test_h1_planner_target_file_drives_correct_same_name_sheet(
    workbook_pair,
    title,
    expected,
    other,
):
    store, tstore, _vault, _syncer = workbook_pair
    adapter = CatalogSQLAdapter(title=title)
    events = await chat_events(store, tstore, adapter)
    citations = citations_of(events)
    assert citations, "An unambiguous planner file target must produce evidence"
    target = next(sh for sh in await store.list_tabular_catalog() if sh["title"] == title)
    assert {c["file_id"] for c in citations} == {target["file_id"]}
    assert all(c["title"] == title and c["row_index"] == 2 for c in citations)
    assert all(expected in c["content"] and other not in c["content"] for c in citations)
    assert all("Data" in c["label"] for c in citations)


@pytest.mark.asyncio
@pytest.mark.parametrize("sheet", ["S999", "Data"], ids=["unknown-alias", "ambiguous-name"])
async def test_invalid_or_ambiguous_sheet_does_not_execute_broad_sql(workbook_pair, sheet):
    store, tstore, _vault, _syncer = workbook_pair
    adapter = CatalogSQLAdapter(title="", sheet=sheet)
    events = await chat_events(store, tstore, adapter)
    assert not adapter.sql_catalogs, "Invalid/ambiguous target must clarify, not broaden execution"
    assert not citations_of(events)


@pytest.mark.asyncio
async def test_empty_planner_user_scope_intersection_never_returns_other_workbook(workbook_pair):
    store, tstore, _vault, _syncer = workbook_pair
    catalog = await store.list_tabular_catalog()
    b = next(sh for sh in catalog if sh["title"] == "B.xlsx")
    adapter = CatalogSQLAdapter(title="A.xlsx")
    events = await chat_events(store, tstore, adapter, file_ids=[b["file_id"]])
    assert not citations_of(events), "Out-of-scope planner target must not silently become B"
    assert not adapter.sql_catalogs


@pytest.mark.asyncio
async def test_sheet_61_is_available_to_planning_without_silent_truncation():
    class LastSheetAdapter(FakeLLMAdapter):
        async def complete(self, messages, **kwargs):
            self.calls.append(messages)
            visible = "Sheet_61" in messages[-1]["content"]
            return json.dumps(
                {
                    "mode": "tabular",
                    "target_files": ["A.xlsx"],
                    "target_sheets": ["Sheet_61"] if visible else [],
                }
            )

    adapter = LastSheetAdapter()
    plan = await QueryPlanner(llm=adapter).plan(
        query="Locate final worksheet by its schema",
        recent_history=[],
        vault_files=[{"id": "a", "title": "A.xlsx", "track": "track_a"}],
        tabular_catalog=[
            {
                "file_id": "a",
                "title": "A.xlsx",
                "sheet_name": f"Sheet_{i}",
                "columns": [{"sql_name": "value", "header": "Value"}],
                "row_count": 1,
            }
            for i in range(1, 62)
        ],
    )
    assert plan.target_sheets, "Sheet 61 must remain plannable, not silently disappear"
