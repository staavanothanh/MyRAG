"""Deep module translating natural-language queries into safe read-only DuckDB lookups."""

from __future__ import annotations

import asyncio
import json
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

import duckdb
from loguru import logger

from myrag.ai.llm import LLMAdapter
from myrag.db.store import LocalStore
from myrag.db.tabular_store import TabularQueryResult, TabularStore
from myrag.exceptions import DatabaseOperationError, InvalidInputError
from myrag.rag.sheet_ref import SheetRef
from myrag.utils.text_utils import clean_thinking_content

_SQL_FENCE_RE = re.compile(r"^```(?:sql)?\s*|```$", re.IGNORECASE | re.MULTILINE)
_CODE_TOKEN_RE = re.compile(r"\b[A-Za-z0-9]*(?:\d[.\-]?){4,}[A-Za-z0-9]*\b")


@dataclass(slots=True)
class TabularEvidence:
    """One verified spreadsheet/CSV query result row formatted for RAG + citations."""

    file_id: str
    rel_path: str
    title: str
    collection: str
    sheet_name: str
    table_name: str
    row_index: int | None
    label: str
    summary_line: str
    columns: list[str]
    rows: list[dict[str, Any]]


@dataclass(slots=True)
class TabularLookupBundle:
    """Output of `TabularQueryEngine.query`."""

    evidences: list[TabularEvidence] = field(default_factory=list)
    sql: str = ""
    columns: list[str] = field(default_factory=list)
    rows: list[dict[str, Any]] = field(default_factory=list)
    error: str = ""


def _strip_sql_fences(raw_sql: str) -> str:
    cleaned = clean_thinking_content(raw_sql).strip()
    cleaned = _SQL_FENCE_RE.sub("", cleaned).strip()
    return cleaned.rstrip(";").strip()


def _validate_target_sql_sync(sql: str, allowed: set[str]) -> None:
    """Parse SQL before execution; never bind external table functions or other tables."""
    try:
        with duckdb.connect(config={"enable_external_access": "false"}) as con:
            result = con.execute("SELECT json_serialize_sql(?)", [sql]).fetchone()
            if result is None:
                raise InvalidInputError("Invalid SQL")
            tree = json.loads(result[0])
            if tree.get("error") or len(tree.get("statements", [])) != 1:
                raise InvalidInputError("Invalid SQL")

            def inspect(node: Any) -> None:
                if isinstance(node, dict):
                    if node.get("type") == "TABLE_FUNCTION":
                        raise InvalidInputError("Table functions are not allowed")
                    if node.get("type") == "BASE_TABLE" and (
                        node.get("schema_name") or node.get("catalog_name")
                    ):
                        raise InvalidInputError("Qualified tables are not allowed")
                    for value in node.values():
                        inspect(value)
                elif isinstance(node, list):
                    for value in node:
                        inspect(value)

            inspect(tree)
            names = {name.casefold() for name in con.get_table_names(sql)}
            if len(names) != 1 or not names.issubset({name.casefold() for name in allowed}):
                raise InvalidInputError("SQL must use exactly one selected sheet")
    except duckdb.Error as exc:
        raise InvalidInputError("Invalid or unsupported SQL") from exc


def _pick_target_sheet(sql: str, catalog: list[dict[str, Any]]) -> dict[str, Any]:
    lowered = sql.lower()
    ordered = sorted(catalog, key=lambda sh: len(str(sh["table_name"])), reverse=True)
    for sheet in ordered:
        tname = str(sheet["table_name"]).lower()
        if re.search(rf"(?<![a-z0-9_]){re.escape(tname)}(?![a-z0-9_])", lowered):
            return sheet
    return catalog[0]


def _leading_dash_depth(text: str) -> int | None:
    stripped = text.strip()
    if not stripped.startswith("-"):
        return 0
    depth = 0
    for part in stripped.split():
        if part == "-":
            depth += 1
        elif part.startswith("-"):
            depth += len(part) - len(part.lstrip("-"))
            break
        else:
            break
    return depth


