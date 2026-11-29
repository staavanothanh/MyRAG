"""Domain-agnostic tabular row hierarchy resolution (M3 Phase A + M6 Phase B)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from myrag.exceptions import DatabaseOperationError
from myrag.ingest.track_a_tabular import (
    RowHierarchyNode,
    assign_hierarchy_pass,
    classify_hierarchy_row,
    coerce_positive_int,
    parse_dash_depth_and_text,
)

if TYPE_CHECKING:
    from myrag.db.tabular_store import TabularStore

__all__ = [
    "RowHierarchyNode",
    "assign_hierarchy_pass",
    "classify_hierarchy_row",
    "parse_dash_depth_and_text",
    "resolve_parent_context",
]


async def resolve_parent_context(
    *,
    tabular_store: TabularStore,
    table_name: str,
    row: dict[str, Any],
    scan_cap: int = 10000,
) -> list[str]:
    """Phase A: scan backward from `row` by decreasing dash depth up to `scan_cap` rows.

    Returns the ancestor label chain `[root, ..., direct_parent]` without the current row,
    or `[]` if `row` is not a dash-indented row or has no structural parent.
    """
    if scan_cap <= 0:
        return []
    row_index = coerce_positive_int(row.get("row_index"))
    if row_index is None or row_index <= 1:
        return []

    node = classify_hierarchy_row(row)
    if node is None or not node.is_dash or node.depth <= 0:
        return []

    min_depth = node.depth
    ancestors: list[str] = []
    cursor = row_index
    remaining = scan_cap

    while remaining > 0 and cursor > 1:
        batch_limit = min(250, remaining)
        try:
            batch = await tabular_store.fetch_preceding_rows(
                table_name,
                before_row_index=cursor,
                limit=batch_limit,
            )
        except DatabaseOperationError:
            return []

        if not batch.rows:
            break

        ordered_rows = sorted(
            batch.rows,
            key=lambda r: coerce_positive_int(r.get("row_index")) or 0,
            reverse=True,
        )
        next_cursor = cursor
        for prev_row in ordered_rows:
            prev_idx = coerce_positive_int(prev_row.get("row_index"))
            if prev_idx is None or prev_idx >= cursor:
                continue
            if prev_idx < next_cursor:
                next_cursor = prev_idx
            remaining -= 1
            prev_node = classify_hierarchy_row(prev_row)
            if prev_node is not None and prev_node.depth < min_depth:
                ancestors.append(prev_node.label)
                min_depth = prev_node.depth
                if min_depth == 0:
                    return list(reversed(ancestors))
            if remaining <= 0:
                break

        if next_cursor >= cursor:
            break
        cursor = next_cursor

    return list(reversed(ancestors))
