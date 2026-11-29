"""Generic structural CitationRef parser and turn-evidence resolver (M2 + ADR-05).

Zero language-specific or business-domain regexes: structural roles (`page`, `line`,
`tabular`, `chunk`, `section`) are inferred directly from the current turn's emitted
`citations` evidence (structured fields paired with emitted `label` syntax).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from typing import Any, Literal

ResolutionState = Literal["resolved", "ambiguous", "invalid"]
LocationType = Literal[
    "page",
    "line",
    "tabular",
    "chunk",
    "section",
    "file",
    "span",
    "container_span",
    "unknown",
]

_KNOWN_EXTS = (".pdf", ".md", ".txt", ".docx", ".xlsx", ".csv")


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
    loc_prefix: str | None = None
    container_prefix: str | None = None
    has_hash: bool = False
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


@dataclass(frozen=True, slots=True)
class _EvidenceAuthority:
    """Structural location grammar learned strictly from the turn's emitted evidence."""

    global_span_kinds: dict[str, set[str]]
    per_file_span_kinds: dict[str, dict[str, set[str]]]
    per_file_tabular_pairs: dict[str, set[tuple[str, str]]]
    per_file_containers: dict[str, set[str]]
    known_titles: set[str]
    labeled_files: set[str]
    labeled_titles: set[str]
    unlabeled_file_kinds: dict[str, set[str]]
    unlabeled_title_kinds: dict[str, set[str]]
    unlabeled_global_kinds: set[str]


def _safe_str(val: Any) -> str:
    return val.strip() if isinstance(val, str) else ""


def _is_ascii_digits(text: str) -> bool:
    return bool(text) and all("0" <= ch <= "9" for ch in text)


def _coerce_int(val: Any) -> int | None:
    if val is None or isinstance(val, (bool, float)):
        return None
    if isinstance(val, int):
        return val
    if isinstance(val, str):
        clean = val.strip()
        digits = clean[1:] if clean.startswith("-") else clean
        if _is_ascii_digits(digits):
            return int(clean)
    return None


def _coerce_positive_int(val: Any) -> int | None:
    parsed = _coerce_int(val)
    return parsed if parsed is not None and parsed >= 1 else None


def _norm_prefix(prefix: str) -> str:
    return prefix.strip().rstrip("#").strip().casefold()


def _strip_brackets(label: str) -> str:
    clean = label.strip()
    if clean.startswith("[") and clean.endswith("]") and len(clean) >= 2:
        clean = clean[1:-1].strip()
    return clean


def _parse_container_part(left: str) -> tuple[str, str]:
    parts = left.strip().split(None, 1)
    if len(parts) == 2:
        return parts[0].strip().casefold(), parts[1].strip()
    return "", left.strip()


def _read_trailing_digits(s: str, end_pos: int) -> tuple[int, str]:
    """Return `(start_index, digits)` for trailing ASCII digits ending cleanly at `end_pos`."""
    idx = end_pos - 1
    while idx >= 0 and "0" <= s[idx] <= "9":
        idx -= 1
    start = idx + 1
    return start, s[start:end_pos]


def _parse_span_part(text: str) -> tuple[str, bool, int, int, bool] | None:
    s = text.strip()
    if not s:
        return None
    n2_start, end_digits = _read_trailing_digits(s, len(s))
    if not end_digits:
        return None

    prefix_limit = n2_start
    start_digits = end_digits
    has_range = False

    ws_pos = n2_start - 1
    while ws_pos >= 0 and s[ws_pos].isspace():
        ws_pos -= 1
    if ws_pos >= 0 and s[ws_pos] in ("-", "–"):
        before_dash = ws_pos - 1
        while before_dash >= 0 and s[before_dash].isspace():
            before_dash -= 1
        n1_start, first_digits = _read_trailing_digits(s, before_dash + 1)
        if first_digits:
            start_digits = first_digits
            prefix_limit = n1_start
            has_range = True

    raw_prefix = s[:prefix_limit]
    if not raw_prefix or any(ch in raw_prefix for ch in (",", "[", "]", "|")):
        return None
    if any(ch.isdigit() for ch in raw_prefix):
        return None

    stripped_prefix = raw_prefix.rstrip()
    has_hash = stripped_prefix.endswith("#")
    prefix = _norm_prefix(stripped_prefix)
    if not prefix:
        return None

    start = int(start_digits)
    end = int(end_digits) if has_range else start
    valid = start <= end and (start >= 1 or (has_hash and start >= 0))
    return prefix, has_hash, start, end, valid


