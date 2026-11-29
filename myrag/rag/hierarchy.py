"""Domain-agnostic tabular row hierarchy resolution (M3 Phase A + M6 Phase B)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from myrag.exceptions import DatabaseOperationError

if TYPE_CHECKING:
    from myrag.db.tabular_store import TabularStore

_METADATA_COLS = frozenset({"row_index", "parent_context", "parent_row_index"})
_NUMERIC_ONLY_RE = re.compile(r"^-?\d+(?:[.,]\d+)?%?$")
_DASH_BULLET_RE = re.compile(r"^((?:-\s*)+)(.+)$")


@dataclass(frozen=True, slots=True)
class RowHierarchyNode:
    """Structural hierarchy classification for a single tabular row."""

    depth: int
    label: str
    is_dash: bool


def _coerce_positive_int(val: Any) -> int | None:
    if val is None or isinstance(val, (bool, float)):
        return None
    if isinstance(val, int):
        return val if val >= 1 else None
    if isinstance(val, str):
        clean = val.strip()
        if clean.isdigit():
            parsed = int(clean)
            return parsed if parsed >= 1 else None
    return None


def parse_dash_depth_and_text(text: str) -> tuple[int, str] | None:
    """Extract leading dash-hierarchy depth (>=1) and clean label, ignoring negative numbers."""
    stripped = text.strip()
    if not stripped.startswith("-"):
        return None
    if _NUMERIC_ONLY_RE.fullmatch(stripped):
        return None
    match = _DASH_BULLET_RE.match(stripped)
    if not match:
        return None
    prefix = match.group(1)
    rest = match.group(2).strip()
    if not rest:
        return None
    # Guard against negative-prefixed alphanumeric tokens like "-5a" when no space follows `-`
    if "-" not in prefix[1:] and not prefix.endswith(" ") and rest[0].isdigit():
        return None
    depth = prefix.count("-")
    return (depth, rest) if depth >= 1 else None


def classify_hierarchy_row(
    row: dict[str, Any],
    *,
    data_col_count: int | None = None,
) -> RowHierarchyNode | None:
    """Classify a tabular row as dash child (depth>=1), structural root (depth=0), or note."""
    data_items = [(k, v) for k, v in row.items() if k not in _METADATA_COLS]
    total_cols = data_col_count if data_col_count is not None else len(data_items)
    non_empty = [str(v).strip() for _, v in data_items if v is not None and str(v).strip() != ""]
    if not non_empty:
        return None

    for cell in non_empty:
        parsed = parse_dash_depth_and_text(cell)
        if parsed is not None:
            depth, clean_label = parsed
            return RowHierarchyNode(depth=depth, label=clean_label[:160], is_dash=True)

    # Multi-column sheets: a single non-empty cell row is a note/banner, not a structural root.
    min_non_empty = 2 if total_cols >= 2 else 1
    if len(non_empty) < min_non_empty:
        return None

    desc_candidates = [s for s in non_empty if not _NUMERIC_ONLY_RE.fullmatch(s)]
    if not desc_candidates:
        return None
    longest_text = max(desc_candidates, key=len)
    if longest_text.startswith("("):
        return None
    return RowHierarchyNode(depth=0, label=longest_text[:160], is_dash=False)


def assign_hierarchy_pass(
    records: list[dict[str, Any]],
    *,
    data_columns: list[str],
) -> list[dict[str, Any]]:
    """Two-pass structural hierarchy assignment setting `parent_row_index` & `parent_context`."""
    data_col_count = len(data_columns)
    classified = [classify_hierarchy_row(rec, data_col_count=data_col_count) for rec in records]

    # Stack items: (depth, row_index, label)
    stack: list[tuple[int, int, str]] = []
    for rec, node in zip(records, classified, strict=True):
        ridx = _coerce_positive_int(rec.get("row_index"))
        if node is None or ridx is None:
            rec["parent_row_index"] = None
            rec["parent_context"] = ""
            continue

        if not node.is_dash:
            rec["parent_row_index"] = None
            rec["parent_context"] = ""
            stack = [(0, ridx, node.label)]
            continue

        while stack and stack[-1][0] >= node.depth:
            stack.pop()

        if stack:
            rec["parent_row_index"] = stack[-1][1]
            rec["parent_context"] = " > ".join(item[2] for item in stack)
        else:
            rec["parent_row_index"] = None
            rec["parent_context"] = ""

        stack.append((node.depth, ridx, node.label))

    return records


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
    row_index = _coerce_positive_int(row.get("row_index"))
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
            key=lambda r: _coerce_positive_int(r.get("row_index")) or 0,
            reverse=True,
        )
        next_cursor = cursor
        for prev_row in ordered_rows:
            prev_idx = _coerce_positive_int(prev_row.get("row_index"))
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
