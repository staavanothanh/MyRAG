"""Deep module wrapping DuckDB in-process storage and strict read-only tabular SQL."""

import asyncio
import csv
import re
import tempfile
import threading
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import duckdb
from loguru import logger

from myrag.exceptions import DatabaseOperationError, InvalidInputError

_FORBIDDEN_SQL_RE = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|COPY|ATTACH|DETACH|"
    r"PRAGMA|EXPORT|IMPORT|CALL|LOAD|INSTALL|TRUNCATE)\b|\bREPLACE\s+INTO\b",
    re.IGNORECASE,
)


def _quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def build_header_labels(sheet: dict[str, Any]) -> dict[str, str]:
    """Map DuckDB `sql_name` columns to human-readable spreadsheet header labels."""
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


def validate_readonly_sql(sql: str) -> str:
    """Validate and normalize a single read-only SELECT / WITH DuckDB query."""
    cleaned = sql.strip()
    while cleaned.endswith(";"):
        cleaned = cleaned[:-1].rstrip()
    if not cleaned:
        raise InvalidInputError("SQL query must not be empty")
    if ";" in cleaned:
        raise InvalidInputError("Multiple SQL statements are not allowed")
    first_token = cleaned.split(None, 1)[0].upper()
    if first_token not in {"SELECT", "WITH"}:
        raise InvalidInputError("Only SELECT / WITH read-only queries are permitted")
    if _FORBIDDEN_SQL_RE.search(cleaned):
        raise InvalidInputError("SQL contains forbidden write/DDL keyword")
    return cleaned


@dataclass(slots=True)
class TabularQueryResult:
    """Result set returned by a read-only DuckDB query."""

    columns: list[str]
    rows: list[dict[str, Any]]
    row_count: int
    truncated: bool