def _parse_location_structure(
    loc_part: str,
) -> tuple[
    LocationType, int | None, int | None, str | None, str | None, str | None, str | None, bool, bool
]:
    loc = loc_part.strip()
    if not loc:
        return "unknown", None, None, None, None, None, None, False, False

    if "," in loc:
        left, right = loc.rsplit(",", 1)
        span_parsed = _parse_span_part(right)
        if span_parsed is not None:
            s_prefix, has_hash, start, end, valid = span_parsed
            c_prefix, c_name = _parse_container_part(left)
            if not c_name:
                return "unknown", None, None, None, None, None, None, False, False
            return (
                "container_span",
                start,
                end,
                c_name,
                None,
                s_prefix,
                c_prefix,
                has_hash,
                valid,
            )

    span_parsed = _parse_span_part(loc)
    if span_parsed is not None:
        s_prefix, has_hash, start, end, valid = span_parsed
        return "span", start, end, None, None, s_prefix, None, has_hash, valid

    return "section", None, None, None, loc, None, None, False, True


def _file_identity(c: dict[str, Any]) -> str:
    fid = _safe_str(c.get("file_id"))
    if fid:
        return f"id:{fid}"
    return f"title:{_safe_str(c.get('title')).casefold()}"


def _is_pdf_evidence(c: dict[str, Any]) -> bool:
    if _safe_str(c.get("source_type")) == "tabular":
        return False
    title = _safe_str(c.get("title")).lower()
    if not title and not _safe_str(c.get("file_id")):
        return False
    rel_path = _safe_str(c.get("rel_path")).lower()
    return (
        title.endswith(".pdf")
        or rel_path.endswith(".pdf")
        or _coerce_positive_int(c.get("page_start")) is not None
    )


def _is_line_evidence(c: dict[str, Any]) -> bool:
    if _safe_str(c.get("source_type")) == "tabular":
        return False
    if not _safe_str(c.get("title")) and not _safe_str(c.get("file_id")):
        return False
    return _coerce_positive_int(c.get("line_start")) is not None


def _evidence_struct_kind(c: dict[str, Any]) -> str:
    if (
        _safe_str(c.get("source_type")) == "tabular"
        or _safe_str(c.get("sheet_name"))
        or _coerce_positive_int(c.get("row_index")) is not None
    ):
        return "tabular"
    if _coerce_positive_int(c.get("page_start")) is not None:
        return "page"
    if _coerce_positive_int(c.get("line_start")) is not None:
        return "line"
    if _coerce_int(c.get("chunk_id")) is not None and not _safe_str(c.get("section_path")):
        return "chunk"
    return "section"


