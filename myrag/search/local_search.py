"""LocalVaultSearchService: 100% local (0% AI) parallel SQLite FTS5 + DuckDB search.

Strictly obeys ADR-02 (in-process SQLite + DuckDB), ADR-04 (read-only vault),
and ADR-05 (domain/language/template agnostic via đ/Đ -> d/D + NFD + trigram/substring).
"""

from __future__ import annotations

import asyncio
import re
import sqlite3
import threading
import time
import unicodedata
from collections import OrderedDict, defaultdict
from dataclasses import dataclass
from typing import Any, Literal

from loguru import logger

from myrag.api.schemas import (
    LocalSearchHit,
    SearchRowCell,
    VaultSearchCounts,
    VaultSearchResponse,
)
from myrag.db.store import LocalStore
from myrag.db.tabular_store import (
    TabularQueryResult,
    TabularStore,
    _quote_ident,
    build_header_labels,
)
from myrag.utils.text_utils import (
    norm_unicode_for_fts,
    safe_fts_trigram_terms,
    safe_fts_unicode_query,
)

_TOKEN_RE = re.compile(r"[0-9a-zA-Z]+")
_CODE_PUNCT_RE = re.compile(r"[-/_.]")
_FTS_UNSAFE_RE = re.compile(r'["\'\(\)\*\:\^\{\}\[\]]')


@dataclass(slots=True)
class _QueryAnalysis:
    raw_query: str
    raw_cf: str
    norm_query: str
    norm_terms: list[str]
    raw_terms: list[str]
    code_tokens: list[str]
    trigram_terms: list[str]
    is_single_code_query: bool
    has_diacritics: bool


def _analyze_query(raw_query: str) -> _QueryAnalysis:
    clean = raw_query.strip()
    raw_cf = clean.casefold()
    norm_q = norm_unicode_for_fts(clean)
    norm_terms = list(dict.fromkeys(tok for tok in _TOKEN_RE.findall(norm_q) if len(tok) >= 2))

    raw_parts = [p.strip(",;:!?\"'()[]{}") for p in clean.split()]
    raw_terms = list(dict.fromkeys(p for p in raw_parts if len(p) >= 2))

    code_tokens = list(
        dict.fromkeys(
            p.casefold()
            for p in raw_parts
            if len(p) >= 3 and _CODE_PUNCT_RE.search(p) and any(ch.isalnum() for ch in p)
        )
    )

    trigram_terms = safe_fts_trigram_terms(clean, max_terms=8)
    cleaned_phrase = _FTS_UNSAFE_RE.sub(" ", clean).strip()
    if 3 <= len(cleaned_phrase) <= 80 and (
        " " in cleaned_phrase or _CODE_PUNCT_RE.search(cleaned_phrase)
    ):
        phrase_q = f'"{cleaned_phrase}"'
        if phrase_q not in trigram_terms:
            trigram_terms = [phrase_q, *trigram_terms[:7]]

    is_single_code = (
        len(raw_parts) == 1
        and len(clean) >= 3
        and bool(_CODE_PUNCT_RE.search(clean))
        and any(ch.isalnum() for ch in clean)
    )
    return _QueryAnalysis(
        raw_query=clean,
        raw_cf=raw_cf,
        norm_query=norm_q,
        norm_terms=norm_terms,
        raw_terms=raw_terms,
        code_tokens=code_tokens,
        trigram_terms=trigram_terms,
        is_single_code_query=is_single_code,
        has_diacritics=(raw_cf != norm_q),
    )


def _build_norm_map(text: str) -> tuple[str, list[int]]:
    """Return `(norm_unicode_for_fts(text), index_map)` mapping each norm char to raw index."""
    norm_chars: list[str] = []
    idx_map: list[int] = []
    for raw_idx, ch in enumerate(text):
        mapped = "d" if ch == "đ" else ("D" if ch == "Đ" else ch)
        nfd = unicodedata.normalize("NFD", mapped)
        for sub in nfd:
            if unicodedata.category(sub) != "Mn":
                norm_chars.append(sub.lower())
                idx_map.append(raw_idx)
    return "".join(norm_chars), idx_map


def _expand_raw_end(text: str, raw_end: int) -> int:
    while raw_end < len(text) and unicodedata.category(text[raw_end]) == "Mn":
        raw_end += 1
    return raw_end


def _find_norm_spans(text: str, needles_norm: list[str]) -> list[tuple[int, int]]:
    if not text or not needles_norm:
        return []
    norm_text, idx_map = _build_norm_map(text)
    if not norm_text:
        return []

    spans: list[tuple[int, int]] = []
    for needle in needles_norm:
        if not needle:
            continue
        start_pos = 0
        while True:
            pos = norm_text.find(needle, start_pos)
            if pos < 0:
                break
            end_pos = pos + len(needle) - 1
            raw_s = idx_map[pos]
            raw_e = _expand_raw_end(text, idx_map[end_pos] + 1)
            spans.append((raw_s, raw_e))
            start_pos = pos + len(needle)
            if len(spans) >= 24:
                break
    if not spans:
        return []

    spans.sort()
    merged: list[tuple[int, int]] = [spans[0]]
    for s, e in spans[1:]:
        ps, pe = merged[-1]
        if s <= pe:
            merged[-1] = (ps, max(pe, e))
        else:
            merged.append((s, e))
    return merged