def _row_hierarchy_text(row: dict[str, Any]) -> tuple[int, str] | None:
    """Extract hierarchy dash depth and concise label from a spreadsheet row."""
    candidates: list[str] = []
    for k, v in row.items():
        if k in {"row_index", "parent_context"} or v in ("", None):
            continue
        s = str(v).strip()
        if len(s) >= 2 and not s.replace(".", "", 1).isdigit():
            candidates.append(s)
    for txt in candidates:
        if txt.startswith("-"):
            depth = _leading_dash_depth(txt) or 1
            return depth, txt
    if candidates:
        code = next((c for c in candidates if _CODE_TOKEN_RE.search(c) and len(c) <= 20), "")
        desc = max(candidates, key=len)
        label = f"{code}: {desc}" if code and code not in desc else desc
        return 0, label[:160]
    return None


def _build_header_labels(sheet: dict[str, Any]) -> dict[str, str]:
    raw_cols = sheet.get("columns") or []
    header_counts = Counter(
        str(c.get("header") or "").strip() for c in raw_cols if str(c.get("header") or "").strip()
    )
    labels: dict[str, str] = {}
    for col in raw_cols:
        sql_name = str(col.get("sql_name") or "").strip()
        hdr = str(col.get("header") or "").strip()
        if not sql_name:
            continue
        if not hdr or hdr == sql_name or hdr.startswith("col_"):
            labels[sql_name] = sql_name
        elif header_counts[hdr] > 1:
            labels[sql_name] = f"{hdr} ({sql_name})"
        else:
            labels[sql_name] = hdr
    return labels


