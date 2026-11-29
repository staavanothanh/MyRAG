"""Track A ingestion: Domain-agnostic Spreadsheet/CSV extraction into DuckDB + SQLite catalog.

Uses fast regex `<mergeCells>` scanning over worksheet XML bytes + `python_calamine`,
offloaded to `ProcessPoolExecutor` for non-trivial files so FastAPI's event loop never blocks.
"""

from __future__ import annotations

import asyncio
import csv
import hashlib
import io
import json
import re
import xml.etree.ElementTree as ET
import zipfile
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from python_calamine import CalamineWorkbook

from myrag.utils.chunking import TextBlock
from myrag.utils.text_utils import norm_unicode_for_fts

TRACK_A_EXTENSIONS = {".xlsx", ".xls", ".csv"}
_MERGE_REF_RE = re.compile(rb'<mergeCell[^>]*\bref="([A-Za-z]+\d+:[A-Za-z]+\d+)"')
_CELL_REF_RE = re.compile(r"^([A-Za-z]+)(\d+)$")
_PROCESS_POOL_THRESHOLD_BYTES = 256 * 1024
_METADATA_COLS = frozenset({"row_index", "parent_context", "parent_row_index"})


@dataclass(frozen=True, slots=True)
class RowHierarchyNode:
    """Structural hierarchy classification for a single tabular row."""

    depth: int
    label: str
    is_dash: bool


def coerce_positive_int(val: Any) -> int | None:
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


def _is_numeric_only_text(text: str) -> bool:
    """Return True if stripped cell text is a standalone integer, decimal, or percent value."""
    clean = text.strip()
    if clean.endswith("%"):
        clean = clean[:-1]
    if clean.startswith("-"):
        clean = clean[1:]
    if not clean:
        return False
    for sep in (".", ","):
        if sep in clean:
            head, tail = clean.split(sep, 1)
            return head.isdigit() and tail.isdigit()
    return clean.isdigit()


def parse_dash_depth_and_text(text: str) -> tuple[int, str] | None:
    """Extract leading dash-hierarchy depth (>=1) and clean label, ignoring negative numbers."""
    stripped = text.strip()
    if not stripped.startswith("-"):
        return None
    if _is_numeric_only_text(stripped):
        return None
    depth = 0
    idx = 0
    length = len(stripped)
    while idx < length:
        ch = stripped[idx]
        if ch == "-":
            depth += 1
            idx += 1
        elif ch.isspace():
            idx += 1
        else:
            break
    rest = stripped[idx:].strip()
    if depth < 1 or not rest:
        return None
    if depth == 1 and idx == 1 and rest[0].isdigit():
        return None
    return (depth, rest)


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

    desc_candidates = [s for s in non_empty if not _is_numeric_only_text(s)]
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

    stack: list[tuple[int, int, str]] = []
    for rec, node in zip(records, classified, strict=True):
        ridx = coerce_positive_int(rec.get("row_index"))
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


@dataclass(slots=True)
class ParsedSheet:
    """Normalized table schema, rows, and metadata for one worksheet/CSV."""

    sheet_name: str
    table_name: str
    row_count: int
    data_start_row: int
    banner: str
    columns: list[dict[str, str]]  # [{"sql_name": ..., "header": ...}]
    sql_columns: list[str]
    rows: list[dict[str, Any]]
    sample_rows: list[dict[str, Any]]


@dataclass(slots=True)
class TabularExtractResult:
    """Output of Track A extraction for one workbook or CSV."""

    sheets: list[ParsedSheet]
    summary_blocks: list[TextBlock]
    status: str  # "indexed" | "skipped_empty"
    message: str = ""


def _slugify_ascii(text: str, fallback: str, max_len: int = 44) -> str:
    clean = norm_unicode_for_fts(text)
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", clean).strip("_").lower()
    if not slug:
        return fallback
    if slug[0].isdigit():
        slug = f"c_{slug}"
    return slug[:max_len]


def _col_letters_to_idx(letters: str) -> int:
    idx = 0
    for ch in letters:
        if ch.isalpha():
            idx = idx * 26 + (ord(ch.upper()) - ord("A") + 1)
    return idx - 1


