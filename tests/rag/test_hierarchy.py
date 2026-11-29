"""Tests for M3 Phase A generic hierarchy helper and TabularStore backward-fetch."""

from __future__ import annotations

from pathlib import Path

import pytest

from myrag.db.tabular_store import TabularStore
from myrag.rag.hierarchy import resolve_parent_context


@pytest.mark.asyncio
async def test_resolve_parent_context_three_depths_excludes_note_and_survives_30_siblings(
    tmp_path: Path,
) -> None:
    tstore = TabularStore(tmp_path / "hier.duckdb")
    rows = [
        {
            "row_index": 2,
            "parent_context": "",
            "item": "",
            "desc": "Maintenance note only",
            "val": "",
            "owner": "",
        },
        {
            "row_index": 3,
            "parent_context": "",
            "item": "R",
            "desc": "Warehouse assemblies",
            "val": "0",
            "owner": "Team",
        },
        {
            "row_index": 4,
            "parent_context": "",
            "item": "A",
            "desc": "- Mechanical assemblies",
            "val": "1",
            "owner": "Team",
        },
        {
            "row_index": 5,
            "parent_context": "",
            "item": "B",
            "desc": "- - Gear assemblies",
            "val": "2",
            "owner": "Team",
        },
        *[
            {
                "row_index": 6 + i,
                "parent_context": "",
                "item": f"C{i}",
                "desc": f"- - - Part {i}",
                "val": str(i),
                "owner": "Team",
            }
            for i in range(35)
        ],
    ]
    await tstore.load_sheet_from_rows("tb_inv_data", ["item", "desc", "val", "owner"], rows)

    last_row = rows[-1]
    chain = await resolve_parent_context(
        tabular_store=tstore,
        table_name="tb_inv_data",
        row=last_row,
        scan_cap=10000,
    )
    assert chain == [
        "Warehouse assemblies",
        "Mechanical assemblies",
        "Gear assemblies",
    ]

    # Respect explicit scan_cap when group exceeds cap
    capped = await resolve_parent_context(
        tabular_store=tstore,
        table_name="tb_inv_data",
        row=last_row,
        scan_cap=10,
    )
    assert capped == []


@pytest.mark.asyncio
async def test_resolve_parent_context_orphan_and_negative_number_and_root_return_empty(
    tmp_path: Path,
) -> None:
    tstore = TabularStore(tmp_path / "orphan.duckdb")
    rows = [
        {
            "row_index": 2,
            "parent_context": "",
            "item": "",
            "desc": "Maintenance note only",
            "val": "",
        },
        {
            "row_index": 3,
            "parent_context": "",
            "item": "leaf",
            "desc": "- Orphan component",
            "val": "7",
        },
        {"row_index": 4, "parent_context": "", "item": "adj", "desc": "Adjustment", "val": "-5.5"},
    ]
    await tstore.load_sheet_from_rows("tb_orphan", ["item", "desc", "val"], rows)

    assert (
        await resolve_parent_context(tabular_store=tstore, table_name="tb_orphan", row=rows[1])
        == []
    )
    assert (
        await resolve_parent_context(tabular_store=tstore, table_name="tb_orphan", row=rows[2])
        == []
    )

    preceding = await tstore.fetch_preceding_rows("tb_orphan", before_row_index=4, limit=2)
    assert [r["row_index"] for r in preceding.rows] == [3, 2]


@pytest.mark.asyncio
async def test_resolve_parent_context_missing_root_and_scan_cap_never_guesses_ancestors(
    tmp_path: Path,
) -> None:
    tstore = TabularStore(tmp_path / "missing_root.duckdb")
    rows: list[dict[str, object]] = [
        {
            "row_index": 2,
            "parent_context": "",
            "item": "",
            "desc": "Maintenance note before hierarchy",
            "val": "",
        },
        {
            "row_index": 3,
            "parent_context": "",
            "item": "A",
            "desc": "- Orphan branch without root",
            "val": "1",
        },
        *[
            {
                "row_index": 4 + i,
                "parent_context": "",
                "item": f"S{i}",
                "desc": f"- - Sub {i}",
                "val": str(i),
            }
            for i in range(15)
        ],
    ]
    await tstore.load_sheet_from_rows("tb_no_root", ["item", "desc", "val"], rows)

    # Depth-1 without depth-0 root returns [] (never treats note row as root)
    assert (
        await resolve_parent_context(
            tabular_store=tstore,
            table_name="tb_no_root",
            row=rows[1],
            scan_cap=100,
        )
        == []
    )

    # Depth-2 with depth-1 in range finds ONLY real depth-1 parent, never invents depth-0 root
    last_row = rows[-1]
    assert await resolve_parent_context(
        tabular_store=tstore,
        table_name="tb_no_root",
        row=last_row,
        scan_cap=100,
    ) == ["Orphan branch without root"]

    # When scan_cap stops before depth-1 row, returns [] instead of guessing
    assert (
        await resolve_parent_context(
            tabular_store=tstore,
            table_name="tb_no_root",
            row=last_row,
            scan_cap=5,
        )
        == []
    )