def _build_evidence_authority(citations: Sequence[dict[str, Any]]) -> _EvidenceAuthority:
    global_span_kinds: dict[str, set[str]] = {}
    per_file_span_kinds: dict[str, dict[str, set[str]]] = {}
    per_file_tabular_pairs: dict[str, set[tuple[str, str]]] = {}
    per_file_containers: dict[str, set[str]] = {}
    known_titles: set[str] = set()
    labeled_files: set[str] = set()
    labeled_titles: set[str] = set()
    unlabeled_file_kinds: dict[str, set[str]] = {}
    unlabeled_title_kinds: dict[str, set[str]] = {}
    unlabeled_global_kinds: set[str] = set()

    for cit in citations:
        if not isinstance(cit, dict):
            continue
        title = _safe_str(cit.get("title"))
        fid = _safe_str(cit.get("file_id"))
        if not title and not fid:
            continue
        title_low = title.casefold()
        if title_low:
            known_titles.add(title_low)
        f_key = _file_identity(cit)
        ev_kind = _evidence_struct_kind(cit)

        raw_ev_label = _safe_str(cit.get("label"))
        if not raw_ev_label:
            if ev_kind in {"page", "line", "chunk", "tabular"}:
                unlabeled_file_kinds.setdefault(f_key, set()).add(ev_kind)
                if title_low:
                    unlabeled_title_kinds.setdefault(title_low, set()).add(ev_kind)
                if ev_kind in {"page", "line"}:
                    unlabeled_global_kinds.add(ev_kind)
            continue
        ev_loc = raw_ev_label.split("|", 1)[1].strip() if "|" in raw_ev_label else raw_ev_label
        if not ev_loc:
            continue

        loc_type, _, _, c_name, _, s_prefix, c_prefix, _, valid = _parse_location_structure(ev_loc)
        if not valid:
            continue

        labeled_files.add(f_key)
        if title_low:
            labeled_titles.add(title_low)

        if ev_kind == "tabular":
            if loc_type == "container_span" and s_prefix is not None:
                cp = c_prefix or ""
                per_file_tabular_pairs.setdefault(f_key, set()).add((cp, s_prefix))
                if cp:
                    per_file_containers.setdefault(f_key, set()).add(cp)
            elif loc_type == "section" and c_name is None:
                cp, cname = _parse_container_part(ev_loc)
                if cp and cname:
                    per_file_containers.setdefault(f_key, set()).add(cp)
        elif ev_kind in {"page", "line", "chunk"} and loc_type == "span" and s_prefix is not None:
            section_path = _safe_str(cit.get("section_path"))
            if section_path and ev_loc.casefold() == section_path.casefold():
                continue
            global_span_kinds.setdefault(s_prefix, set()).add(ev_kind)
            per_file_span_kinds.setdefault(f_key, {}).setdefault(s_prefix, set()).add(ev_kind)

    return _EvidenceAuthority(
        global_span_kinds=global_span_kinds,
        per_file_span_kinds=per_file_span_kinds,
        per_file_tabular_pairs=per_file_tabular_pairs,
        per_file_containers=per_file_containers,
        known_titles=known_titles,
        labeled_files=labeled_files,
        labeled_titles=labeled_titles,
        unlabeled_file_kinds=unlabeled_file_kinds,
        unlabeled_title_kinds=unlabeled_title_kinds,
        unlabeled_global_kinds=unlabeled_global_kinds,
    )


def _unlabeled_titleless_kinds(ref: CitationRef, authority: _EvidenceAuthority) -> set[str]:
    """Return unique span kind only when turn evidence omits labels entirely."""
    if not authority.global_span_kinds and not ref.has_hash:
        if len(authority.unlabeled_global_kinds) == 1:
            return authority.unlabeled_global_kinds
    return set()


def _refine_with_authority(ref: CitationRef, authority: _EvidenceAuthority) -> CitationRef:
    if not ref.is_valid_syntax:
        return ref
    if ref.loc_type == "container_span":
        return CitationRef(
            raw_label=ref.raw_label,
            title=ref.title,
            loc_type="tabular",
            span_start=ref.span_start,
            span_end=ref.span_end,
            sheet_name=ref.sheet_name,
            chunk_id=ref.chunk_id,
            section_path=ref.section_path,
            loc_prefix=ref.loc_prefix,
            container_prefix=ref.container_prefix,
            has_hash=ref.has_hash,
            is_valid_syntax=ref.is_valid_syntax,
        )
    if ref.loc_type == "span" and ref.loc_prefix:
        kinds = authority.global_span_kinds.get(ref.loc_prefix)
        if not kinds:
            if ref.title:
                t_low = ref.title.strip().casefold()
                if t_low not in authority.labeled_titles:
                    tk = authority.unlabeled_title_kinds.get(t_low, set())
                    if len(tk) == 1:
                        kinds = tk
            else:
                kinds = _unlabeled_titleless_kinds(ref, authority)
        if kinds and len(kinds) == 1:
            resolved_kind = next(iter(kinds))
            if resolved_kind in {"page", "line", "chunk"}:
                cid = ref.span_start if resolved_kind == "chunk" else None
                return CitationRef(
                    raw_label=ref.raw_label,
                    title=ref.title,
                    loc_type=resolved_kind,  # type: ignore[arg-type]
                    span_start=ref.span_start,
                    span_end=ref.span_end,
                    sheet_name=ref.sheet_name,
                    chunk_id=cid,
                    section_path=ref.section_path,
                    loc_prefix=ref.loc_prefix,
                    container_prefix=ref.container_prefix,
                    has_hash=ref.has_hash,
                    is_valid_syntax=ref.is_valid_syntax,
                )
    return ref


