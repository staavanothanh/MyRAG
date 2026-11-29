"""Tests for M6 Phase B 2-pass hierarchy ingest, DuckDB persistence, and Phase A/B parity."""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

import duckdb
import pytest

from myrag.db.store import LocalStore
from myrag.db.tabular_store import TabularStore
from myrag.ingest.track_a_tabular import extract_track_a
from myrag.ingest.vault_sync import LocalFolderConnector, VaultSync
from myrag.rag.hierarchy import resolve_parent_context
from myrag.utils.chunking import ChunkSpec
from tests.fakes import FakeEmbeddingAdapter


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


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _seed_legacy_duckdb_table(db_path: Path, table_name: str) -> None:
    """Create a pre-M6 DuckDB table without `parent_row_index` and with legacy note leakage."""
    con = duckdb.connect(str(db_path))
    try:
        con.execute(
            f'CREATE TABLE "{table_name}" ('
            '"row_index" INTEGER, "parent_context" VARCHAR, '
            '"code" VARCHAR, "desc" VARCHAR, "qty" VARCHAR, "team" VARCHAR)'
        )
        con.execute(
            f'INSERT INTO "{table_name}" VALUES '
            "(2, '', '', 'Opening note only', '', ''),"
            "(3, 'Opening note only', 'R1', 'Group Alpha', '0', 'Ops'),"
            "(4, 'Opening note only', 'A1', '- Sub Alpha', '2', 'Ops')"
        )
    finally:
        con.close()