def _parse_cell_ref(ref: str) -> tuple[int, int]:
    match = _CELL_REF_RE.match(ref)
    if not match:
        return (0, 0)
    return (int(match.group(2)) - 1, _col_letters_to_idx(match.group(1)))


def _extract_xlsx_merges(raw: bytes) -> dict[str, list[tuple[int, int, int, int]]]:
    """Scan `<mergeCell>` refs across every worksheet XML via fast byte regex."""
    merges_by_sheet: dict[str, list[tuple[int, int, int, int]]] = {}
    with zipfile.ZipFile(io.BytesIO(raw), "r") as zf:
        names = set(zf.namelist())
        if "xl/workbook.xml" not in names or "xl/_rels/workbook.xml.rels" not in names:
            return merges_by_sheet
        wb_xml = ET.fromstring(zf.read("xl/workbook.xml"))
        rels_xml = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
        ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
        rel_map = {el.attrib["Id"]: el.attrib["Target"] for el in rels_xml if "Id" in el.attrib}
        rid_attr = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
        for sh in wb_xml.findall(".//m:sheet", ns):
            sname = sh.attrib.get("name", "")
            rid = sh.attrib.get(rid_attr, "")
            target = rel_map.get(rid, "").lstrip("/")
            if target and not target.startswith("xl/"):
                target = "xl/" + target
            if not sname or target not in names:
                continue
            xml_bytes = zf.read(target)
            sheet_merges: list[tuple[int, int, int, int]] = []
            for m in _MERGE_REF_RE.finditer(xml_bytes):
                ref = m.group(1).decode("ascii", errors="ignore")
                if ":" in ref:
                    a, b = ref.split(":", 1)
                    r1, c1 = _parse_cell_ref(a)
                    r2, c2 = _parse_cell_ref(b)
                    sheet_merges.append((r1, c1, r2, c2))
            merges_by_sheet[sname] = sheet_merges
    return merges_by_sheet


def _make_table_name(rel_path: str, sheet_name: str) -> str:
    digest = hashlib.sha1(rel_path.encode("utf-8")).hexdigest()[:8]
    slug = _slugify_ascii(sheet_name, "sheet", max_len=28)
    return f"tb_{digest}_{slug}"