def parse_citation_ref(
    label: str,
    *,
    citations: Sequence[dict[str, Any]] | None = None,
) -> CitationRef:
    """Parse raw citation text into a structural `CitationRef` refined by `citations`."""
    raw = _strip_brackets(label)
    if not raw:
        return CitationRef(raw_label="", title=None, loc_type="unknown", is_valid_syntax=False)

    if "|" in raw:
        title_part, loc_part = raw.split("|", 1)
        title = title_part.strip()
        if not title:
            return CitationRef(raw_label=raw, title=None, loc_type="unknown", is_valid_syntax=False)
        loc_type, s, e, sheet, sec, s_prefix, c_prefix, has_hash, valid = _parse_location_structure(
            loc_part
        )
        parsed = CitationRef(
            raw_label=raw,
            title=title,
            loc_type=loc_type,
            span_start=s,
            span_end=e,
            sheet_name=sheet,
            section_path=sec,
            loc_prefix=s_prefix,
            container_prefix=c_prefix,
            has_hash=has_hash,
            is_valid_syntax=valid,
        )
    else:
        loc_type, s, e, sheet, sec, s_prefix, c_prefix, has_hash, valid = _parse_location_structure(
            raw
        )
        if loc_type in {"span", "container_span"}:
            parsed = CitationRef(
                raw_label=raw,
                title=None,
                loc_type=loc_type,
                span_start=s,
                span_end=e,
                sheet_name=sheet,
                section_path=None,
                loc_prefix=s_prefix,
                container_prefix=c_prefix,
                has_hash=has_hash,
                is_valid_syntax=valid,
            )
        elif any(ext in raw.lower() for ext in _KNOWN_EXTS):
            parsed = CitationRef(
                raw_label=raw,
                title=raw,
                loc_type="file",
                is_valid_syntax=True,
            )
        else:
            parsed = CitationRef(
                raw_label=raw,
                title=None,
                loc_type="unknown",
                section_path=sec,
                is_valid_syntax=False,
            )

    if citations is not None:
        authority = _build_evidence_authority(citations)
        return _refine_with_authority(parsed, authority)
    return parsed


def _iter_bracket_spans(text: str) -> list[tuple[str, int, int]]:
    """Find `[inner]` spans (3..160 chars, single-line, not Markdown links `](`)."""
    results: list[tuple[str, int, int]] = []
    pos = 0
    length = len(text)
    while pos < length:
        start = text.find("[", pos)
        if start < 0:
            break
        end = text.find("]", start + 1)
        if end < 0:
            break
        inner = text[start + 1 : end]
        if "\n" in inner or len(inner) < 3 or len(inner) > 160:
            pos = start + 1
            continue
        if end + 1 < length and text[end + 1] == "(":
            pos = start + 1
            continue
        results.append((inner, start, end + 1))
        pos = end + 1
    return results


def extract_citation_candidates(
    answer: str,
    citations: Sequence[dict[str, Any]] | None = None,
) -> list[tuple[str, int, int]]:
    """Extract `(inner_label, start_char, end_char)` for citation-like brackets in `answer`."""
    authority = _build_evidence_authority(citations) if citations is not None else None
    candidates: list[tuple[str, int, int]] = []
    for raw_inner, span_start, span_end in _iter_bracket_spans(answer):
        inner = raw_inner.strip()
        if not inner:
            continue
        if "|" in inner or any(ext in inner.lower() for ext in _KNOWN_EXTS):
            candidates.append((inner, span_start, span_end))
            continue
        if authority is not None:
            if inner.casefold() in authority.known_titles:
                candidates.append((inner, span_start, span_end))
                continue
            span_parsed = _parse_span_part(inner)
            if span_parsed is not None and span_parsed[0] in authority.global_span_kinds:
                candidates.append((inner, span_start, span_end))
    return candidates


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
        s = _coerce_positive_int(cit.get(start_key))
        if s is None:
            continue
        raw_e = cit.get(end_key)
        if raw_e is None:
            e = s
        else:
            e_parsed = _coerce_positive_int(raw_e)
            if e_parsed is None:
                continue
            e = e_parsed
        if e < s:
            e = s
        iv = (s, e)
        intervals.append(iv)
        idx_intervals.append((idx, iv))

    merged = _merge_intervals(intervals)
    if not _interval_contained(target, merged):
        return []
    return [idx for idx, iv in idx_intervals if _intervals_overlap(iv, target)]


def _invalid_resolution(ref: CitationRef, reason: str) -> CitationResolution:
    return CitationResolution(
        state="invalid",
        indices=[],
        primary_index=None,
        evidence_refs=[],
        parsed=ref,
        reason=reason,
    )


