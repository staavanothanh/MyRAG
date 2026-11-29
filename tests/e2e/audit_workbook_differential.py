"""Manual read-only sample audit. Emits aggregate counts only, never workbook contents.

Usage: python tests/e2e/audit_workbook_differential.py --workbook PATH --output JSON
Not collected by pytest; source file must be supplied explicitly. All DuckDB writes are temporary.
"""

import argparse
import asyncio
import hashlib
import json
import shutil
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

from myrag.db.tabular_store import TabularStore
from myrag.ingest.track_a_tabular import classify_hierarchy_row, extract_track_a
from myrag.rag.hierarchy import resolve_parent_context


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


async def audit(source):
    before = sha256(source)
    counts = Counter()
    depths = Counter()
    sampled_categories = Counter()
    with tempfile.TemporaryDirectory(prefix="myrag-qa-differential-") as folder:
        root = Path(folder)
        copy = root / "sample.xlsx"
        shutil.copyfile(source, copy)
        assert sha256(copy) == before, "temporary copy hash mismatch"
        result = await extract_track_a(
            rel_path="sample.xlsx", title="sample.xlsx", file_ext=".xlsx", raw=copy.read_bytes()
        )
        counts["sheets"] = len(result.sheets)
        store = TabularStore(root / "audit.duckdb")
        max_root_distance = 0
        for sheet in result.sheets:
            counts["rows"] += len(sheet.rows)
            await store.load_sheet_from_rows(sheet.table_name, sheet.sql_columns, sheet.rows)
            buckets = defaultdict(list)
            by_index = {row["row_index"]: row for row in sheet.rows}
            nodes = {
                row["row_index"]: classify_hierarchy_row(row, data_col_count=len(sheet.sql_columns))
                for row in sheet.rows
            }
            extra = set()
            farthest = (0, None)
            for row in sheet.rows:
                index = row["row_index"]
                node = nodes[index]
                category = "note" if node is None else f"depth_{node.depth}"
                counts["note" if node is None else "dash" if node.is_dash else "root"] += 1
                if node is not None and node.is_dash:
                    depths[str(node.depth)] += 1
                buckets[category].append(index)
                parent = row.get("parent_row_index")
                if parent is not None:
                    valid = parent in by_index and parent < index and nodes[parent] is not None
                    counts["pointer_errors"] += int(not valid)
                    if valid:
                        counts["non_decreasing_depth"] += int(nodes[parent].depth >= node.depth)
                        cursor = parent
                        while by_index[cursor].get("parent_row_index") is not None:
                            nxt = by_index[cursor]["parent_row_index"]
                            if nxt not in by_index or nxt >= cursor:
                                break
                            cursor = nxt
                        distance = index - cursor
                        if distance > farthest[0]:
                            farthest = (distance, index)
                elif node is not None and node.is_dash:
                    counts["orphans"] += 1
                    extra.add(index)
            for category, indices in buckets.items():
                for index in {indices[0], indices[len(indices) // 2], indices[-1]}:
                    extra.add(index)
                    sampled_categories[category] += 1
            if farthest[1] is not None:
                extra.add(farthest[1])
            max_root_distance = max(max_root_distance, farthest[0])
            for index in sorted(extra):
                row = by_index[index]
                chain = await resolve_parent_context(
                    tabular_store=store, table_name=sheet.table_name, row=row, scan_cap=10000
                )
                counts["real_duckdb_sample_checked"] += 1
                counts["sample_mismatches"] += int(" > ".join(chain) != row["parent_context"])
            counts["sampled_sheets"] += 1
        copy_unchanged = sha256(copy) == before
    return {
        "source_sha256": before,
        "source_bytes": source.stat().st_size,
        "source_unchanged": sha256(source) == before,
        "temporary_copy_unchanged": copy_unchanged,
        "counts": dict(counts),
        "dash_depth_counts": dict(depths),
        "sample_categories": dict(sampled_categories),
        "max_root_distance": max_root_distance,
        "phase_a_scope": "stratified sample via real DuckDB; NOT exhaustive Phase A parity",
        "phase_b_scope": "all extracted rows: classification and parent pointer validation",
        "sample_policy": (
            "per-sheet first/middle/last of every class/depth, farthest-root row, all orphans"
        ),
        "temporary_storage_removed": not root.exists(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workbook", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    result = asyncio.run(audit(args.workbook))
    args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result))
    counts = result["counts"]
    return int(
        not result["source_unchanged"]
        or not result["temporary_copy_unchanged"]
        or not result["temporary_storage_removed"]
        or any(
            counts.get(key, 0)
            for key in ("pointer_errors", "non_decreasing_depth", "sample_mismatches")
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
