"""Typed CitationRef parser and common turn-evidence resolver (M2).

Shared by Chốt 3 (`AnswerVerifier`) and the Citation Inspector API endpoint
(`POST /api/chat/resolve-citation`). Operates strictly on the current turn's
evidence list — never accesses Vault files or expands large page ranges.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from typing import Any, Literal

ResolutionState = Literal["resolved", "ambiguous", "invalid"]
LocationType = Literal["page", "line", "tabular", "chunk", "section", "file", "unknown"]

_BRACKET_CIT_RE = re.compile(r"\[([^\]\n]{3,160})\](?!\()")
_KNOWN_EXTS = (".pdf", ".md", ".txt", ".docx", ".xlsx", ".csv")
_PAGE_RE = re.compile(r"^(?:trang|page)\s*(\d+)(?:\s*[-–]\s*(\d+))?$", re.IGNORECASE)
_LINE_RE = re.compile(r"^(?:dòng|dong|line|row)\s*(\d+)(?:\s*[-–]\s*(\d+))?$", re.IGNORECASE)
_TABULAR_RE = re.compile(
    r"^sheet\s+(.+?)(?:\s*,\s*(?:dòng|dong|row|line)\s*(\d+)(?:\s*[-–]\s*(\d+))?)?$",
    re.IGNORECASE,
)
_CHUNK_RE = re.compile(r"^chunk\s*#?\s*(\d+)$", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class CitationRef:
    """Normalized structural representation of an inline citation label."""

    raw_label: str
    title: str | None
    loc_type: LocationType
    span_start: int | None = None
    span_end: int | None = None
    sheet_name: str | None = None
    chunk_id: int | None = None
    section_path: str | None = None
    is_valid_syntax: bool = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class CitationResolution:
    """Result of resolving a `CitationRef` strictly against turn evidence."""

    state: ResolutionState
    indices: list[int]
    primary_index: int | None
    evidence_refs: list[dict[str, Any]]
    parsed: CitationRef
    reason: str = ""


def _strip_brackets(label: str) -> str:
    clean = label.strip()
    if clean.startswith("[") and clean.endswith("]") and len(clean) >= 2:
        clean = clean[1:-1].strip()
    return clean


def _looks_like_citation_inner(inner: str) -> bool:
    if "|" in inner:
        return True
    low = inner.lower()
    if any(ext in low for ext in _KNOWN_EXTS):
        return True
    return bool(
        _PAGE_RE.match(inner)
        or _LINE_RE.match(inner)
        or _TABULAR_RE.match(inner)
        or _CHUNK_RE.match(inner)
    )


def extract_citation_candidates(answer: str) -> list[tuple[str, int, int]]:
    """Extract `(inner_label, start_char, end_char)` for citation-like brackets in `answer`."""
    candidates: list[tuple[str, int, int]] = []
    for match in _BRACKET_CIT_RE.finditer(answer):
        inner = match.group(1).strip()
        if _looks_like_citation_inner(inner):
            candidates.append((inner, match.start(), match.end()))
    return candidates


def _parse_location(
    loc_part: str,
) -> tuple[LocationType, int | None, int | None, str | None, int | None, str | None, bool]:
    loc = loc_part.strip()
    if not loc:
        return "unknown", None, None, None, None, None, False

    m_page = _PAGE_RE.match(loc)
    if m_page:
        start = int(m_page.group(1))
        end = int(m_page.group(2)) if m_page.group(2) is not None else start
        valid = 1 <= start <= end
        return "page", start, end, None, None, None, valid

    m_tab = _TABULAR_RE.match(loc)
    if m_tab:
        sheet = m_tab.group(1).strip()
        if m_tab.group(2) is not None:
            start = int(m_tab.group(2))
            end = int(m_tab.group(3)) if m_tab.group(3) is not None else start
            valid = bool(sheet) and 1 <= start <= end
            return "tabular", start, end, sheet, None, None, valid
        return "tabular", None, None, sheet, None, None, bool(sheet)

    m_line = _LINE_RE.match(loc)
    if m_line:
        start = int(m_line.group(1))
        end = int(m_line.group(2)) if m_line.group(2) is not None else start
        valid = 1 <= start <= end
        return "line", start, end, None, None, None, valid

    m_chunk = _CHUNK_RE.match(loc)
    if m_chunk:
        cid = int(m_chunk.group(1))
        return "chunk", None, None, None, cid, None, True

    return "section", None, None, None, None, loc, True


def parse_citation_ref(label: str) -> CitationRef:
    """Parse raw citation text (with or without outer brackets) into a typed `CitationRef`."""
    raw = _strip_brackets(label)
    if not raw:
        return CitationRef(raw_label="", title=None, loc_type="unknown", is_valid_syntax=False)

    if "|" in raw:
        title_part, loc_part = raw.split("|", 1)
        title = title_part.strip()
        if not title:
            return CitationRef(raw_label=raw, title=None, loc_type="unknown", is_valid_syntax=False)
        loc_type, s, e, sheet, cid, sec, valid = _parse_location(loc_part)
        return CitationRef(
            raw_label=raw,
            title=title,
            loc_type=loc_type,
            span_start=s,
            span_end=e,
            sheet_name=sheet,
            chunk_id=cid,
            section_path=sec,
            is_valid_syntax=valid,
        )

    loc_type, s, e, sheet, cid, sec, valid = _parse_location(raw)
    if loc_type in {"page", "line", "tabular", "chunk"}:
        return CitationRef(
            raw_label=raw,
            title=None,
            loc_type=loc_type,
            span_start=s,
            span_end=e,
            sheet_name=sheet,
            chunk_id=cid,
            section_path=None,
            is_valid_syntax=valid,
        )

    if any(ext in raw.lower() for ext in _KNOWN_EXTS):
        return CitationRef(
            raw_label=raw,
            title=raw,
            loc_type="file",
            is_valid_syntax=True,
        )

    return CitationRef(
        raw_label=raw,
        title=None,
        loc_type="unknown",
        section_path=sec,
        is_valid_syntax=False,
    )


def _file_identity(c: dict[str, Any]) -> str:
    fid = str(c.get("file_id") or "").strip()
    if fid:
        return f"id:{fid}"
    return f"title:{str(c.get('title') or '').strip().lower()}"


def _is_pdf_evidence(c: dict[str, Any]) -> bool:
    if str(c.get("source_type") or "") == "tabular":
        return False
    title = str(c.get("title") or "").strip().lower()
    rel_path = str(c.get("rel_path") or "").strip().lower()
    return title.endswith(".pdf") or rel_path.endswith(".pdf") or c.get("page_start") is not None


def _is_line_evidence(c: dict[str, Any]) -> bool:
    return str(c.get("source_type") or "") != "tabular" and c.get("line_start") is not None


def _merge_intervals(intervals: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Sort and merge overlapping or adjacent closed integer intervals `[a, b]` in O(K log K)."""
    if not intervals:
        return []
    ordered = sorted(intervals)
    merged: list[tuple[int, int]] = [ordered[0]]
    for start, end in ordered[1:]:
        prev_start, prev_end = merged[-1]
        if start <= prev_end + 1:
            merged[-1] = (prev_start, max(prev_end, end))
        else:
            merged.append((start, end))
    return merged