def _resolve_titleless_interval(
    *,
    ref: CitationRef,
    citations: Sequence[dict[str, Any]],
    predicate: Callable[[dict[str, Any]], bool],
    start_key: str,
    end_key: str,
    kind_label: str,
    no_source_reason: str,
    missing_span_reason: str,
) -> CitationResolution:
    assert ref.span_start is not None and ref.span_end is not None
    target = (ref.span_start, ref.span_end)
    groups: dict[str, list[tuple[int, dict[str, Any]]]] = {}
    for idx, cit in enumerate(citations):
        if isinstance(cit, dict) and predicate(cit):
            groups.setdefault(_file_identity(cit), []).append((idx, cit))
    if not groups:
        return _invalid_resolution(ref, no_source_reason)
    matched_indices: list[int] = []
    for grp in groups.values():
        matched_indices.extend(_resolve_interval_group(grp, target, start_key, end_key))
    matched_indices = sorted(set(matched_indices))
    if not matched_indices:
        return _invalid_resolution(ref, missing_span_reason)
    if len(groups) == 1:
        return CitationResolution(
            state="resolved",
            indices=matched_indices,
            primary_index=matched_indices[0],
            evidence_refs=[citations[i] for i in matched_indices],
            parsed=ref,
            reason=f"Khớp duy nhất một tài liệu {kind_label} trong lượt hiện tại.",
        )
    return CitationResolution(
        state="ambiguous",
        indices=matched_indices,
        primary_index=None,
        evidence_refs=[citations[i] for i in matched_indices],
        parsed=ref,
        reason=(
            f"Nhãn thiếu tên tài liệu trong khi lượt hiện tại có "
            f"{len(groups)} tài liệu {kind_label}."
        ),
    )


def _cit_sheet_name(cit: dict[str, Any]) -> str:
    direct = _safe_str(cit.get("sheet_name")).casefold()
    if direct:
        return direct
    raw_lbl = _safe_str(cit.get("label"))
    if "|" in raw_lbl:
        ev_loc = raw_lbl.split("|", 1)[1].strip()
        _, _, _, c_name, _, _, _, _, _ = _parse_location_structure(ev_loc)
        if c_name:
            return c_name.casefold()
    return ""


def _resolve_file_group(
    *,
    f_key: str,
    grp: list[tuple[int, dict[str, Any]]],
    ref: CitationRef,
    authority: _EvidenceAuthority,
) -> list[int]:
    if ref.loc_type == "file":
        return [idx for idx, _ in grp]

    if ref.loc_type in {"container_span", "tabular"}:
        if ref.span_start is None or ref.span_end is None or ref.span_start < 1:
            return []
        pair = (ref.container_prefix or "", ref.loc_prefix or "")
        allowed_pairs = authority.per_file_tabular_pairs.get(f_key, set())
        unlabeled_tabular = (
            f_key not in authority.labeled_files
            and "tabular" in authority.unlabeled_file_kinds.get(f_key, set())
        )
        if pair not in allowed_pairs and not unlabeled_tabular:
            return []
        sheet_low = (ref.sheet_name or "").strip().casefold()
        tab_grp = [
            (idx, cit) for idx, cit in grp if not sheet_low or _cit_sheet_name(cit) == sheet_low
        ]
        return _resolve_interval_group(
            tab_grp, (ref.span_start, ref.span_end), "row_index", "row_index"
        )

    if ref.loc_type in {"span", "page", "line", "chunk"}:
        if ref.span_start is None or ref.span_end is None or not ref.loc_prefix:
            return []
        kinds = authority.per_file_span_kinds.get(f_key, {}).get(ref.loc_prefix, set())
        if not kinds and f_key not in authority.labeled_files:
            uf_kinds = authority.unlabeled_file_kinds.get(f_key, set())
            if len(uf_kinds) == 1:
                kinds = uf_kinds
        if "page" in kinds and ref.span_start >= 1:
            return _resolve_interval_group(
                grp, (ref.span_start, ref.span_end), "page_start", "page_end"
            )
        if "line" in kinds and ref.span_start >= 1:
            return _resolve_interval_group(
                grp, (ref.span_start, ref.span_end), "line_start", "line_end"
            )
        if "chunk" in kinds and ref.span_start == ref.span_end:
            return [idx for idx, cit in grp if _coerce_int(cit.get("chunk_id")) == ref.span_start]

        # Non-matching span prefix may only match an explicit verbatim section/label
        loc_part = ref.raw_label.split("|", 1)[1].strip().casefold() if "|" in ref.raw_label else ""
        raw_low = ref.raw_label.casefold()
        return [
            idx
            for idx, cit in grp
            if _safe_str(cit.get("label")).casefold() == raw_low
            or (loc_part and _safe_str(cit.get("section_path")).casefold() == loc_part)
        ]

    if ref.loc_type == "section":
        sec_low = (ref.section_path or "").strip().casefold()
        raw_low = ref.raw_label.casefold()
        hits = [
            idx
            for idx, cit in grp
            if _safe_str(cit.get("label")).casefold() == raw_low
            or (sec_low and _safe_str(cit.get("section_path")).casefold() == sec_low)
        ]
        if hits:
            return hits
        # Container-only tabular reference (e.g. [file.xlsx | Sheet BT2026])
        if ref.section_path:
            c_prefix, c_name = _parse_container_part(ref.section_path)
            if c_prefix and c_name and c_prefix in authority.per_file_containers.get(f_key, set()):
                c_low = c_name.casefold()
                return [idx for idx, cit in grp if _cit_sheet_name(cit) == c_low]
        return []

    return []


