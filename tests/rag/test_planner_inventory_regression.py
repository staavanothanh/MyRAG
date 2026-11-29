"""Planner inventory must not silently hide sheets after the 60th."""

import json
from typing import Any

import pytest

from myrag.rag.query_planner import QueryPlanner
from myrag.rag.retrieval_budget import RetrievalBudget
from myrag.rag.sheet_ref import SheetRef


class PlannerLLM:
    def __init__(self) -> None:
        self.prompt = ""

    async def complete(self, messages: list[dict[str, str]], **kwargs: Any) -> str:
        self.prompt = messages[-1]["content"]
        return json.dumps({"mode": "tabular", "target_sheets": ["Sheet61"]})


@pytest.mark.asyncio
async def test_planner_sees_sheet_61() -> None:
    llm = PlannerLLM()
    catalog = [
        {
            "file_id": "f1",
            "sheet_name": f"Sheet{i}",
            "title": "book.xlsx",
            "columns": [],
            "banner": "",
        }
        for i in range(1, 62)
    ]
    plan = await QueryPlanner(llm=llm).plan(  # type: ignore[arg-type]
        query="Find Sheet61", recent_history=[], vault_files=[], tabular_catalog=catalog
    )
    assert "- Sheet61 (file=book.xlsx" in llm.prompt
    assert plan.target_sheets == [SheetRef(file_id="f1", sheet_name="Sheet61")]


@pytest.mark.asyncio
async def test_inventory_over_budget_is_explicit_and_model_not_called() -> None:
    llm = PlannerLLM()
    catalog = [
        {"sheet_name": f"Sheet{i}", "title": "book.xlsx", "columns": [], "banner": ""}
        for i in range(1, 4)
    ]
    plan = await QueryPlanner(  # type: ignore[arg-type]
        llm=llm, budget=RetrievalBudget(max_planner_sheets=2)
    ).plan(query="find", recent_history=[], vault_files=[], tabular_catalog=catalog)
    assert plan.catalog_truncated is True
    assert not plan.target_sheets
    assert llm.prompt == ""