class TabularQueryEngine:
    """Generates, self-repairs, and runs read-only DuckDB SELECT queries over `tabular_sheets`."""

    def __init__(
        self,
        *,
        store: LocalStore,
        tabular_store: TabularStore,
        llm: LLMAdapter,
        max_rows: int = 30,
    ) -> None:
        self.store = store
        self.tabular_store = tabular_store
        self.llm = llm
        self.max_rows = max_rows

    @staticmethod
    def _select_candidate_catalog(
        catalog: list[dict[str, Any]],
        user_query: str,
        target_sheets: Sequence[SheetRef | str] | None,
    ) -> list[dict[str, Any]]:
        if target_sheets:
            picked: list[dict[str, Any]] = []
            for name in target_sheets:
                matches = (
                    [
                        sh
                        for sh in catalog
                        if (
                            str(sh["file_id"]) == name.file_id
                            and str(sh["sheet_name"]) == name.sheet_name
                        )
                        if isinstance(name, SheetRef)
                    ]
                    if isinstance(name, SheetRef)
                    else [
                        sh
                        for sh in catalog
                        if str(sh["sheet_name"]).strip().casefold() == name.strip().casefold()
                    ]
                )
                # Never silently pick a workbook for a missing or ambiguous name.
                if len(matches) != 1:
                    return []
                if matches[0] not in picked:
                    picked.append(matches[0])
            if picked:
                return [
                    {
                        "title": sh["title"],
                        "sheet_name": sh["sheet_name"],
                        "table_name": sh["table_name"],
                        "row_count": sh["row_count"],
                        "banner": str(sh["banner"])[:220],
                        "columns": sh["columns"],
                        "sample_rows": sh["sample_rows"][:3],
                    }
                    for sh in picked[:3]
                ]
            return []

        q_terms = {t for t in re.findall(r"[0-9a-zA-Z]+", user_query.lower()) if len(t) >= 2}

        def _sheet_score(sh: dict[str, Any]) -> tuple[int, int]:
            hay = (
                f"{sh['title']} {sh['sheet_name']} {sh['banner']} "
                + " ".join(str(c.get("header", "")) for c in sh["columns"][:25])
            ).lower()
            hits = sum(1 for t in q_terms if t in hay)
            return hits, int(sh.get("row_count", 0))

        ranked = sorted(catalog, key=_sheet_score, reverse=True)
        return [
            {
                "title": sh["title"],
                "sheet_name": sh["sheet_name"],
                "table_name": sh["table_name"],
                "row_count": sh["row_count"],
                "banner": str(sh["banner"])[:220],
                "columns": sh["columns"] if idx < 3 else sh["columns"][:30],
                "sample_rows": sh["sample_rows"][:2] if idx < 6 else [],
            }
            for idx, sh in enumerate(ranked[:8])
        ]

    async def _generate_sql(self, prompt: str) -> str:
        raw_sql = await self.llm.complete(
            [{"role": "user", "content": prompt}],
            temperature=0.0,
            max_tokens=512,
            reasoning_enabled=False,
        )
        return _strip_sql_fences(raw_sql)

    async def _enrich_parent_context(
        self,
        table_name: str,
        row_index: int,
        row: dict[str, Any],
    ) -> str:
        """Fetch preceding hierarchy rows inside `row_index - 6 .. row_index - 1` when indented."""
        info = _row_hierarchy_text(row)
        if info is None or info[0] <= 0:
            return ""
        cur_depth = info[0]
        try:
            win = await self.tabular_store.fetch_row_window(table_name, row_index, radius=6)
        except Exception:
            return ""

        ancestors: list[str] = []
        min_depth = cur_depth
        earlier = [r for r in win.rows if int(r.get("row_index") or 0) < row_index]
        for prev_row in reversed(earlier):
            prev_info = _row_hierarchy_text(prev_row)
            if prev_info is None:
                continue
            p_depth, p_label = prev_info
            if p_depth < min_depth:
                ancestors.append(p_label)
                min_depth = p_depth
                if min_depth == 0:
                    break
        if not ancestors:
            return ""
        return " > ".join(reversed(ancestors))

    async def query(
        self,
        user_query: str,
        *,
        collections: list[str] | None = None,
        file_ids: list[str] | None = None,
        target_sheets: Sequence[SheetRef | str] | None = None,
    ) -> TabularLookupBundle:
        catalog = await self.store.list_tabular_catalog(collections=collections, file_ids=file_ids)
        if not catalog:
            return TabularLookupBundle()

        compact_catalog = self._select_candidate_catalog(catalog, user_query, target_sheets)
        if target_sheets and not compact_catalog:
            return TabularLookupBundle(error="Requested sheet is unknown or ambiguous")
        prompt = (
            "You are a DuckDB SQL generator. Given the JSON Sheet Catalog "
            "(where `row_index` is INTEGER and data columns are VARCHAR) and a user question, "
            "output ONLY a single valid read-only DuckDB SELECT query returning matching row(s).\n"
            "Rules:\n"
            "- Double-quote table and column identifiers.\n"
            "- Use exact `table_name` and `sql_name` values belonging to that chosen table ONLY "
            "(never mix column names across sheets).\n"
            "- When looking up all details/rates for specific code(s) or item(s) on a wide sheet, "
            "`SELECT *` is preferred so no rate column is missed; otherwise include `row_index`.\n"
            "- For numeric/code lookups (which may have or omit dots like `5208.22.00` vs "
            "`52082200`), normalize with `REPLACE(\"col\", '.', '') = '<digits>'` or `LIKE`.\n"
            "- Output ONLY raw SQL with no explanation or markdown fences.\n\n"
            f"Catalog:\n{json.dumps(compact_catalog, ensure_ascii=False)}\n\n"
            f"Question: {user_query}"
        )

        sql = await self._generate_sql(prompt)
        if not sql:
            return TabularLookupBundle(error="LLM returned empty SQL")

        qres: TabularQueryResult | None = None
        last_err = ""
        allowed_tables = {str(sh["table_name"]) for sh in compact_catalog}
        try:
            await asyncio.to_thread(_validate_target_sql_sync, sql, allowed_tables)
        except InvalidInputError as exc:
            return TabularLookupBundle(error=str(exc))
        try:
            qres = await self.tabular_store.query_readonly(sql, max_rows=self.max_rows)
        except (InvalidInputError, DatabaseOperationError) as exc:
            last_err = str(exc)
            logger.warning("Tabular SQL failed (retrying 1x): {} | sql={}", exc, sql)
            failed_sheet = _pick_target_sheet(sql, catalog)
            failed_schema = json.dumps(
                {
                    "table_name": failed_sheet["table_name"],
                    "sheet_name": failed_sheet["sheet_name"],
                    "columns": failed_sheet["columns"],
                },
                ensure_ascii=False,
            )
            repair_prompt = (
                "The previous DuckDB SELECT query failed. Fix it using ONLY exact `table_name` "
                "and exact `sql_name` columns from the target schema below. "
                "Output ONLY the corrected raw DuckDB SELECT SQL.\n\n"
                f"Failed SQL:\n{sql}\n\n"
                f"DuckDB Error:\n{last_err}\n\n"
                f"Target Table Schema:\n{failed_schema}\n\n"
                f"Question: {user_query}"
            )
            repaired_sql = await self._generate_sql(repair_prompt)
            if repaired_sql:
                sql = repaired_sql
                try:
                    await asyncio.to_thread(_validate_target_sql_sync, sql, allowed_tables)
                    qres = await self.tabular_store.query_readonly(sql, max_rows=self.max_rows)
                    last_err = ""
                except (InvalidInputError, DatabaseOperationError) as exc2:
                    last_err = str(exc2)
                    logger.error("Tabular SQL retry also failed: {} | sql={}", exc2, sql)
                    return TabularLookupBundle(sql=sql, error=last_err)
            else:
                return TabularLookupBundle(sql=sql, error=last_err)

        assert qres is not None
        # 1x code-normalization retry if 0 rows returned on a specific dotted/undotted code query
        if not qres.rows and _CODE_TOKEN_RE.search(user_query) and "replace(" not in sql.lower():
            logger.info("Tabular SQL returned 0 rows (retrying code normalization): sql={}", sql)
            chosen = _pick_target_sheet(sql, catalog)
            chosen_schema = json.dumps(
                {
                    "table_name": chosen["table_name"],
                    "sheet_name": chosen["sheet_name"],
                    "columns": chosen["columns"],
                },
                ensure_ascii=False,
            )
            code_retry_prompt = (
                "The previous DuckDB SELECT query returned 0 rows. Retry using `SELECT *` and "
                "flexible matching like `REPLACE(CAST(\"col\" AS VARCHAR), '.', '') LIKE '%code%'` "
                "using ONLY the exact columns below. Output ONLY raw SQL.\n\n"
                f"Previous SQL:\n{sql}\n\n"
                f"Target Table Schema:\n{chosen_schema}\n\n"
                f"Question: {user_query}"
            )
            retried_sql = await self._generate_sql(code_retry_prompt)
            if retried_sql:
                try:
                    await asyncio.to_thread(_validate_target_sql_sync, retried_sql, allowed_tables)
                    retried_res = await self.tabular_store.query_readonly(
                        retried_sql, max_rows=self.max_rows
                    )
                    if retried_res.rows:
                        sql = retried_sql
                        qres = retried_res
                except (InvalidInputError, DatabaseOperationError) as exc3:
                    logger.warning("Tabular code-normalization retry error: {}", exc3)

        if not qres.rows:
            return TabularLookupBundle(sql=sql, columns=qres.columns, rows=[])

        target = _pick_target_sheet(sql, catalog)
        header_map = _build_header_labels(target)
        enrich_hier = len(qres.rows) <= 5
        evidences: list[TabularEvidence] = []

        for row in qres.rows:
            ridx_raw = row.get("row_index")
            if isinstance(ridx_raw, int):
                ridx: int | None = ridx_raw
            elif ridx_raw is not None and str(ridx_raw).isdigit():
                ridx = int(str(ridx_raw))
            else:
                ridx = None
            loc = (
                f"Sheet {target['sheet_name']}, Dòng {ridx}"
                if ridx
                else f"Sheet {target['sheet_name']}"
            )
            label = f"{target['title']} | {loc}"
            kv_parts = [
                f"{header_map.get(k, k)}={v}"
                for k, v in row.items()
                if k != "parent_context" and v not in ("", None)
            ]
            parent_chain = ""
            if enrich_hier and ridx is not None:
                parent_chain = await self._enrich_parent_context(
                    str(target["table_name"]), ridx, row
                )
            prefix = f"Ngữ cảnh mục cha: {parent_chain} | " if parent_chain else ""
            kv = prefix + ", ".join(kv_parts)
            evidences.append(
                TabularEvidence(
                    file_id=str(target["file_id"]),
                    rel_path=str(target["rel_path"]),
                    title=str(target["title"]),
                    collection=str(target["collection"]),
                    sheet_name=str(target["sheet_name"]),
                    table_name=str(target["table_name"]),
                    row_index=ridx,
                    label=label,
                    summary_line=f"[{label}] {kv}",
                    columns=qres.columns,
                    rows=qres.rows,
                )
            )

        return TabularLookupBundle(
            evidences=evidences,
            sql=sql,
            columns=qres.columns,
            rows=qres.rows,
        )
