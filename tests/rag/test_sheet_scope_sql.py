"""Regression tests for SQL's selected-sheet boundary."""

import pytest

from myrag.exceptions import InvalidInputError
from myrag.rag.tabular_query import _validate_target_sql_sync


@pytest.mark.parametrize(
    "sql",
    [
        'SELECT * FROM "chosen"',
        'WITH c AS (SELECT * FROM "chosen") SELECT * FROM c',
        'SELECT * FROM (SELECT * FROM "chosen") AS sub',
    ],
)
def test_selected_table_allowed(sql):
    _validate_target_sql_sync(sql, {"chosen"})


@pytest.mark.parametrize(
    "sql",
    [
        'SELECT * FROM "other"',
        'SELECT * FROM "chosen" JOIN "other" ON true',
        'WITH c AS (SELECT * FROM "other") SELECT * FROM c',
        'SELECT * FROM "chosen" WHERE row_index IN (SELECT row_index FROM "other")',
        "SELECT * FROM read_csv('not-a-file')",
        'SELECT * FROM main."chosen"',
        "SELECT 1",
    ],
)
def test_cross_target_and_external_sources_rejected(sql):
    with pytest.raises(InvalidInputError):
        _validate_target_sql_sync(sql, {"chosen"})