def _needles_for_highlight(qa: _QueryAnalysis) -> list[str]:
    candidates: list[str] = []
    if len(qa.norm_query) >= 2:
        candidates.append(qa.norm_query)
    for tok in qa.code_tokens:
        norm_tok = norm_unicode_for_fts(tok)
        if norm_tok and norm_tok not in candidates:
            candidates.append(norm_tok)
    for tok in qa.norm_terms:
        if tok not in candidates:
            candidates.append(tok)
    if not candidates and qa.norm_query:
        candidates.append(qa.norm_query)
    return candidates


def _collect_matched_terms(text: str, spans: list[tuple[int, int]]) -> list[str]:
    terms: list[str] = []
    seen_cf: set[str] = set()
    for s, e in spans:
        piece = text[s:e].strip()
        if not piece:
            continue
        cf = piece.casefold()
        if cf not in seen_cf:
            seen_cf.add(cf)
            terms.append(piece)
        if len(terms) >= 12:
            break
    return terms


def _extract_snippet_and_terms(
    content: str,
    title: str,
    qa: _QueryAnalysis,
    *,
    max_len: int = 280,
) -> tuple[str, list[str]]:
    needles = _needles_for_highlight(qa)
    spans = _find_norm_spans(content, needles)
    matched_terms = _collect_matched_terms(content, spans)
    if not matched_terms:
        title_spans = _find_norm_spans(title, needles)
        matched_terms = _collect_matched_terms(title, title_spans)

    clean_content = content.strip()
    if len(clean_content) <= max_len:
        return clean_content, matched_terms

    anchor = spans[0][0] if spans else 0
    win_start = max(0, anchor - 90)
    win_end = min(len(content), win_start + max_len)
    if win_end - win_start < max_len and win_start > 0:
        win_start = max(0, win_end - max_len)

    if win_start > 0:
        ws = content.find(" ", win_start, anchor + 1)
        if ws != -1 and ws - win_start < 24:
            win_start = ws + 1
    if win_end < len(content):
        we = content.rfind(" ", win_start, win_end)
        if we != -1 and win_end - we < 24:
            win_end = we

    snippet = content[win_start:win_end].strip()
    if win_start > 0:
        snippet = "…" + snippet
    if win_end < len(content):
        snippet = snippet + "…"
    return snippet, matched_terms


@dataclass(slots=True)
class _CachedSearchBundle:
    created_at: float
    doc_hits: list[LocalSearchHit] | None
    tab_hits: list[LocalSearchHit] | None
    doc_truncated: bool = False