def _infer_sheet_records(
    rows: list[list[Any]],
    merges: list[tuple[int, int, int, int]],
    hint: dict[str, Any] | None = None,
) -> tuple[list[str], list[str], str, int, list[dict[str, Any]]]:
    """Domain-agnostic header flattening & dash-indent `parent_context` extraction."""
    if not rows:
        return [], [], "", 0, []

    max_cols = max((len(r) for r in rows[:40]), default=0)
    if max_cols == 0:
        return [], [], "", 0, []

    top_n = min(25, len(rows))
    grid = [[""] * max_cols for _ in range(top_n)]
    for r in range(top_n):
        for c, val in enumerate(rows[r][:max_cols]):
            if val is not None and str(val).strip():
                grid[r][c] = str(val).replace("\n", " ").strip()

    for r1, c1, r2, c2 in merges:
        if r1 < top_n and c1 < max_cols and (c2 - c1 >= 1 or r2 - r1 >= 1):
            val = grid[r1][c1]
            if val:
                for rr in range(r1, min(r2 + 1, top_n)):
                    for cc in range(c1, min(c2 + 1, max_cols)):
                        if not grid[rr][cc]:
                            grid[rr][cc] = val

    banner_rows = {m[0] for m in merges if m[0] < top_n and (m[3] - m[1] >= max(3, max_cols // 2))}

    if hint and "header_start" in hint and "header_end" in hint:
        header_start = max(0, int(hint["header_start"]) - 1)
        header_end = min(top_n - 1, int(hint["header_end"]) - 1)
    else:
        header_start = 0
        for r in range(top_n):
            if r in banner_rows:
                continue
            if sum(1 for v in grid[r] if v) >= min(3, max_cols):
                header_start = r
                break
        has_two_row_header = any(
            m[0] == header_start and (m[2] > header_start or m[3] > m[1]) for m in merges
        )
        header_end = min(header_start + (1 if has_two_row_header else 0), top_n - 1)

    banner_lines: list[str] = []
    for r in range(header_start):
        vals = list(dict.fromkeys(v for v in grid[r] if v))
        if vals:
            banner_lines.append(" | ".join(vals))
    banner_text = " ; ".join(banner_lines)[:600]

    display_headers: list[str] = []
    for c in range(max_cols):
        parts: list[str] = []
        for r in range(header_start, header_end + 1):
            v = grid[r][c]
            if v and (not parts or parts[-1] != v):
                parts.append(v)
        display_headers.append(" > ".join(parts) if parts else f"col_{c + 1}")

    if hint and "data_start" in hint:
        data_start = max(header_end + 1, int(hint["data_start"]) - 1)
    else:
        data_start = header_end + 1
        if data_start < len(rows):
            helper_vals = [
                str(v).strip()
                for v in rows[data_start][:max_cols]
                if v is not None and str(v).strip()
            ]
            if helper_vals and all(len(v) <= 3 for v in helper_vals) and len(helper_vals) >= 3:
                data_start += 1

    sql_cols: list[str] = []
    used: set[str] = {"row_index", "parent_context", "parent_row_index"}
    for i, dh in enumerate(display_headers):
        base = _slugify_ascii(dh, f"col_{i + 1}")
        name = base
        suffix = 2
        while name in used:
            name = f"{base}_{suffix}"
            suffix += 1
        used.add(name)
        sql_cols.append(name)

    records: list[dict[str, Any]] = []
    for r_idx in range(data_start, len(rows)):
        raw_row = rows[r_idx]
        if not any(v is not None and str(v).strip() != "" for v in raw_row):
            continue
        rec: dict[str, Any] = {"row_index": r_idx + 1}
        for c in range(max_cols):
            val = raw_row[c] if c < len(raw_row) else None
            rec[sql_cols[c]] = str(val).strip() if val is not None else ""
        records.append(rec)

    assign_hierarchy_pass(records, data_columns=sql_cols)
    return sql_cols, display_headers, banner_text, data_start + 1, records


def _infer_column_type(records: list[dict[str, Any]], col: str) -> str:
    vals = [str(r.get(col, "")).strip() for r in records[:100] if str(r.get(col, "")).strip()]
    if not vals:
        return "text"
    if all(re.fullmatch(r"-?\d+", v) for v in vals):
        return "integer"
    if all(re.fullmatch(r"-?\d+(?:[.,]\d+)?%?", v) for v in vals):
        return "number"
    return "text"


def _parse_tabular_worker(
    rel_path: str,
    file_ext: str,
    raw: bytes,
    schema_hints: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    """Top-level picklable worker safe for Windows `ProcessPoolExecutor` spawn mode."""
    ext = file_ext.lower()
    raw_sheets: list[tuple[str, list[list[Any]]]] = []
    merges_map: dict[str, list[tuple[int, int, int, int]]] = {}

    if ext == ".csv":
        decoded = None
        for enc in ("utf-8-sig", "utf-8", "cp1252"):
            try:
                decoded = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        if decoded is None:
            decoded = raw.decode("utf-8", errors="replace")
        rows = [row for row in csv.reader(io.StringIO(decoded))]
        raw_sheets.append(("CSV", rows))
    else:
        if ext == ".xlsx":
            merges_map = _extract_xlsx_merges(raw)
        wb = CalamineWorkbook.from_filelike(io.BytesIO(raw))
        for sname in wb.sheet_names:
            sheet_rows: list[list[Any]] = list(
                wb.get_sheet_by_name(sname).to_python(skip_empty_area=False)
            )
            raw_sheets.append((sname, sheet_rows))

    parsed_dicts: list[dict[str, Any]] = []
    used_table_names: set[str] = set()
    for sname, rows in raw_sheets:
        hint = (schema_hints or {}).get(sname)
        sql_cols, disp_headers, banner, data_start_row, records = _infer_sheet_records(
            rows, merges_map.get(sname, []), hint=hint
        )
        if not sql_cols or not records:
            continue

        active_indices = [
            i
            for i, col in enumerate(sql_cols)
            if any(rec.get(col, "") != "" for rec in records) or i < 15
        ]
        if not active_indices:
            continue

        active_sql = [sql_cols[i] for i in active_indices]
        active_disp = [disp_headers[i] for i in active_indices]
        active_types = [_infer_column_type(records, col) for col in active_sql]
        base_tname = _make_table_name(rel_path, sname)
        tname = base_tname
        idx = 2
        while tname in used_table_names:
            tname = f"{base_tname}_{idx}"
            idx += 1
        used_table_names.add(tname)

        trimmed_rows = [
            {
                "row_index": rec["row_index"],
                "parent_row_index": rec.get("parent_row_index"),
                "parent_context": rec["parent_context"],
                **{col: rec[col] for col in active_sql},
            }
            for rec in records
        ]
        sample_rows = [
            {
                k: rec[k]
                for k in ["row_index", "parent_row_index", "parent_context", *active_sql[:12]]
                if rec.get(k) not in ("", None)
            }
            for rec in trimmed_rows[:5]
        ]
        parsed_dicts.append(
            {
                "sheet_name": sname,
                "table_name": tname,
                "row_count": len(trimmed_rows),
                "data_start_row": data_start_row,
                "banner": banner,
                "columns": [
                    {"sql_name": s, "header": d, "data_type": t}
                    for s, d, t in zip(active_sql, active_disp, active_types, strict=True)
                ],
                "sql_columns": active_sql,
                "rows": trimmed_rows,
                "sample_rows": sample_rows,
            }
        )
    return parsed_dicts


def _load_schema_hints(index_dir: Path | None, rel_path: str) -> dict[str, Any] | None:
    if index_dir is None:
        return None
    hints_dir = index_dir / "schema_hints"
    if not hints_dir.exists():
        return None
    slug = _slugify_ascii(rel_path, "hint", max_len=64)
    hint_path = hints_dir / f"{slug}.json"
    if not hint_path.exists():
        return None
    try:
        loaded = json.loads(hint_path.read_text(encoding="utf-8"))
        return loaded if isinstance(loaded, dict) else None
    except Exception:
        return None


async def extract_track_a(
    *,
    rel_path: str,
    title: str,
    file_ext: str,
    raw: bytes,
    index_dir: Path | None = None,
) -> TabularExtractResult:
    """Parse spreadsheets/CSV into DuckDB-ready sheets + summary `TextBlock`s for hybrid recall."""
    hints = await asyncio.to_thread(_load_schema_hints, index_dir, rel_path)
    if len(raw) >= _PROCESS_POOL_THRESHOLD_BYTES:
        loop = asyncio.get_running_loop()
        with ProcessPoolExecutor(max_workers=2) as pool:
            parsed_dicts = await loop.run_in_executor(
                pool, _parse_tabular_worker, rel_path, file_ext, raw, hints
            )
    else:
        parsed_dicts = await asyncio.to_thread(
            _parse_tabular_worker, rel_path, file_ext, raw, hints
        )

    if not parsed_dicts:
        return TabularExtractResult(
            sheets=[],
            summary_blocks=[],
            status="skipped_empty",
            message="No non-empty tabular sheets found",
        )

    sheets: list[ParsedSheet] = []
    summary_blocks: list[TextBlock] = []
    for item in parsed_dicts:
        ps = ParsedSheet(**item)
        sheets.append(ps)
        col_list = ", ".join(c["header"] for c in ps.columns[:30])
        sample_lines = [
            " | ".join(f"{k}={v}" for k, v in row.items()) for row in ps.sample_rows[:3]
        ]
        summary_text = (
            f"Bảng dữ liệu `{title}` — Sheet `{ps.sheet_name}` "
            f"({ps.row_count} dòng, bảng DuckDB `{ps.table_name}`).\n"
            f"Tiêu đề đầu sheet: {ps.banner or 'Không có'}\n"
            f"Các cột: {col_list}\n"
            f"Mẫu dữ liệu:\n" + "\n".join(sample_lines)
        )
        summary_blocks.append(TextBlock(text=summary_text, section_path=f"Sheet {ps.sheet_name}"))

    return TabularExtractResult(sheets=sheets, summary_blocks=summary_blocks, status="indexed")
