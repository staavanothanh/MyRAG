"""Regression tests for explicit scope and complete selected sheet inventory."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from myrag.rag.chat_engine import UnifiedChatRAG
from myrag.rag.sheet_ref import SheetRef
from myrag.rag.tabular_query import TabularQueryEngine


@pytest.mark.asyncio
async def test_explicit_empty_scope_never_queries_catalog_or_model():
    rag = object.__new__(UnifiedChatRAG)
    rag.store = SimpleNamespace(log_route_telemetry=AsyncMock())
    events = [e async for e in rag.stream_answer(session_id="s", user_query="find", file_ids=[])]
    assert [event.event for event in events] == ["error", "done"]
    assert events[0].data["error_code"] == "invalid_input"
    assert events[-1].data["abstained"] is True
    rag.store.log_route_telemetry.assert_awaited_once()


def test_all_selected_sheets_and_columns_are_presented():
    catalog = [
        {
            "file_id": "f",
            "sheet_name": f"Sheet{i}",
            "title": "book",
            "table_name": f"table_{i}",
            "row_count": 1,
            "banner": "",
            "columns": [{"sql_name": f"col_{n}"} for n in range(40)],
            "sample_rows": [],
        }
        for i in range(5)
    ]
    targets = [SheetRef("f", f"Sheet{i}") for i in range(5)]
    result = TabularQueryEngine._select_candidate_catalog(catalog, "query", targets)
    assert [s["sheet_name"] for s in result] == [t.sheet_name for t in targets]
    assert all(len(s["columns"]) == 40 for s in result)