class TabularStore:
    """In-process DuckDB repository for Track A spreadsheets/CSV and read-only lookups."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self._write_lock = threading.Lock()

    def _load_sheet_sync(
        self,
        table_name: str,
        columns: list[str],
        rows: list[dict[str, Any]],
    ) -> int:
        user_columns = [
            c for c in columns if c not in {"row_index", "parent_row_index", "parent_context"}
        ]
        if not user_columns or not rows:
            return 0
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        fieldnames = ["row_index", "parent_row_index", "parent_context", *user_columns]

        with tempfile.NamedTemporaryFile(
            mode="w",
            suffix=".csv",
            encoding="utf-8",
            newline="",
            delete=False,
        ) as tmp:
            tmp_path = Path(tmp.name)
            writer = csv.writer(tmp)
            writer.writerow(fieldnames)
            for rec in rows:
                raw_pri = rec.get("parent_row_index")
                pri_str = "" if raw_pri is None or raw_pri == "" else str(raw_pri)
                writer.writerow(
                    [
                        str(rec.get("row_index", 0)),
                        pri_str,
                        str(rec.get("parent_context", "")),
                        *[str(rec.get(col, "")) for col in user_columns],
                    ]
                )

        try:
            with self._write_lock:
                con = duckdb.connect(str(self.db_path))
                try:
                    quoted_tbl = _quote_ident(table_name)
                    csv_lit = str(tmp_path).replace("\\", "/").replace("'", "''")
                    con.execute(
                        f"CREATE OR REPLACE TABLE {quoted_tbl} AS "
                        f"SELECT CAST(row_index AS INTEGER) AS row_index, "
                        f"TRY_CAST(NULLIF(parent_row_index, '') AS INTEGER) AS parent_row_index, "
                        f"COALESCE(parent_context, '') AS parent_context, "
                        f"* EXCLUDE (row_index, parent_row_index, parent_context) "
                        f"FROM read_csv('{csv_lit}', all_varchar=true, header=true)"
                    )
                    return len(rows)
                except duckdb.Error as exc:
                    raise DatabaseOperationError(
                        f"Failed to load sheet into DuckDB table {table_name}: {exc}"
                    ) from exc
                finally:
                    con.close()
        finally:
            tmp_path.unlink(missing_ok=True)

    async def load_sheet_from_rows(
        self,
        table_name: str,
        columns: list[str],
        rows: list[dict[str, Any]],
    ) -> int:
        """Bulk-load sheet records into DuckDB via UTF-8 temp CSV `read_csv`."""
        return await asyncio.to_thread(self._load_sheet_sync, table_name, columns, rows)

    def _drop_tables_sync(self, table_names: list[str]) -> None:
        if not table_names or not self.db_path.exists():
            return
        with self._write_lock:
            con = duckdb.connect(str(self.db_path))
            try:
                for tname in table_names:
                    con.execute(f"DROP TABLE IF EXISTS {_quote_ident(tname)}")
            except duckdb.Error as exc:
                raise DatabaseOperationError(f"Failed dropping DuckDB tables: {exc}") from exc
            finally:
                con.close()

    async def drop_tables(self, table_names: list[str]) -> None:
        """Drop DuckDB tables associated with removed or replaced vault files."""
        await asyncio.to_thread(self._drop_tables_sync, table_names)

    @staticmethod
    def _cursor_to_result(
        cur: duckdb.DuckDBPyConnection,
        *,
        max_rows: int | None = None,
    ) -> TabularQueryResult:
        desc = cur.description or []
        col_names = [str(col[0]) for col in desc]
        if max_rows is not None:
            fetched = cur.fetchmany(max_rows + 1)
            truncated = len(fetched) > max_rows
            capped = fetched[:max_rows]
        else:
            capped = cur.fetchall()
            truncated = False
        rows = [dict(zip(col_names, row, strict=True)) for row in capped]
        return TabularQueryResult(
            columns=col_names,
            rows=rows,
            row_count=len(rows),
            truncated=truncated,
        )

    def _query_readonly_sync(self, sql: str, max_rows: int) -> TabularQueryResult:
        validated = validate_readonly_sql(sql)
        if not self.db_path.exists():
            raise DatabaseOperationError("Tabular DuckDB index does not exist yet")
        con = duckdb.connect(str(self.db_path), read_only=True)
        try:
            cur = con.execute(validated)
            return self._cursor_to_result(cur, max_rows=max_rows)
        except duckdb.Error as exc:
            raise DatabaseOperationError(f"DuckDB read-only query failed: {exc}") from exc
        finally:
            con.close()

    async def query_readonly(self, sql: str, *, max_rows: int = 50) -> TabularQueryResult:
        """Execute a validated single-statement SELECT/WITH query in DuckDB read-only mode."""
        return await asyncio.to_thread(self._query_readonly_sync, sql, max_rows)

    def _list_existing_tables_sync(self) -> set[str]:
        if not self.db_path.exists():
            return set()
        con = duckdb.connect(str(self.db_path), read_only=True)
        try:
            rows = con.execute("SHOW TABLES").fetchall()
            return {str(row[0]) for row in rows if row and row[0]}
        except duckdb.Error as exc:
            raise DatabaseOperationError(f"DuckDB table listing failed: {exc}") from exc
        finally:
            con.close()

    async def list_existing_tables(self) -> set[str]:
        """Return table names currently present in DuckDB (read-only)."""
        return await asyncio.to_thread(self._list_existing_tables_sync)

    def _query_readonly_batch_sync(
        self,
        items: Sequence[tuple[str, Sequence[Any]]],
        max_rows: int,
    ) -> list[TabularQueryResult | None]:
        if not items or not self.db_path.exists():
            return [None for _ in items]
        validated_items = [(validate_readonly_sql(sql), list(params)) for sql, params in items]
        con = duckdb.connect(str(self.db_path), read_only=True)
        results: list[TabularQueryResult | None] = []
        try:
            for validated, param_list in validated_items:
                try:
                    cur = con.execute(validated, param_list)
                    results.append(self._cursor_to_result(cur, max_rows=max_rows))
                except duckdb.CatalogException as exc:
                    if "does not exist" in str(exc).lower():
                        logger.warning(
                            "Skipping missing DuckDB table during readonly batch query: {}",
                            exc,
                        )
                        results.append(None)
                    else:
                        raise DatabaseOperationError(
                            f"DuckDB read-only query failed: {exc}"
                        ) from exc
                except duckdb.Error as exc:
                    raise DatabaseOperationError(f"DuckDB read-only query failed: {exc}") from exc
            return results
        finally:
            con.close()

    async def query_readonly_batch(
        self,
        items: Sequence[tuple[str, Sequence[Any]]],
        *,
        max_rows: int = 50,
    ) -> list[TabularQueryResult | None]:
        """Run multiple read-only parameterized queries over one DuckDB connection."""
        return await asyncio.to_thread(self._query_readonly_batch_sync, items, max_rows)

    def _query_readonly_params_sync(
        self, sql: str, params: Sequence[Any], max_rows: int
    ) -> TabularQueryResult:
        validated = validate_readonly_sql(sql)
        if not self.db_path.exists():
            return TabularQueryResult(columns=[], rows=[], row_count=0, truncated=False)
        con = duckdb.connect(str(self.db_path), read_only=True)
        try:
            cur = con.execute(validated, list(params))
            return self._cursor_to_result(cur, max_rows=max_rows)
        except duckdb.Error as exc:
            raise DatabaseOperationError(f"DuckDB read-only query failed: {exc}") from exc
        finally:
            con.close()

    async def query_readonly_params(
        self,
        sql: str,
        params: Sequence[Any] = (),
        *,
        max_rows: int = 50,
    ) -> TabularQueryResult:
        """Execute a parameterized single-statement SELECT/WITH query in DuckDB read-only mode."""
        return await asyncio.to_thread(self._query_readonly_params_sync, sql, params, max_rows)

    def _fetch_row_window_sync(
        self, table_name: str, row_center: int, radius: int
    ) -> TabularQueryResult:
        if not self.db_path.exists():
            raise DatabaseOperationError("Tabular DuckDB index does not exist yet")
        con = duckdb.connect(str(self.db_path), read_only=True)
        try:
            low = max(1, row_center - max(0, radius))
            high = row_center + max(0, radius)
            limit = max(1, min(101, max(0, radius) * 2 + 1))
            cur = con.execute(
                f"SELECT * FROM {_quote_ident(table_name)} "
                "WHERE row_index BETWEEN ? AND ? ORDER BY row_index LIMIT ?",
                [low, high, limit],
            )
            return self._cursor_to_result(cur)
        except duckdb.Error as exc:
            raise DatabaseOperationError(f"DuckDB row window lookup failed: {exc}") from exc
        finally:
            con.close()

    async def fetch_row_window(
        self, table_name: str, row_center: int, radius: int = 5
    ) -> TabularQueryResult:
        """Fetch surrounding rows around `row_center` for Citation Inspector preview."""
        return await asyncio.to_thread(self._fetch_row_window_sync, table_name, row_center, radius)

    def _fetch_preceding_rows_sync(
        self, table_name: str, before_row_index: int, limit: int
    ) -> TabularQueryResult:
        if not self.db_path.exists():
            raise DatabaseOperationError("Tabular DuckDB index does not exist yet")
        if limit <= 0 or before_row_index <= 1:
            return TabularQueryResult(columns=[], rows=[], row_count=0, truncated=False)
        con = duckdb.connect(str(self.db_path), read_only=True)
        try:
            cur = con.execute(
                f"SELECT * FROM {_quote_ident(table_name)} "
                "WHERE row_index < ? ORDER BY row_index DESC LIMIT ?",
                [before_row_index, limit],
            )
            return self._cursor_to_result(cur)
        except duckdb.Error as exc:
            raise DatabaseOperationError(f"DuckDB backward row lookup failed: {exc}") from exc
        finally:
            con.close()

    async def fetch_preceding_rows(
        self,
        table_name: str,
        before_row_index: int,
        *,
        limit: int = 200,
    ) -> TabularQueryResult:
        """Fetch up to `limit` rows immediately preceding `before_row_index` in descending order."""
        return await asyncio.to_thread(
            self._fetch_preceding_rows_sync, table_name, before_row_index, limit
        )
