"""Tests for M6 Phase B 2-pass hierarchy ingest, DuckDB persistence, and Phase A/B parity."""

from __future__ import annotations

from pathlib import Path

import pytest

from myrag.db.tabular_store import TabularStore
from myrag.ingest.track_a_tabular import extract_track_a
from myrag.rag.hierarchy import resolve_parent_context


@pytest.mark.asyncio
async def test_ingest_2pass_parent_row_index_persistence_and_collision_safety(
    tmp_path: Path,
) -> None:
    # Include a user column literally named `parent_row_index` to verify zero metadata collision
    csv_raw = (
        b"Item,Description,Value,Owner,parent_row_index\n"
        b",Maintenance note only,,,\n"
        b"R,Warehouse assemblies,0,Team,u-root\n"
        b"A,- Mechanical assemblies,1,Team,u-1\n"
        b"B,- - Gear assemblies,2,Team,u-2\n"
        + b"".join(f"C{i},- - - Part {i},{i},Team,u-{i}\n".encode() for i in range(30))
    )
    res = await extract_track_a(
        rel_path="bom/inventory.csv",
        title="inventory.csv",
        file_ext=".csv",
        raw=csv_raw,
    )
    sheet = res.sheets[0]
    assert "parent_row_index_2" in sheet.sql_columns

    tstore = TabularStore(tmp_path / "phase_b.duckdb")
    loaded = await tstore.load_sheet_from_rows(sheet.table_name, sheet.sql_columns, sheet.rows)
    assert loaded == len(sheet.rows)

    qres = await tstore.query_readonly(f'SELECT * FROM "{sheet.table_name}" ORDER BY row_index')
    # 100% user columns preserved plus metadata columns
    assert "parent_row_index" in qres.columns
    assert "parent_row_index_2" in qres.columns
    assert "parent_context" in qres.columns

    note_row = qres.rows[0]
    root_row = qres.rows[1]
    mech_row = qres.rows[2]
    gear_row = qres.rows[3]
    last_part = qres.rows[-1]

    assert note_row["parent_row_index"] is None
    assert note_row["parent_context"] == ""
    assert root_row["parent_row_index"] is None
    assert root_row["parent_context"] == ""
    assert root_row["parent_row_index_2"] == "u-root"

    assert mech_row["parent_row_index"] == root_row["row_index"]
    assert mech_row["parent_context"] == "Warehouse assemblies"
    assert gear_row["parent_row_index"] == mech_row["row_index"]
    assert gear_row["parent_context"] == "Warehouse assemblies > Mechanical assemblies"
    assert last_part["parent_row_index"] == gear_row["row_index"]
    assert (
        last_part["parent_context"]
        == "Warehouse assemblies > Mechanical assemblies > Gear assemblies"
    )
    assert last_part["parent_row_index_2"] == "u-29"


@pytest.mark.asyncio
async def test_differential_phase_a_and_phase_b_across_all_fixtures(tmp_path: Path) -> None:
    csv_raw = (
        b"Code,Desc,Qty,Team\n"
        b",Opening note only,,\n"
        b"ORP,- Orphan first,1,Ops\n"
        b"R1,Group Alpha,0,Ops\n"
        b",Interleaved note,,\n"
        b"A1,- Sub Alpha,2,Ops\n"
        b"A2,- - Leaf Alpha,3,Ops\n"
        b"ADJ,Adjustment,-10.5,Ops\n"
        b"R2,Group Beta,0,Eng\n"
        b"B1,- Sub Beta,1,Eng\n"
        b"B2,- - Sub Beta 2,2,Eng\n"
        + b"".join(f"S{i},- - - Sibling {i},{i},Eng\n".encode() for i in range(30))
    )
    res = await extract_track_a(
        rel_path="ops/differential.csv",
        title="differential.csv",
        file_ext=".csv",
        raw=csv_raw,
    )
    sheet = res.sheets[0]
    tstore = TabularStore(tmp_path / "diff.duckdb")
    await tstore.load_sheet_from_rows(sheet.table_name, sheet.sql_columns, sheet.rows)

    all_rows = (
        await tstore.query_readonly(
            f'SELECT * FROM "{sheet.table_name}" ORDER BY row_index', max_rows=200
        )
    ).rows

    for row in all_rows:
        phase_a_chain = await resolve_parent_context(
            tabular_store=tstore,
            table_name=sheet.table_name,
            row=row,
            scan_cap=10000,
        )
        assert " > ".join(phase_a_chain) == row["parent_context"], row

    orphan_row = next(r for r in all_rows if r["code"] == "ORP")
    assert orphan_row["parent_row_index"] is None
    assert orphan_row["parent_context"] == ""

    adj_row = next(r for r in all_rows if r["code"] == "ADJ")
    assert adj_row["parent_row_index"] is None
    assert adj_row["parent_context"] == ""

    sub_alpha = next(r for r in all_rows if r["code"] == "A1")
    r1_row = next(r for r in all_rows if r["code"] == "R1")
    assert sub_alpha["parent_row_index"] == r1_row["row_index"]
    assert sub_alpha["parent_context"] == "Group Alpha"