def _interval_contained(target: tuple[int, int], merged: list[tuple[int, int]]) -> bool:
    t_start, t_end = target
    return any(m_start <= t_start and t_end <= m_end for m_start, m_end in merged)


def _intervals_overlap(a: tuple[int, int], b: tuple[int, int]) -> bool:
    return a[0] <= b[1] and b[0] <= a[1]


def _resolve_interval_group(
    group: list[tuple[int, dict[str, Any]]],
    target: tuple[int, int],
    start_key: str,
    end_key: str,
) -> list[int]:
    intervals: list[tuple[int, int]] = []
    idx_intervals: list[tuple[int, tuple[int, int]]] = []
    for idx, cit in group:
        raw_s = cit.get(start_key)
        if raw_s is None:
            continue
        s = int(raw_s)
        raw_e = cit.get(end_key)
        e = int(raw_e) if raw_e is not None else s
        if e < s:
            e = s
        iv = (s, e)
        intervals.append(iv)
        idx_intervals.append((idx, iv))

    merged = _merge_intervals(intervals)
    if not _interval_contained(target, merged):
        return []
    return [idx for idx, iv in idx_intervals if _intervals_overlap(iv, target)]


def resolve_citation(label: str, citations: Sequence[dict[str, Any]]) -> CitationResolution:
    """Resolve a citation label strictly against the current turn's `citations` evidence."""
    ref = parse_citation_ref(label)
    if not citations:
        return CitationResolution(
            state="invalid",
            indices=[],
            primary_index=None,
            evidence_refs=[],
            parsed=ref,
            reason="Không có bằng chứng nào trong lượt hiện tại.",
        )

    if not ref.is_valid_syntax or ref.loc_type == "unknown":
        return CitationResolution(
            state="invalid",
            indices=[],
            primary_index=None,
            evidence_refs=[],
            parsed=ref,
            reason="Cú pháp hoặc dải trang/dòng của trích dẫn không hợp lệ.",
        )

    if ref.title is None:
        if ref.loc_type == "page" and ref.span_start is not None and ref.span_end is not None:
            target = (ref.span_start, ref.span_end)
            pdf_groups: dict[str, list[tuple[int, dict[str, Any]]]] = {}
            for idx, cit in enumerate(citations):
                if _is_pdf_evidence(cit):
                    pdf_groups.setdefault(_file_identity(cit), []).append((idx, cit))
            if not pdf_groups:
                return CitationResolution(
                    state="invalid",
                    indices=[],
                    primary_index=None,
                    evidence_refs=[],
                    parsed=ref,
                    reason="Bằng chứng lượt hiện tại không có tài liệu PDF.",
                )
            matched_indices: list[int] = []
            for grp in pdf_groups.values():
                matched_indices.extend(
                    _resolve_interval_group(grp, target, "page_start", "page_end")
                )
            matched_indices = sorted(set(matched_indices))
            if not matched_indices:
                return CitationResolution(
                    state="invalid",
                    indices=[],
                    primary_index=None,
                    evidence_refs=[],
                    parsed=ref,
                    reason="Trang hoặc dải trang không nằm trong bằng chứng lượt hiện tại.",
                )
            if len(pdf_groups) == 1:
                return CitationResolution(
                    state="resolved",
                    indices=matched_indices,
                    primary_index=matched_indices[0],
                    evidence_refs=[citations[i] for i in matched_indices],
                    parsed=ref,
                    reason="Khớp duy nhất một tài liệu PDF trong lượt hiện tại.",
                )
            return CitationResolution(
                state="ambiguous",
                indices=matched_indices,
                primary_index=None,
                evidence_refs=[citations[i] for i in matched_indices],
                parsed=ref,
                reason=(
                    f"Nhãn thiếu tên tài liệu trong khi lượt hiện tại có "
                    f"{len(pdf_groups)} tài liệu PDF."
                ),
            )

        if ref.loc_type == "line" and ref.span_start is not None and ref.span_end is not None:
            target = (ref.span_start, ref.span_end)
            line_groups: dict[str, list[tuple[int, dict[str, Any]]]] = {}
            for idx, cit in enumerate(citations):
                if _is_line_evidence(cit):
                    line_groups.setdefault(_file_identity(cit), []).append((idx, cit))
            if not line_groups:
                return CitationResolution(
                    state="invalid",
                    indices=[],
                    primary_index=None,
                    evidence_refs=[],
                    parsed=ref,
                    reason="Bằng chứng lượt hiện tại không có vị trí dòng văn bản.",
                )
            matched_indices = []
            for grp in line_groups.values():
                matched_indices.extend(
                    _resolve_interval_group(grp, target, "line_start", "line_end")
                )
            matched_indices = sorted(set(matched_indices))
            if not matched_indices:
                return CitationResolution(
                    state="invalid",
                    indices=[],
                    primary_index=None,
                    evidence_refs=[],
                    parsed=ref,
                    reason="Dải dòng không nằm trong bằng chứng lượt hiện tại.",
                )
            if len(line_groups) == 1:
                return CitationResolution(
                    state="resolved",
                    indices=matched_indices,
                    primary_index=matched_indices[0],
                    evidence_refs=[citations[i] for i in matched_indices],
                    parsed=ref,
                    reason="Khớp duy nhất một tài liệu văn bản trong lượt hiện tại.",
                )
            return CitationResolution(
                state="ambiguous",
                indices=matched_indices,
                primary_index=None,
                evidence_refs=[citations[i] for i in matched_indices],
                parsed=ref,
                reason=(
                    f"Nhãn thiếu tên tài liệu trong khi lượt hiện tại có "
                    f"{len(line_groups)} tài liệu văn bản."
                ),
            )

        return CitationResolution(
            state="invalid",
            indices=[],
            primary_index=None,
            evidence_refs=[],
            parsed=ref,
            reason="Trích dẫn thiếu tên tài liệu.",
        )

    # Title-qualified citation
    target_title = ref.title.strip().lower()
    file_groups: dict[str, list[tuple[int, dict[str, Any]]]] = {}
    for idx, cit in enumerate(citations):
        if str(cit.get("title") or "").strip().lower() == target_title:
            file_groups.setdefault(_file_identity(cit), []).append((idx, cit))

    if not file_groups:
        return CitationResolution(
            state="invalid",
            indices=[],
            primary_index=None,
            evidence_refs=[],
            parsed=ref,
            reason=f"Tài liệu '{ref.title}' không có trong bằng chứng lượt hiện tại.",
        )

    matched_file_groups: list[list[int]] = []
    for grp in file_groups.values():
        hits: list[int] = []
        if ref.loc_type == "page" and ref.span_start is not None and ref.span_end is not None:
            hits = _resolve_interval_group(
                grp, (ref.span_start, ref.span_end), "page_start", "page_end"
            )
        elif ref.loc_type == "line" and ref.span_start is not None and ref.span_end is not None:
            hits = _resolve_interval_group(
                grp, (ref.span_start, ref.span_end), "line_start", "line_end"
            )
        elif ref.loc_type == "tabular":
            sheet_low = (ref.sheet_name or "").strip().lower()

            def _cit_sheet(cit: dict[str, Any]) -> str:
                direct = str(cit.get("sheet_name") or "").strip().lower()
                if direct:
                    return direct
                parsed_lbl = parse_citation_ref(str(cit.get("label") or ""))
                return (parsed_lbl.sheet_name or "").strip().lower()

            tab_grp = [
                (idx, cit) for idx, cit in grp if not sheet_low or _cit_sheet(cit) == sheet_low
            ]
            if ref.span_start is not None and ref.span_end is not None:
                hits = _resolve_interval_group(
                    tab_grp, (ref.span_start, ref.span_end), "row_index", "row_index"
                )
            else:
                hits = [idx for idx, _ in tab_grp]
        elif ref.loc_type == "chunk" and ref.chunk_id is not None:
            hits = [idx for idx, cit in grp if cit.get("chunk_id") == ref.chunk_id]
        elif ref.loc_type == "section":
            sec_low = (ref.section_path or "").strip().lower()
            raw_low = ref.raw_label.lower()
            hits = [
                idx
                for idx, cit in grp
                if str(cit.get("label") or "").strip().lower() == raw_low
                or (sec_low and str(cit.get("section_path") or "").strip().lower() == sec_low)
            ]
        elif ref.loc_type == "file":
            hits = [idx for idx, _ in grp]

        if hits:
            matched_file_groups.append(hits)

    if not matched_file_groups:
        return CitationResolution(
            state="invalid",
            indices=[],
            primary_index=None,
            evidence_refs=[],
            parsed=ref,
            reason="Vị trí trích dẫn không nằm trong bằng chứng lượt hiện tại.",
        )

    all_indices = sorted({i for grp_hits in matched_file_groups for i in grp_hits})
    if len(matched_file_groups) > 1:
        return CitationResolution(
            state="ambiguous",
            indices=all_indices,
            primary_index=None,
            evidence_refs=[citations[i] for i in all_indices],
            parsed=ref,
            reason="Trích dẫn khớp nhiều nguồn khác nhau cùng tên trong lượt hiện tại.",
        )

    return CitationResolution(
        state="resolved",
        indices=all_indices,
        primary_index=all_indices[0],
        evidence_refs=[citations[i] for i in all_indices],
        parsed=ref,
        reason="Khớp chính xác với bằng chứng lượt hiện tại.",
    )
