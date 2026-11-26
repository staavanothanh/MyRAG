"""Deep module translating natural-language queries into safe read-only DuckDB lookups."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from myrag.ai.llm import LLMAdapter
from myrag.db.store import LocalStore
from myrag.db.tabular_store import TabularQueryResult, TabularStore
from myrag.exceptions import DatabaseOperationError, InvalidInputError
from myrag.utils.text_utils import clean_thinking_content

_SQL_FENCE_RE = re.compile(r"^```(?:sql)?\s*|```$", re.IGNORECASE | re.MULTILINE)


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


def _pick_target_sheet(sql: str, catalog: list[dict[str, Any]]) -> dict[str, Any]:
    lowered = sql.lower()
    for sheet in catalog:
        tname = str(sheet["table_name"]).lower()
        if tname in lowered:
            return sheet
    return catalog[0]


class TabularQueryEngine:
    """Generates and runs read-only DuckDB SELECT queries over indexed `tabular_sheets`."""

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

    async def query(
        self,
        user_query: str,
        *,
        collections: list[str] | None = None,
    ) -> TabularLookupBundle:
        catalog = await self.store.list_tabular_catalog(collections=collections)
        if not catalog:
            return TabularLookupBundle()

        q_terms = {t for t in re.findall(r"[0-9a-zA-Z]+", user_query.lower()) if len(t) >= 2}

        def _sheet_score(sh: dict[str, Any]) -> int:
            hay = (
                f"{sh['title']} {sh['sheet_name']} {sh['banner']} "
                + " ".join(str(c.get("header", "")) for c in sh["columns"][:20])
            ).lower()
            return sum(1 for t in q_terms if t in hay)

        ranked_catalog = sorted(catalog, key=_sheet_score, reverse=True)
        compact_catalog = [
            {
                "title": sh["title"],
                "sheet_name": sh["sheet_name"],
                "table_name": sh["table_name"],
                "row_count": sh["row_count"],
                "banner": str(sh["banner"])[:220],
                "columns": sh["columns"][:50] if idx < 12 else sh["columns"][:15],
                "sample_rows": sh["sample_rows"][:2] if idx < 12 else [],
            }
            for idx, sh in enumerate(ranked_catalog[:45])
        ]

        prompt = (
            "You are a DuckDB SQL generator. Given the JSON Sheet Catalog "
            "(where `row_index` is INTEGER and data columns are VARCHAR) and a user question, "
            "output ONLY a single valid read-only DuckDB SELECT query returning `row_index` "
            "and the requested value column(s).\n"
            "Rules:\n"
            "- Double-quote table and column identifiers.\n"
            "- Use exact `table_name` and `sql_name` values from the catalog.\n"
            "- Always include `row_index` in the SELECT projection when querying sheet rows.\n"
            "- Output ONLY raw SQL with no explanation or markdown fences.\n\n"
            f"Catalog:\n{json.dumps(compact_catalog, ensure_ascii=False)}\n\nQuestion: {user_query}"
        )

        raw_sql = await self.llm.complete(
            [{"role": "user", "content": prompt}],
            temperature=0.0,
            max_tokens=512,
            reasoning_enabled=False,
        )
        sql = _strip_sql_fences(raw_sql)
        if not sql:
            return TabularLookupBundle(error="LLM returned empty SQL")

        try:
            qres: TabularQueryResult = await self.tabular_store.query_readonly(
                sql, max_rows=self.max_rows
            )
        except (InvalidInputError, DatabaseOperationError) as exc:
            return TabularLookupBundle(sql=sql, error=str(exc))

        if not qres.rows:
            return TabularLookupBundle(sql=sql, columns=qres.columns, rows=[])

        target = _pick_target_sheet(sql, catalog)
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
            kv = ", ".join(f"{k}={v}" for k, v in row.items() if v not in ("", None))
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
