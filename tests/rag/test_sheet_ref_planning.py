"""Planner resolves short aliases and rejects ambiguous targets."""

import json

import pytest

from myrag.rag.query_planner import QueryPlanner
from myrag.rag.sheet_ref import SheetRef


class PlannerAdapter:
    def __init__(self, data):
        self.data = data

    async def complete(self, messages, **kwargs):
        return json.dumps(self.data)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("targets", "sheets", "expected", "invalid"),
    [
        (["A"], ["S1"], [SheetRef("a", "Data")], False),
        (["A"], ["Data"], [SheetRef("a", "Data")], False),
        ([], ["Data"], [], True),
        (["A"], ["S2"], [], True),
        ([], ["S999"], [], True),
        (["missing"], ["S1"], [SheetRef("a", "Data")], True),
    ],
)
async def test_planner_sheet_targets(targets, sheets, expected, invalid):
    adapter = PlannerAdapter({"mode": "tabular", "target_files": targets, "target_sheets": sheets})
    plan = await QueryPlanner(llm=adapter).plan(
        query="find",
        recent_history=[],
        vault_files=[{"id": "a", "title": "A"}, {"id": "b", "title": "B"}],
        tabular_catalog=[
            {"file_id": "a", "sheet_name": "Data", "title": "A"},
            {"file_id": "b", "sheet_name": "Data", "title": "B"},
        ],
    )
    assert plan.target_sheets == expected
    assert plan.invalid_target is invalid


@pytest.mark.asyncio
async def test_duplicate_identity_rejected():
    catalog = [{"file_id": "a", "sheet_name": "Data"}] * 2
    with pytest.raises(ValueError, match="Duplicate"):
        await QueryPlanner(llm=PlannerAdapter({})).plan(
            query="find", recent_history=[], vault_files=[], tabular_catalog=catalog
        )