def resolve_citation(label: str, citations: Sequence[dict[str, Any]]) -> CitationResolution:
    """Resolve a citation label strictly against the current turn's `citations` evidence."""
    if not isinstance(label, str):
        return _invalid_resolution(
            CitationRef(raw_label="", title=None, loc_type="unknown", is_valid_syntax=False),
            "Nhãn trích dẫn không hợp lệ.",
        )

    authority = _build_evidence_authority(citations)
    raw_ref = parse_citation_ref(label)
    ref = _refine_with_authority(raw_ref, authority)

    if not citations:
        return _invalid_resolution(ref, "Không có bằng chứng nào trong lượt hiện tại.")

    if not ref.is_valid_syntax or ref.loc_type == "unknown":
        return _invalid_resolution(ref, "Cú pháp hoặc dải vị trí trích dẫn không hợp lệ.")

    if ref.title is None:
        if ref.loc_prefix and ref.span_start is not None and ref.span_end is not None:
            kinds = authority.global_span_kinds.get(ref.loc_prefix, set())
            if not kinds:
                kinds = _unlabeled_titleless_kinds(ref, authority)
            if not kinds:
                return _invalid_resolution(
                    ref, "Nhãn trích dẫn không khớp định dạng bằng chứng lượt hiện tại."
                )
            if kinds == {"page"} and ref.span_start >= 1:
                return _resolve_titleless_interval(
                    ref=ref,
                    citations=citations,
                    predicate=_is_pdf_evidence,
                    start_key="page_start",
                    end_key="page_end",
                    kind_label="PDF",
                    no_source_reason="Bằng chứng lượt hiện tại không có tài liệu PDF.",
                    missing_span_reason=(
                        "Vị trí hoặc dải vị trí không nằm trong bằng chứng lượt hiện tại."
                    ),
                )
            if kinds == {"line"} and ref.span_start >= 1:
                return _resolve_titleless_interval(
                    ref=ref,
                    citations=citations,
                    predicate=_is_line_evidence,
                    start_key="line_start",
                    end_key="line_end",
                    kind_label="văn bản",
                    no_source_reason="Bằng chứng lượt hiện tại không có vị trí dòng văn bản.",
                    missing_span_reason="Dải dòng không nằm trong bằng chứng lượt hiện tại.",
                )
        return _invalid_resolution(ref, "Trích dẫn thiếu tên tài liệu.")

    target_title = ref.title.strip().casefold()
    file_groups: dict[str, list[tuple[int, dict[str, Any]]]] = {}
    for idx, cit in enumerate(citations):
        if isinstance(cit, dict) and _safe_str(cit.get("title")).casefold() == target_title:
            file_groups.setdefault(_file_identity(cit), []).append((idx, cit))

    if not file_groups:
        return _invalid_resolution(
            ref, f"Tài liệu '{ref.title}' không có trong bằng chứng lượt hiện tại."
        )

    matched_file_groups: list[list[int]] = []
    for f_key, grp in file_groups.items():
        hits = _resolve_file_group(f_key=f_key, grp=grp, ref=ref, authority=authority)
        if hits:
            matched_file_groups.append(hits)

    if not matched_file_groups:
        return _invalid_resolution(
            ref, "Vị trí trích dẫn không nằm trong bằng chứng lượt hiện tại."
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