@pytest.mark.asyncio
async def test_old_to_new_index_upgrade_reindex_and_rollback_rehearsal(tmp_path: Path) -> None:
    vault_dir = tmp_path / "vault"
    index_dir = tmp_path / "index"
    backup_dir = tmp_path / "backup"
    (vault_dir / "ops").mkdir(parents=True)
    index_dir.mkdir(parents=True)
    backup_dir.mkdir(parents=True)

    # Read-only vault fixture with all 3 reserved column names colliding in user headers
    csv_path = vault_dir / "ops" / "workbook.csv"
    csv_bytes = (
        b"Code,Desc,Qty,row_index,parent_context,parent_row_index\n"
        b",Opening note only,,,,\n"
        b"R1,Group Alpha,0,u-r0,u-pc0,u-pr0\n"
        b",Interleaved note,,,,\n"
        b"A1,- Sub Alpha,2,u-r1,u-pc1,u-pr1\n"
        b"A2,- - Leaf Alpha,3,u-r2,u-pc2,u-pr2\n"
        + b"".join(f"S{i},- - - Sib {i},{i},u-s{i},u-pcs{i},u-prs{i}\n".encode() for i in range(32))
        + b"ADJ,Adjustment,-10.5,u-adj,u-pc-adj,u-pr-adj\n"
    )
    csv_path.write_bytes(csv_bytes)
    note_path = vault_dir / "ops" / "readme.md"
    note_path.write_text("# Operations\nCheck workbook rows.\n", encoding="utf-8")

    vault_hashes_before = {
        "ops/workbook.csv": _sha256(csv_path),
        "ops/readme.md": _sha256(note_path),
    }

    # Pre-compute expected canonical table name via extract_track_a (without mutating Vault)
    preview = await extract_track_a(
        rel_path="ops/workbook.csv",
        title="workbook.csv",
        file_ext=".csv",
        raw=csv_bytes,
    )
    table_name = preview.sheets[0].table_name

    # Step 1: Seed old-schema SQLite + DuckDB index pair
    sqlite_path = index_dir / "myrag.sqlite"
    duckdb_path = index_dir / "myrag.duckdb"
    embedder = FakeEmbeddingAdapter()
    old_store = LocalStore(sqlite_path, embedding_dim=1024)
    await old_store.initialize()
    legacy_vec = (await embedder.embed(["legacy workbook chunk"]))[0]
    old_file_id = await old_store.upsert_vault_file_with_chunks(
        rel_path="ops/workbook.csv",
        collection="ops",
        title="workbook.csv",
        file_ext=".csv",
        sha256="legacy-pre-upgrade-hash",
        size_bytes=len(csv_bytes),
        mtime_ns=csv_path.stat().st_mtime_ns,
        track="track_a",
        status="indexed",
        status_message="Legacy pre-M6 sheet",
        chunks=[
            ChunkSpec(
                chunk_index=0,
                content="Legacy sheet summary",
                token_count=3,
                page_start=None,
                page_end=None,
                section_path="",
                line_start=None,
                line_end=None,
            )
        ],
        embeddings=[legacy_vec],
    )
    await old_store.replace_tabular_catalog_for_file(
        file_id=old_file_id,
        rel_path="ops/workbook.csv",
        collection="ops",
        title="workbook.csv",
        sheets=[
            {
                "sheet_name": "Sheet1",
                "table_name": table_name,
                "row_count": 3,
                "data_start_row": 2,
                "banner": "",
                "columns": ["code", "desc", "qty", "team"],
                "sample_rows": [
                    {"row_index": 4, "code": "A1", "parent_context": "Opening note only"}
                ],
            }
        ],
    )
    _seed_legacy_duckdb_table(duckdb_path, table_name)

    old_tstore = TabularStore(duckdb_path)
    pre_upgrade = await old_tstore.query_readonly(
        f'SELECT * FROM "{table_name}" ORDER BY row_index'
    )
    assert "parent_row_index" not in pre_upgrade.columns
    assert pre_upgrade.rows[2]["parent_context"] == "Opening note only"

    # Step 2: Back up old (myrag.sqlite, myrag.duckdb) pair byte-for-byte
    shutil.copy2(sqlite_path, backup_dir / "myrag.sqlite")
    shutil.copy2(duckdb_path, backup_dir / "myrag.duckdb")
    backup_hashes = {
        "sqlite": _sha256(backup_dir / "myrag.sqlite"),
        "duckdb": _sha256(backup_dir / "myrag.duckdb"),
    }

    # Step 3: Controlled upgrade/re-index into fresh clean DB pair in index_dir
    sqlite_path.unlink()
    duckdb_path.unlink()
    new_store = LocalStore(sqlite_path, embedding_dim=1024)
    await new_store.initialize()
    new_tstore = TabularStore(duckdb_path)
    syncer = VaultSync(
        connector=LocalFolderConnector(vault_dir),
        store=new_store,
        embedder=embedder,
        tabular_store=new_tstore,
        index_dir=index_dir,
    )
    report = await syncer.sync()
    assert report.errors == []
    assert report.added == 2

    upgraded = await new_tstore.query_readonly(
        f'SELECT * FROM "{table_name}" ORDER BY row_index',
        max_rows=200,
    )
    assert {"row_index", "parent_context", "parent_row_index"} <= set(upgraded.columns)
    assert {"row_index_2", "parent_context_2", "parent_row_index_2"} <= set(upgraded.columns)

    for row in upgraded.rows:
        phase_a = await resolve_parent_context(
            tabular_store=new_tstore,
            table_name=table_name,
            row=row,
            scan_cap=10000,
        )
        assert " > ".join(phase_a) == row["parent_context"]

    last_sib = next(r for r in upgraded.rows if r["code"] == "S31")
    assert last_sib["parent_context"] == "Group Alpha > Sub Alpha > Leaf Alpha"
    assert last_sib["parent_context_2"] == "u-pcs31"
    assert last_sib["row_index_2"] == "u-s31"
    assert last_sib["parent_row_index_2"] == "u-prs31"

    adj = next(r for r in upgraded.rows if r["code"] == "ADJ")
    assert adj["parent_row_index"] is None
    assert adj["parent_context"] == ""

    catalog_sheets = await new_store.list_tabular_catalog(collections=["ops"])
    assert len(catalog_sheets) == 1
    catalog_sql_cols = {col["sql_name"] for col in catalog_sheets[0]["columns"]}
    assert {"row_index_2", "parent_context_2", "parent_row_index_2"} <= catalog_sql_cols

    # Step 4: Rollback rehearsal restores exact old byte-for-byte DB pair & schema
    shutil.copy2(backup_dir / "myrag.sqlite", sqlite_path)
    shutil.copy2(backup_dir / "myrag.duckdb", duckdb_path)
    assert _sha256(sqlite_path) == backup_hashes["sqlite"]
    assert _sha256(duckdb_path) == backup_hashes["duckdb"]

    rolled_back = await TabularStore(duckdb_path).query_readonly(
        f'SELECT * FROM "{table_name}" ORDER BY row_index'
    )
    assert "parent_row_index" not in rolled_back.columns
    assert rolled_back.rows[2]["parent_context"] == "Opening note only"

    # Vault remains strictly read-only throughout upgrade + rollback
    assert _sha256(csv_path) == vault_hashes_before["ops/workbook.csv"]
    assert _sha256(note_path) == vault_hashes_before["ops/readme.md"]