class LocalVaultSearchService:
    """Parallel local-only search over SQLite FTS5 (`chunks`) and DuckDB (`TabularStore`)."""

    def __init__(
        self,
        *,
        store: LocalStore,
        tabular_store: TabularStore,
        per_sheet_cap: int = 15,
        max_doc_candidates: int = 120,
        cache_ttl_seconds: float = 300.0,
        cache_max_entries: int = 32,
    ) -> None:
        self.store = store
        self.tabular_store = tabular_store
        self.per_sheet_cap = max(1, per_sheet_cap)
        self.max_doc_candidates = max(20, max_doc_candidates)
        self.cache_ttl_seconds = max(0.0, cache_ttl_seconds)
        self.cache_max_entries = max(1, cache_max_entries)
        self._cache: OrderedDict[tuple[Any, ...], _CachedSearchBundle] = OrderedDict()
        self._cache_lock = threading.Lock()

    def clear_cache(self) -> None:
        """Clear all cached local search results."""
        with self._cache_lock:
            self._cache.clear()

    def _get_vault_fingerprint_sync(self) -> tuple[Any, ...]:
        conn = self.store._connect()
        try:
            vf_row = conn.execute(
                """
                SELECT
                    COUNT(*),
                    COALESCE(
                        SUM(CASE WHEN lifecycle_status = 'active'
                                  AND status = 'indexed' THEN 1 ELSE 0 END),
                        0
                    ),
                    COALESCE(MAX(indexed_at), ''),
                    COALESCE(SUM(size_bytes), 0),
                    COALESCE(SUM(mtime_ns), 0),
                    COALESCE(SUM(chunk_count), 0)
                FROM vault_files
                """
            ).fetchone()
            ts_row = conn.execute(
                """
                SELECT
                    COUNT(*),
                    COALESCE(SUM(row_count), 0),
                    COALESCE(MAX(id), '')
                FROM tabular_sheets
                """
            ).fetchone()
            return (
                int(vf_row[0]) if vf_row else 0,
                int(vf_row[1]) if vf_row else 0,
                str(vf_row[2]) if vf_row else "",
                int(vf_row[3]) if vf_row else 0,
                int(vf_row[4]) if vf_row else 0,
                int(vf_row[5]) if vf_row else 0,
                int(ts_row[0]) if ts_row else 0,
                int(ts_row[1]) if ts_row else 0,
                str(ts_row[2]) if ts_row else "",
            )
        finally:
            conn.close()

    def _lookup_cached_hits(
        self,
        cache_key: tuple[Any, ...],
        *,
        need_doc: bool,
        need_tab: bool,
    ) -> tuple[list[LocalSearchHit] | None, list[LocalSearchHit] | None, bool]:
        if self.cache_ttl_seconds <= 0.0:
            return None, None, False

        vault_sig, raw_query, cols_key, fids_key = cache_key
        now = time.monotonic()
        with self._cache_lock:
            expired_keys = [
                k
                for k, entry in self._cache.items()
                if now - entry.created_at > self.cache_ttl_seconds
            ]
            for k in expired_keys:
                del self._cache[k]

            cached_doc: list[LocalSearchHit] | None = None
            cached_tab: list[LocalSearchHit] | None = None
            doc_truncated = False

            exact = self._cache.get(cache_key)
            if exact is not None:
                self._cache.move_to_end(cache_key)
                if need_doc and exact.doc_hits is not None:
                    cached_doc = list(exact.doc_hits)
                    doc_truncated = exact.doc_truncated
                if need_tab and exact.tab_hits is not None:
                    cached_tab = list(exact.tab_hits)

            missing_needed = (need_doc and cached_doc is None) or (need_tab and cached_tab is None)
            if fids_key is not None and missing_needed:
                fid_set = set(fids_key)
                for key, entry in reversed(list(self._cache.items())):
                    k_vault, k_query, k_cols, k_fids = key
                    if k_vault != vault_sig or k_query != raw_query or k_cols != cols_key:
                        continue
                    if k_fids is not None and not fid_set.issubset(k_fids):
                        continue
                    if (
                        need_doc
                        and cached_doc is None
                        and entry.doc_hits is not None
                        and not entry.doc_truncated
                    ):
                        cached_doc = [h for h in entry.doc_hits if h.file_id in fid_set]
                        doc_truncated = False
                    if need_tab and cached_tab is None and entry.tab_hits is not None:
                        cached_tab = [h for h in entry.tab_hits if h.file_id in fid_set]
                    doc_ready = not need_doc or cached_doc is not None
                    tab_ready = not need_tab or cached_tab is not None
                    if doc_ready and tab_ready:
                        break

            return cached_doc, cached_tab, doc_truncated

    def _store_cached_hits(
        self,
        cache_key: tuple[Any, ...],
        *,
        doc_hits: list[LocalSearchHit] | None,
        tab_hits: list[LocalSearchHit] | None,
        doc_truncated: bool,
        overwrite: bool,
    ) -> None:
        if self.cache_ttl_seconds <= 0.0:
            return

        now = time.monotonic()
        with self._cache_lock:
            existing = None if overwrite else self._cache.get(cache_key)
            if doc_hits is not None:
                merged_doc: list[LocalSearchHit] | None = list(doc_hits)
                merged_trunc = doc_truncated
            elif existing and existing.doc_hits is not None:
                merged_doc = list(existing.doc_hits)
                merged_trunc = existing.doc_truncated
            else:
                merged_doc = None
                merged_trunc = False

            if tab_hits is not None:
                merged_tab: list[LocalSearchHit] | None = list(tab_hits)
            elif existing and existing.tab_hits is not None:
                merged_tab = list(existing.tab_hits)
            else:
                merged_tab = None
            self._cache[cache_key] = _CachedSearchBundle(
                created_at=now,
                doc_hits=merged_doc,
                tab_hits=merged_tab,
                doc_truncated=merged_trunc,
            )
            self._cache.move_to_end(cache_key)
            while len(self._cache) > self.cache_max_entries:
                self._cache.popitem(last=False)

    def _search_documents_sync(
        self,
        qa: _QueryAnalysis,
        *,
        collections: list[str] | None,
        file_ids: list[str] | None,
    ) -> tuple[list[LocalSearchHit], bool]:
        if file_ids is not None and not any(file_ids):
            return [], False

        scoped_cols = [c for c in (collections or []) if c]
        scoped_fids = [f for f in (file_ids or []) if f]

        filter_clauses = [
            "vf.lifecycle_status = 'active'",
            "vf.status = 'indexed'",
            "vf.track != 'track_a'",
        ]
        filter_params: list[Any] = []
        if scoped_cols:
            ph = ",".join("?" for _ in scoped_cols)
            filter_clauses.append(f"vf.collection IN ({ph})")
            filter_params.extend(scoped_cols)
        if scoped_fids:
            ph_f = ",".join("?" for _ in scoped_fids)
            filter_clauses.append(f"vf.id IN ({ph_f})")
            filter_params.extend(scoped_fids)
        join_where = " AND ".join(filter_clauses)

        conn = self.store._connect()
        truncated = False
        try:
            unicode_ranks: dict[int, float] = {}
            trigram_scores: dict[int, float] = {}
            substring_hits: set[int] = set()

            if not qa.is_single_code_query:
                unicode_q = safe_fts_unicode_query(qa.raw_query, max_terms=16)
                if unicode_q:
                    try:
                        rows = conn.execute(
                            f"""
                            SELECT f.rowid AS rid, f.rank AS r
                            FROM chunks_fts_unicode f
                            JOIN chunks c ON c.id = f.rowid
                            JOIN vault_files vf ON vf.id = c.file_id
                            WHERE chunks_fts_unicode MATCH ?
                              AND {join_where}
                            ORDER BY f.rank
                            LIMIT ?
                            """,
                            (unicode_q, *filter_params, self.max_doc_candidates),
                        ).fetchall()
                        if len(rows) >= self.max_doc_candidates:
                            truncated = True
                        for row in rows:
                            rid = int(row["rid"])
                            rank_mag = abs(float(row["r"]))
                            sig = rank_mag / (1.0 + rank_mag)
                            unicode_ranks[rid] = max(unicode_ranks.get(rid, 0.0), sig)
                    except sqlite3.OperationalError:
                        pass

            for term in qa.trigram_terms:
                try:
                    rows = conn.execute(
                        f"""
                        SELECT f.rowid AS rid, f.rank AS r
                        FROM chunks_fts_trigram f
                        JOIN chunks c ON c.id = f.rowid
                        JOIN vault_files vf ON vf.id = c.file_id
                        WHERE chunks_fts_trigram MATCH ?
                          AND {join_where}
                        ORDER BY f.rank
                        LIMIT ?
                        """,
                        (term, *filter_params, self.max_doc_candidates),
                    ).fetchall()
                    if len(rows) >= self.max_doc_candidates:
                        truncated = True
                    is_code = any(ch.isdigit() for ch in term) or bool(_CODE_PUNCT_RE.search(term))
                    weight = 1.35 if is_code else 1.0
                    for row in rows:
                        rid = int(row["rid"])
                        rank_mag = abs(float(row["r"]))
                        sig = weight * (rank_mag / (1.0 + rank_mag))
                        trigram_scores[rid] = max(trigram_scores.get(rid, 0.0), sig)
                except sqlite3.OperationalError:
                    pass

            if (
                qa.is_single_code_query
                or len(qa.raw_query) < 3
                or (not unicode_ranks and not trigram_scores)
            ):
                rows = conn.execute(
                    f"""
                    SELECT c.id AS rid
                    FROM chunks c
                    JOIN vault_files vf ON vf.id = c.file_id
                    WHERE {join_where}
                      AND (
                        instr(lower(c.content), lower(?)) > 0
                        OR instr(lower(vf.title), lower(?)) > 0
                      )
                    LIMIT ?
                    """,
                    (*filter_params, qa.raw_query, qa.raw_query, self.max_doc_candidates),
                ).fetchall()
                if len(rows) >= self.max_doc_candidates:
                    truncated = True
                for row in rows:
                    substring_hits.add(int(row["rid"]))

            candidate_ids = list(
                dict.fromkeys([*trigram_scores.keys(), *unicode_ranks.keys(), *substring_hits])
            )
            if not candidate_ids:
                return [], truncated

            id_ph = ",".join("?" for _ in candidate_ids)
            chunk_rows = conn.execute(
                f"""
                SELECT c.id, c.file_id, vf.rel_path, vf.title, vf.collection,
                       c.content, c.page_start, c.page_end, c.section_path,
                       c.line_start, c.line_end, c.page_image_rel_path
                FROM chunks c
                JOIN vault_files vf ON vf.id = c.file_id
                WHERE c.id IN ({id_ph})
                  AND {join_where}
                """,
                (*candidate_ids, *filter_params),
            ).fetchall()
        finally:
            conn.close()

        hits: list[LocalSearchHit] = []
        for row in chunk_rows:
            cid = int(row["id"])
            file_id = str(row["file_id"])
            rel_path = str(row["rel_path"])
            title = str(row["title"])
            collection = str(row["collection"])
            content = str(row["content"])
            searchable = f"{title}\n{content}"
            searchable_cf = searchable.casefold()
            searchable_norm = norm_unicode_for_fts(searchable)

            if qa.is_single_code_query and qa.raw_cf not in searchable_cf:
                continue

            code_matched = sum(1 for tok in qa.code_tokens if tok in searchable_cf)
            if qa.code_tokens and code_matched == 0 and qa.norm_query not in searchable_norm:
                # Prevent split code tokens (e.g. "33" and "2026") from noisy matches
                if len(qa.norm_terms) <= len(qa.code_tokens) * 2:
                    continue

            term_hits = (
                sum(1 for tok in qa.norm_terms if tok in searchable_norm)
                if qa.norm_terms
                else (1 if qa.norm_query in searchable_norm or qa.raw_cf in searchable_cf else 0)
            )
            term_cov = term_hits / max(1, len(qa.norm_terms))
            exact_phrase_norm = len(qa.norm_query) >= 2 and qa.norm_query in searchable_norm
            exact_phrase_raw = qa.has_diacritics and qa.raw_cf in searchable_cf
            raw_term_bonus = 0.0
            if qa.has_diacritics and qa.raw_terms:
                accented_terms = [
                    t for t in qa.raw_terms if t.casefold() != norm_unicode_for_fts(t)
                ]
                if accented_terms:
                    raw_term_hits = sum(1 for t in accented_terms if t.casefold() in searchable_cf)
                    raw_term_bonus = 0.08 * (raw_term_hits / len(accented_terms))

            title_norm = norm_unicode_for_fts(title)
            title_bonus = 0.08 if (qa.norm_query and qa.norm_query in title_norm) else 0.0
            fts_sig = max(unicode_ranks.get(cid, 0.0), trigram_scores.get(cid, 0.0))
            if cid in substring_hits:
                fts_sig = max(fts_sig, 0.55)

            raw_score = (
                0.28 * min(1.0, fts_sig)
                + 0.28 * term_cov
                + (0.20 if exact_phrase_norm else 0.0)
                + (0.12 if exact_phrase_raw else raw_term_bonus)
                + (0.22 * (code_matched / len(qa.code_tokens)) if qa.code_tokens else 0.0)
                + title_bonus
            )
            if raw_score <= 0.0:
                continue

            score = round(min(1.0, raw_score), 4)
            snippet, matched_terms = _extract_snippet_and_terms(content, title, qa)
            page_start = row["page_start"]
            page_image_rel = str(row["page_image_rel_path"] or "")
            is_pdf = rel_path.lower().endswith(".pdf")
            page_image_url = (
                f"/api/vault/pages/{file_id}/{page_start}"
                if page_start is not None and (page_image_rel or is_pdf)
                else None
            )

            hits.append(
                LocalSearchHit(
                    hit_id=f"doc:{cid}",
                    kind="document",
                    file_id=file_id,
                    title=title,
                    collection=collection,
                    rel_path=rel_path,
                    score=score,
                    snippet=snippet,
                    matched_terms=matched_terms,
                    chunk_id=cid,
                    page_start=page_start,
                    page_end=row["page_end"],
                    section_path=str(row["section_path"] or "") or None,
                    line_start=row["line_start"],
                    line_end=row["line_end"],
                    page_image_url=page_image_url,
                )
            )

        hits.sort(key=lambda h: (-h.score, h.file_id, h.chunk_id or 0))
        return hits, truncated

    def _get_indexed_active_file_ids_sync(
        self,
        collections: list[str] | None,
        file_ids: list[str] | None,
    ) -> set[str]:
        if file_ids is not None and not any(file_ids):
            return set()
        conn = self.store._connect()
        try:
            where = ["lifecycle_status = 'active'", "status = 'indexed'"]
            params: list[Any] = []
            scoped_cols = [c for c in (collections or []) if c]
            if scoped_cols:
                ph = ",".join("?" for _ in scoped_cols)
                where.append(f"collection IN ({ph})")
                params.extend(scoped_cols)
            scoped_fids = [f for f in (file_ids or []) if f]
            if scoped_fids:
                ph_f = ",".join("?" for _ in scoped_fids)
                where.append(f"id IN ({ph_f})")
                params.extend(scoped_fids)
            rows = conn.execute(
                f"SELECT id FROM vault_files WHERE {' AND '.join(where)}",
                tuple(params),
            ).fetchall()
            return {str(r["id"]) for r in rows}
        finally:
            conn.close()

    def _build_sheet_query(
        self,
        sheet: dict[str, Any],
        qa: _QueryAnalysis,
        *,
        fast_lower: bool = False,
    ) -> tuple[str, list[Any], list[str]] | None:
        user_cols = [str(c["sql_name"]) for c in (sheet.get("columns") or []) if c.get("sql_name")]
        if not user_cols:
            return None

        if qa.is_single_code_query:
            norm_terms = [qa.norm_query]
            sql_terms = [qa.raw_cf] if fast_lower else norm_terms
            sql_phrase = qa.raw_cf if fast_lower else qa.norm_query
        else:
            code_norm = [norm_unicode_for_fts(t) for t in qa.code_tokens]
            code_subparts = {sub for ct in code_norm for sub in _TOKEN_RE.findall(ct)}
            filtered_norm_terms = [t for t in qa.norm_terms if t not in code_subparts]
            norm_terms = list(dict.fromkeys([*code_norm, *filtered_norm_terms]))[:8]
            if not norm_terms:
                norm_terms = [qa.norm_query]
            if fast_lower:
                raw_terms_cf = list(
                    dict.fromkeys([t.casefold() for t in qa.code_tokens + qa.raw_terms if t])
                )[:8]
                sql_terms = raw_terms_cf or [qa.raw_cf]
                sql_phrase = qa.raw_cf
            else:
                sql_terms = norm_terms
                sql_phrase = qa.norm_query

        quoted_tbl = _quote_ident(str(sheet["table_name"]))
        col_exprs = ", ".join(
            f"COALESCE(CAST({_quote_ident(c)} AS VARCHAR), '')" for c in user_cols
        )
        if fast_lower:
            cells_expr = f"LOWER(CONCAT_WS(' ', {col_exprs}))"
            pctx_expr = "LOWER(COALESCE(CAST(parent_context AS VARCHAR), ''))"
        else:
            cells_expr = (
                "REPLACE(REPLACE(LOWER(strip_accents("
                f"CONCAT_WS(' ', {col_exprs})"
                ")), 'đ', 'd'), 'Đ', 'd')"
            )
            pctx_expr = (
                "REPLACE(REPLACE(LOWER(strip_accents("
                "COALESCE(CAST(parent_context AS VARCHAR), '')"
                ")), 'đ', 'd'), 'Đ', 'd')"
            )

        where_parts = " OR ".join(
            "CONTAINS(CONCAT_WS(' ', _cells_norm, _pctx_norm), ?)" for _ in sql_terms
        )
        term_cell_scores = " + ".join(
            "CASE WHEN CONTAINS(_cells_norm, ?) THEN 10 ELSE 0 END" for _ in sql_terms
        )
        term_pctx_scores = " + ".join(
            "CASE WHEN CONTAINS(_pctx_norm, ?) THEN 3 ELSE 0 END" for _ in sql_terms
        )
        sql = (
            f"WITH normed AS ("
            f"SELECT *, {cells_expr} AS _cells_norm, {pctx_expr} AS _pctx_norm "
            f"FROM {quoted_tbl}"
            f") "
            f"SELECT * EXCLUDE (_cells_norm, _pctx_norm) FROM normed "
            f"WHERE ({where_parts}) "
            f"ORDER BY ("
            f"CASE WHEN CONTAINS(_cells_norm, ?) THEN 100 ELSE 0 END + "
            f"CASE WHEN CONTAINS(_pctx_norm, ?) THEN 30 ELSE 0 END + "
            f"{term_cell_scores} + "
            f"{term_pctx_scores}"
            f") DESC, row_index ASC LIMIT ?"
        )
        params: list[Any] = [
            *sql_terms,
            sql_phrase,
            sql_phrase,
            *sql_terms,
            *sql_terms,
            self.per_sheet_cap,
        ]
        return sql, params, norm_terms

    async def _search_one_sheet(
        self,
        sheet: dict[str, Any],
        qa: _QueryAnalysis,
    ) -> list[LocalSearchHit]:
        built = self._build_sheet_query(sheet, qa)
        if built is None:
            return []
        sql, params, search_terms = built
        qres = await self.tabular_store.query_readonly_params(
            sql, params, max_rows=self.per_sheet_cap
        )
        return self._parse_sheet_rows(sheet, qa, qres, search_terms)

    def _parse_sheet_rows(
        self,
        sheet: dict[str, Any],
        qa: _QueryAnalysis,
        qres: TabularQueryResult,
        search_terms: list[str],
    ) -> list[LocalSearchHit]:
        user_cols = [str(c["sql_name"]) for c in (sheet.get("columns") or []) if c.get("sql_name")]
        if not qres.rows:
            return []

        header_map = build_header_labels(sheet)
        needles = _needles_for_highlight(qa)
        hits: list[LocalSearchHit] = []

        for row in qres.rows:
            ridx_raw = row.get("row_index")
            row_index = int(ridx_raw) if ridx_raw is not None else 1
            parent_ctx = str(row.get("parent_context") or "").strip()

            cell_entries: list[tuple[int, str, str, bool]] = []
            matched_term_set: list[str] = []
            seen_terms_cf: set[str] = set()
            direct_cell_matches = 0
            early_col_match = False
            exact_cell_phrase = False
            raw_cell_diacritic = False

            for idx, col_sql in enumerate(user_cols):
                raw_val = row.get(col_sql)
                val_str = "" if raw_val is None else str(raw_val).strip()
                if not val_str:
                    continue
                hdr = header_map.get(col_sql, col_sql)
                val_norm = norm_unicode_for_fts(val_str)
                val_cf = val_str.casefold()

                if qa.is_single_code_query:
                    col_matched = qa.norm_query in val_norm
                else:
                    col_matched = any(t in val_norm for t in search_terms) or (
                        len(qa.norm_query) >= 2 and qa.norm_query in val_norm
                    )

                if col_matched:
                    direct_cell_matches += 1
                    if idx < 2:
                        early_col_match = True
                    if len(qa.norm_query) >= 2 and qa.norm_query in val_norm:
                        exact_cell_phrase = True
                    if qa.has_diacritics and qa.raw_cf in val_cf:
                        raw_cell_diacritic = True
                    for s, e in _find_norm_spans(val_str, needles):
                        sub = val_str[s:e].strip()
                        if sub and sub.casefold() not in seen_terms_cf:
                            seen_terms_cf.add(sub.casefold())
                            matched_term_set.append(sub)

                cell_entries.append((idx, hdr, val_str, col_matched))

            pctx_norm = norm_unicode_for_fts(parent_ctx)
            pctx_matched = bool(
                parent_ctx
                and (
                    (qa.is_single_code_query and qa.norm_query in pctx_norm)
                    or (not qa.is_single_code_query and any(t in pctx_norm for t in search_terms))
                )
            )
            if pctx_matched:
                for s, e in _find_norm_spans(parent_ctx, needles):
                    sub = parent_ctx[s:e].strip()
                    if sub and sub.casefold() not in seen_terms_cf:
                        seen_terms_cf.add(sub.casefold())
                        matched_term_set.append(sub)

            if direct_cell_matches == 0 and not pctx_matched:
                continue

            # Prioritize up to 8 readable cells: first 3 non-empty ID cols + all matched cols
            if len(cell_entries) <= 8:
                selected_entries = cell_entries
            else:
                chosen_indices: set[int] = set()
                for entry in cell_entries[:3]:
                    chosen_indices.add(entry[0])
                for entry in cell_entries:
                    if entry[3]:
                        chosen_indices.add(entry[0])
                for entry in cell_entries:
                    if len(chosen_indices) >= 8:
                        break
                    chosen_indices.add(entry[0])
                selected_entries = [e for e in cell_entries if e[0] in chosen_indices][:8]

            row_cells = [
                SearchRowCell(header=hdr, value=val, matched=matched)
                for _, hdr, val, matched in selected_entries
            ]
            matched_columns = [hdr for _, hdr, _, matched in cell_entries if matched]

            # Build plain-text snippet prioritizing matched cells
            ordered_for_snippet = sorted(selected_entries, key=lambda e: (0 if e[3] else 1, e[0]))
            snippet_parts = [f"{hdr}: {val}" for _, hdr, val, _ in ordered_for_snippet]
            snippet = " · ".join(snippet_parts)
            if len(snippet) > 280:
                snippet = snippet[:277].rstrip() + "…"
            if not snippet and parent_ctx:
                snippet = parent_ctx[:280]

            all_cells_norm = " ".join(norm_unicode_for_fts(e[2]) for e in cell_entries)
            cell_term_cov = sum(1 for t in search_terms if t in all_cells_norm) / max(
                1, len(search_terms)
            )
            if direct_cell_matches > 0:
                raw_score = (
                    0.50
                    + 0.20 * cell_term_cov
                    + (0.16 if exact_cell_phrase else 0.0)
                    + (0.08 if raw_cell_diacritic else 0.0)
                    + (0.06 if early_col_match else 0.0)
                )
            else:
                pctx_cov = sum(1 for t in search_terms if t in pctx_norm) / max(
                    1, len(search_terms)
                )
                raw_score = 0.25 + 0.15 * pctx_cov + (0.08 if qa.norm_query in pctx_norm else 0.0)

            hits.append(
                LocalSearchHit(
                    hit_id=f"tab:{sheet['file_id']}:{sheet['sheet_name']}:{row_index}",
                    kind="tabular",
                    file_id=str(sheet["file_id"]),
                    title=str(sheet["title"]),
                    collection=str(sheet["collection"]),
                    rel_path=str(sheet["rel_path"]),
                    score=round(min(1.0, raw_score), 4),
                    snippet=snippet,
                    matched_terms=matched_term_set,
                    sheet_name=str(sheet["sheet_name"]),
                    row_index=row_index,
                    matched_columns=matched_columns,
                    row_cells=row_cells,
                    parent_context=parent_ctx or None,
                )
            )

        return hits

    async def _search_tabular(
        self,
        qa: _QueryAnalysis,
        *,
        collections: list[str] | None,
        file_ids: list[str] | None,
    ) -> list[LocalSearchHit]:
        if file_ids is not None and not any(file_ids):
            return []
        if not self.tabular_store.db_path.exists():
            return []
        active_fids = await asyncio.to_thread(
            self._get_indexed_active_file_ids_sync, collections, file_ids
        )
        if not active_fids:
            return []
        catalog = await self.store.list_tabular_catalog(collections=collections, file_ids=file_ids)
        active_catalog = [sh for sh in catalog if str(sh["file_id"]) in active_fids]
        if not active_catalog:
            return []

        existing_tables = await self.tabular_store.list_existing_tables()
        if not existing_tables:
            return []

        missing_tables = [
            str(sh["table_name"])
            for sh in active_catalog
            if str(sh["table_name"]) not in existing_tables
        ]
        if missing_tables:
            logger.warning(
                "Skipping {} tabular sheet(s) registered in SQLite but missing from DuckDB: {}",
                len(missing_tables),
                ", ".join(missing_tables[:8]),
            )

        async def _run_batch(*, fast_lower: bool) -> list[LocalSearchHit]:
            query_sheets: list[tuple[dict[str, Any], list[str]]] = []
            batch_queries: list[tuple[str, list[Any]]] = []
            for sh in active_catalog:
                if str(sh["table_name"]) not in existing_tables:
                    continue
                built = self._build_sheet_query(sh, qa, fast_lower=fast_lower)
                if built is not None:
                    sql, params, terms = built
                    query_sheets.append((sh, terms))
                    batch_queries.append((sql, params))
            if not batch_queries:
                return []
            batch_results = await self.tabular_store.query_readonly_batch(
                batch_queries, max_rows=self.per_sheet_cap
            )
            out: list[LocalSearchHit] = []
            for (sh, terms), qres in zip(query_sheets, batch_results, strict=True):
                if qres is not None:
                    out.extend(self._parse_sheet_rows(sh, qa, qres, terms))
            return out

        prefer_fast_lower = qa.has_diacritics or (
            qa.is_single_code_query and qa.raw_query.isascii()
        )
        merged = await _run_batch(fast_lower=prefer_fast_lower)
        if prefer_fast_lower and qa.has_diacritics and not merged:
            merged = await _run_batch(fast_lower=False)
        merged.sort(key=lambda h: (-h.score, h.file_id, h.sheet_name or "", h.row_index or 0))
        return merged

    @staticmethod
    def _diversify_by_file(hits: list[LocalSearchHit]) -> list[LocalSearchHit]:
        if len(hits) <= 1:
            return list(hits)
        by_file: dict[str, list[LocalSearchHit]] = defaultdict(list)
        for hit in hits:
            by_file[hit.file_id].append(hit)

        for file_hits in by_file.values():
            file_hits.sort(key=lambda h: (-h.score, h.hit_id))

        queues = sorted(
            by_file.values(),
            key=lambda q: (-q[0].score, q[0].file_id),
        )
        diversified: list[LocalSearchHit] = []
        idx = 0
        while True:
            added = False
            for q in queues:
                if idx < len(q):
                    diversified.append(q[idx])
                    added = True
            if not added:
                break
            idx += 1
        return diversified

    async def search(
        self,
        *,
        query: str,
        collections: list[str] | None = None,
        file_ids: list[str] | None = None,
        source_kind: Literal["all", "tabular", "document"] = "all",
        limit: int = 40,
        offset: int = 0,
        session_id: str | None = None,
        bypass_cache: bool = False,
    ) -> VaultSearchResponse:
        """Execute 0% AI search across SQLite FTS5 and DuckDB TabularStore with cache reuse."""
        t0 = time.perf_counter()
        qa = _analyze_query(query)

        cols_key = tuple(sorted({c for c in (collections or []) if c}))
        fids_key: tuple[str, ...] | None = (
            None if file_ids is None else tuple(sorted({f for f in file_ids if f}))
        )
        if fids_key is not None and len(fids_key) == 0:
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            return VaultSearchResponse(
                query=qa.raw_query,
                session_id=session_id,
                matched_terms=qa.raw_terms[:8] or [qa.raw_query],
                elapsed_ms=elapsed_ms,
                engine="local_fts_duckdb",
                counts=VaultSearchCounts(all=0, tabular=0, document=0),
                results=[],
            )

        need_doc = source_kind in ("all", "document")
        need_tab = source_kind in ("all", "tabular")
        vault_sig = await asyncio.to_thread(self._get_vault_fingerprint_sync)
        cache_key = (vault_sig, qa.raw_query, cols_key, fids_key)

        if bypass_cache:
            doc_hits: list[LocalSearchHit] | None = None
            tab_hits: list[LocalSearchHit] | None = None
            doc_truncated = False
        else:
            doc_hits, tab_hits, doc_truncated = self._lookup_cached_hits(
                cache_key, need_doc=need_doc, need_tab=need_tab
            )

        run_doc = need_doc and doc_hits is None
        run_tab = need_tab and tab_hits is None

        if run_doc and run_tab:
            doc_task = asyncio.to_thread(
                self._search_documents_sync,
                qa,
                collections=collections,
                file_ids=file_ids,
            )
            tab_task = self._search_tabular(
                qa,
                collections=collections,
                file_ids=file_ids,
            )
            (doc_hits, doc_truncated), tab_hits = await asyncio.gather(doc_task, tab_task)
        elif run_doc:
            doc_hits, doc_truncated = await asyncio.to_thread(
                self._search_documents_sync,
                qa,
                collections=collections,
                file_ids=file_ids,
            )
        elif run_tab:
            tab_hits = await self._search_tabular(
                qa,
                collections=collections,
                file_ids=file_ids,
            )

        if run_doc or run_tab or bypass_cache:
            self._store_cached_hits(
                cache_key,
                doc_hits=doc_hits if run_doc else None,
                tab_hits=tab_hits if run_tab else None,
                doc_truncated=doc_truncated,
                overwrite=bypass_cache,
            )

        doc_list = doc_hits if doc_hits is not None else []
        tab_list = tab_hits if tab_hits is not None else []

        counts = VaultSearchCounts(
            all=len(doc_list) + len(tab_list),
            tabular=len(tab_list),
            document=len(doc_list),
        )

        if source_kind == "tabular":
            ordered = tab_list
        elif source_kind == "document":
            ordered = doc_list
        else:
            ordered = self._diversify_by_file([*tab_list, *doc_list])

        sliced = ordered[offset : offset + limit]
        aggregated_terms: list[str] = []
        seen_cf: set[str] = set()
        for hit in sliced:
            for term in hit.matched_terms:
                cf = term.casefold()
                if cf not in seen_cf:
                    seen_cf.add(cf)
                    aggregated_terms.append(term)
                if len(aggregated_terms) >= 16:
                    break
            if len(aggregated_terms) >= 16:
                break
        if not aggregated_terms:
            aggregated_terms = qa.raw_terms[:8] or [qa.raw_query]

        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return VaultSearchResponse(
            query=qa.raw_query,
            session_id=session_id,
            matched_terms=aggregated_terms,
            elapsed_ms=elapsed_ms,
            engine="local_fts_duckdb",
            counts=counts,
            results=sliced,
        )
