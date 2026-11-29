"""Public chat identity follows the parsed table, never a table name in SQL text."""

import json

import pytest

from tests.acceptance.conftest import CatalogSQLAdapter
from tests.acceptance.test_sheet_identity import chat_events, citations_of


@pytest.mark.asyncio
@pytest.mark.parametrize("stage", ["initial", "repair"])
async def test_sql_literal_cannot_relabel_selected_workbook_in_public_chat(workbook_pair, stage):
    store, tstore, _vault, _syncer = workbook_pair
    catalog = await store.list_tabular_catalog()
    a = next(sheet for sheet in catalog if sheet["title"] == "A.xlsx")
    b = next(sheet for sheet in catalog if sheet["title"] == "B.xlsx")

    class LiteralAdapter(CatalogSQLAdapter):
        def __init__(self):
            super().__init__()
            self.repair_calls = 0

        def valid_sql(self):
            return (
                f'SELECT * FROM "{a["table_name"]}" '
                f"WHERE '{b['table_name']}' <> '' AND row_index = 2"
            )

        async def complete(self, messages, **kwargs):
            prompt = messages[-1]["content"]
            if "Catalog:\n" in prompt:
                offered = json.loads(prompt.split("Catalog:\n", 1)[1].split("\n\nQuestion:", 1)[0])
                self.sql_catalogs.append(offered)
                if stage == "repair":
                    return f'SELECT missing_column FROM "{a["table_name"]}"'
                return self.valid_sql()
            if "Target Table Schema:\n" in prompt:
                self.repair_calls += 1
                return self.valid_sql()
            return json.dumps(
                {
                    "standalone_query": "Read A while both workbooks are selected",
                    "mode": "tabular",
                    "intent": "compare",
                    "target_files": [sheet["title"] for sheet in catalog],
                    "target_sheets": ["S1", "S2"],
                }
            )

    adapter = LiteralAdapter()
    events = await chat_events(
        store, tstore, adapter, file_ids=[sheet["file_id"] for sheet in catalog]
    )
    assert adapter.sql_catalogs, "The public chat must exercise SQL, not merely abstain"
    assert all(
        {sheet["table_name"] for sheet in offered} == {a["table_name"], b["table_name"]}
        for offered in adapter.sql_catalogs
    ), "Both selected targets must actually reach the SQL adapter"
    assert adapter.repair_calls == (1 if stage == "repair" else 0)
    citations = citations_of(events)
    assert citations, "Valid SQL reading A must produce chat evidence"
    assert {citation["file_id"] for citation in citations} == {a["file_id"]}
    assert all(citation["title"] == "A.xlsx" for citation in citations)
    assert all(citation["row_index"] == 2 for citation in citations)
    assert all("Data" in citation["label"] for citation in citations)
    assert all(
        "11" in citation["content"] and "97" not in citation["content"] for citation in citations
    )
    assert any(event.event == "done" for event in events)