def test_adr05_hierarchy_helpers_avoid_custom_regex_and_handle_edge_numbers() -> None:
    import re as re_mod

    import myrag.ingest.track_a_tabular as track_a

    assert not hasattr(track_a, "_NUMERIC_ONLY_RE")
    assert not hasattr(track_a, "_DASH_BULLET_RE")
    for obj in vars(track_a).values():
        if isinstance(obj, re_mod.Pattern):
            # Only baseline XML merge, cell ref, and byte/slug patterns may exist
            assert obj in {track_a._MERGE_REF_RE, track_a._CELL_REF_RE}

    assert track_a.parse_dash_depth_and_text("-10.5%") is None
    assert track_a.parse_dash_depth_and_text("-12A") is None
    assert track_a.parse_dash_depth_and_text("- -  50 items") == (2, "50 items")
    assert track_a.parse_dash_depth_and_text("- Sub") == (1, "Sub")
    assert track_a.classify_hierarchy_row({"item": "100", "val": "12345.67%"}) is None
    assert track_a.classify_hierarchy_row({"item": "100", "val": "-10,5"}) is None
    assert (
        track_a.classify_hierarchy_row({"item": "R1", "desc": "Group Root", "val": "12.50"})
        is not None
    )


@pytest.mark.asyncio
async def test_differential_six_levels_large_group_paren_note_and_rootless_subtree(
    tmp_path: Path,
) -> None:
    """Verify Phase A/B parity on 6-level depth, >600-row groups, paren notes, and rootless rows."""
    lines: list[bytes] = [
        b"Code,Desc,Rate,Note\n",
        b",Opening single-cell note,,\n",
        # Rootless depth-3 subheader with depth-4 children before first depth-0 root
        b"O3,- - - Rootless Level3,,\n",
        b"O4A,- - - - Rootless Child A,5%,ok\n",
        b"O4B,- - - - Rootless Child B,5%,ok\n",
        # Depth-0 root followed by multi-cell parenthesized note and 6 levels + >600 rows
        b"R0,Chapter Root Description,0%,hdr\n",
        b"N1,(Parenthesized multi-cell footnote),0%,Applies to chapter\n",
        b"L1,- Level 1,,\n",
        b"L2,- - Level 2,,\n",
        b"L3,- - - Level 3,,\n",
        b"L4,- - - - Level 4,,\n",
        b"L5,- - - - - Level 5,,\n",
        *[f"L6_{i},- - - - - - Leaf {i},{i % 15}%,\n".encode() for i in range(620)],
    ]
    res = await extract_track_a(
        rel_path="tariff/deep_sample.csv",
        title="deep_sample.csv",
        file_ext=".csv",
        raw=b"".join(lines),
    )
    sheet = res.sheets[0]
    tstore = TabularStore(tmp_path / "deep_diff.duckdb")
    loaded = await tstore.load_sheet_from_rows(sheet.table_name, sheet.sql_columns, sheet.rows)
    assert loaded == len(sheet.rows)

    all_rows = (
        await tstore.query_readonly(
            f'SELECT * FROM "{sheet.table_name}" ORDER BY row_index', max_rows=1000
        )
    ).rows

    # Verify Phase A == Phase B on edge rows and deepest leaf (>600 rows from root)
    probe_rows = [
        *all_rows[:12],
        all_rows[len(all_rows) // 2],
        all_rows[-1],
    ]
    for row in probe_rows:
        phase_a = await resolve_parent_context(
            tabular_store=tstore,
            table_name=sheet.table_name,
            row=row,
            scan_cap=10000,
        )
        assert " > ".join(phase_a) == row["parent_context"], row

    rootless_l3 = next(r for r in all_rows if r["code"] == "O3")
    assert rootless_l3["parent_row_index"] is None
    assert rootless_l3["parent_context"] == ""

    rootless_l4 = next(r for r in all_rows if r["code"] == "O4B")
    assert rootless_l4["parent_row_index"] == rootless_l3["row_index"]
    assert rootless_l4["parent_context"] == "Rootless Level3"

    paren_note = next(r for r in all_rows if r["code"] == "N1")
    assert paren_note["parent_row_index"] is None
    assert paren_note["parent_context"] == ""

    deepest = all_rows[-1]
    assert (
        deepest["parent_context"]
        == "Chapter Root Description > Level 1 > Level 2 > Level 3 > Level 4 > Level 5"
    )
