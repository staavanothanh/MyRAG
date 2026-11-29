"""Tests for M2 CitationRef parsing, common turn-evidence resolver, and API endpoint."""

from __future__ import annotations

import random
import time
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from myrag.api.main import create_app
from myrag.rag.citation_ref import CitationRef, parse_citation_ref, resolve_citation
from myrag.rag.verifier import check_inline_citations
from tests.api.test_api_vertical_slice import _build_test_container


def _pdf_cit(
    title: str,
    page_start: int,
    page_end: int | None = None,
    *,
    file_id: str | None = None,
    chunk_id: int = 1,
) -> dict[str, Any]:
    pe = page_end if page_end is not None else page_start
    lbl = (
        f"{title} | Trang {page_start}-{pe}"
        if pe != page_start
        else f"{title} | Trang {page_start}"
    )
    return {
        "source_type": "chunk",
        "chunk_id": chunk_id,
        "file_id": file_id or f"fid-{title}",
        "title": title,
        "rel_path": f"docs/{title}",
        "label": lbl,
        "page_start": page_start,
        "page_end": pe,
        "line_start": None,
        "line_end": None,
        "sheet_name": None,
        "row_index": None,
        "content": f"Content of {title} p.{page_start}-{pe}",
    }


def _md_cit(
    title: str, line_start: int, line_end: int, *, file_id: str = "fid-md"
) -> dict[str, Any]:
    return {
        "source_type": "chunk",
        "chunk_id": 100,
        "file_id": file_id,
        "title": title,
        "rel_path": f"policies/{title}",
        "label": f"{title} | Dòng {line_start}-{line_end}",
        "page_start": None,
        "page_end": None,
        "line_start": line_start,
        "line_end": line_end,
        "sheet_name": None,
        "row_index": None,
        "content": "Policy lines.",
    }


def _tab_cit(
    title: str, sheet_name: str, row_index: int, *, file_id: str = "fid-xlsx"
) -> dict[str, Any]:
    return {
        "source_type": "tabular",
        "chunk_id": -row_index,
        "file_id": file_id,
        "title": title,
        "rel_path": f"tables/{title}",
        "label": f"{title} | Sheet {sheet_name}, Dòng {row_index}",
        "page_start": None,
        "page_end": None,
        "line_start": row_index,
        "line_end": row_index,
        "sheet_name": sheet_name,
        "row_index": row_index,
        "content": f"Row {row_index}",
    }


def test_parse_citation_ref_structures() -> None:
    raw_ref = parse_citation_ref("[doc.pdf | Trang 5]")
    assert isinstance(raw_ref, CitationRef)
    assert raw_ref.title == "doc.pdf"
    assert raw_ref.loc_type == "span"
    assert raw_ref.loc_prefix == "trang"
    assert raw_ref.span_start == 5
    assert raw_ref.span_end == 5

    ev_pdf = [_pdf_cit("doc.pdf", 5, 99)]
    ref = parse_citation_ref("[doc.pdf | Trang 5]", citations=ev_pdf)
    assert ref.title == "doc.pdf"
    assert ref.loc_type == "page"
    assert ref.span_start == 5
    assert ref.span_end == 5

    short = parse_citation_ref("[Trang5]", citations=ev_pdf)
    assert short.title is None
    assert short.loc_type == "page"
    assert short.span_start == 5
    assert short.span_end == 5

    rng = parse_citation_ref("doc.pdf | Trang 5-99", citations=ev_pdf)
    assert rng.title == "doc.pdf"
    assert rng.loc_type == "page"
    assert rng.span_start == 5
    assert rng.span_end == 99

    ev_tab = [_tab_cit("BIEU_THUE.xlsx", "BT2026", 8118)]
    tab = parse_citation_ref("[BIEU_THUE.xlsx | Sheet BT2026, Dòng 8118]", citations=ev_tab)
    assert tab.title == "BIEU_THUE.xlsx"
    assert tab.loc_type == "tabular"
    assert tab.sheet_name == "BT2026"
    assert tab.span_start == 8118
    assert tab.span_end == 8118


def test_resolve_short_trang_single_pdf_vs_two_pdfs() -> None:
    single_pdf_ev = [
        _md_cit("rules.md", 1, 4),
        _pdf_cit("handbook.pdf", 5, chunk_id=2),
        _tab_cit("rates.xlsx", "BT2026", 8118),
    ]
    res_ok = resolve_citation("[Trang 5]", single_pdf_ev)
    assert res_ok.state == "resolved"
    assert res_ok.indices == [1]
    assert res_ok.primary_index == 1
    assert res_ok.evidence_refs == [single_pdf_ev[1]]

    res_compact = resolve_citation("[Trang5]", single_pdf_ev)
    assert res_compact.state == "resolved"
    assert res_compact.indices == [1]

    # 2 distinct PDFs in turn evidence -> ambiguous even if only one has page 5
    two_pdf_one_match = [
        _pdf_cit("a.pdf", 5, chunk_id=1),
        _pdf_cit("b.pdf", 2, chunk_id=2),
    ]
    res_amb_1 = resolve_citation("[Trang 5]", two_pdf_one_match)
    assert res_amb_1.state == "ambiguous"
    assert res_amb_1.primary_index is None
    assert res_amb_1.indices == [0]

    two_pdf_both_match = [
        _pdf_cit("a.pdf", 5, chunk_id=1),
        _pdf_cit("b.pdf", 5, chunk_id=2),
    ]
    res_amb_2 = resolve_citation("[Trang 5]", two_pdf_both_match)
    assert res_amb_2.state == "ambiguous"
    assert res_amb_2.primary_index is None
    assert res_amb_2.indices == [0, 1]


def test_resolve_page_50_does_not_match_5_and_range_5_99_is_invalid() -> None:
    ev = [
        _pdf_cit("doc.pdf", 5, 6, chunk_id=1),
        _pdf_cit("doc.pdf", 7, 7, chunk_id=2),
        _tab_cit("rates.xlsx", "BT2026", 8118),
    ]

    # page 50 != 5
    p50 = resolve_citation("[doc.pdf | Trang 50]", ev)
    assert p50.state == "invalid"
    assert p50.indices == []
    assert p50.primary_index is None

    p50_short = resolve_citation("[Trang 50]", ev)
    assert p50_short.state == "invalid"
    assert p50_short.indices == []

    # row 81 != 8118
    r81 = resolve_citation("[rates.xlsx | Sheet BT2026, Dòng 81]", ev)
    assert r81.state == "invalid"
    assert r81.indices == []

    # range 5-99 is invalid (evidence only covers 5..7)
    r5_99 = resolve_citation("[doc.pdf | Trang 5-99]", ev)
    assert r5_99.state == "invalid"
    assert r5_99.indices == []

    # contiguous interval 5-7 across chunks [5-6] + [7-7] IS resolved
    r5_7 = resolve_citation("[doc.pdf | Trang 5-7]", ev)
    assert r5_7.state == "resolved"
    assert r5_7.indices == [0, 1]
    assert r5_7.primary_index == 0

    # gap in interval (evidence has 5 and 7, missing 6) -> invalid for 5-7
    ev_gap = [_pdf_cit("doc.pdf", 5, 5, chunk_id=1), _pdf_cit("doc.pdf", 7, 7, chunk_id=2)]
    assert resolve_citation("[doc.pdf | Trang 5-7]", ev_gap).state == "invalid"

    # huge interval 5-999999999 must not expand or hang
    t0 = time.perf_counter()
    huge = resolve_citation("[doc.pdf | Trang 5-999999999]", ev)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert huge.state == "invalid"
    assert huge.indices == []
    assert elapsed_ms < 50.0

    # inverted range 9-5 -> invalid
    assert resolve_citation("[doc.pdf | Trang 9-5]", ev).state == "invalid"


def test_resolve_property_all_outputs_are_subset_of_turn_evidence() -> None:
    rng = random.Random(42)
    titles = ["alpha.pdf", "beta.pdf", "policy.md", "rates.xlsx"]
    for _ in range(200):
        ev: list[dict[str, Any]] = []
        for idx in range(rng.randint(0, 8)):
            t = rng.choice(titles)
            if t.endswith(".pdf"):
                p1 = rng.randint(1, 20)
                p2 = p1 + rng.randint(0, 3)
                ev.append(_pdf_cit(t, p1, p2, chunk_id=idx + 1))
            elif t.endswith(".md"):
                l1 = rng.randint(1, 30)
                l2 = l1 + rng.randint(0, 5)
                ev.append(_md_cit(t, l1, l2, file_id=f"fid-{t}"))
            else:
                ev.append(_tab_cit(t, "Sheet1", rng.randint(1, 100), file_id=f"fid-{t}"))

        candidate_labels = [
            f"[{rng.choice(titles)} | Trang {rng.randint(1, 25)}]",
            f"[{rng.choice(titles)} | Trang {rng.randint(1, 10)}-{rng.randint(1, 30)}]",
            f"[Trang {rng.randint(1, 25)}]",
            f"[Trang {rng.randint(1, 10)}-{rng.randint(1, 25)}]",
            f"[{rng.choice(titles)} | Dòng {rng.randint(1, 40)}]",
            f"[rates.xlsx | Sheet Sheet1, Dòng {rng.randint(1, 120)}]",
            "[unknown.pdf | Trang 1]",
        ]
        label = rng.choice(candidate_labels)
        res = resolve_citation(label, ev)

        assert res.state in {"resolved", "ambiguous", "invalid"}
        assert all(0 <= i < len(ev) for i in res.indices)
        assert len(res.indices) == len(set(res.indices))
        assert res.evidence_refs == [ev[i] for i in res.indices]
        if res.state == "invalid":
            assert res.indices == []
            assert res.primary_index is None
        elif res.state == "ambiguous":
            assert res.primary_index is None
        else:
            assert res.primary_index == res.indices[0]
            assert len(res.indices) >= 1


def test_code_check_uses_common_resolver_for_short_and_range_citations() -> None:
    one_pdf = [_pdf_cit("handbook.pdf", 5)]
    res_ok = check_inline_citations("Theo quy định tại [Trang 5], thời hạn là 30 ngày.", one_pdf)
    assert res_ok.cited_count == 1
    assert res_ok.matched_count == 1
    assert res_ok.unmatched_labels == []

    res_compact = check_inline_citations("Theo quy định tại [Trang5].", one_pdf)
    assert res_compact.cited_count == 1
    assert res_compact.matched_count == 1
    assert res_compact.unmatched_labels == []

    res_bad_range = check_inline_citations("Xem [handbook.pdf | Trang 5-99].", one_pdf)
    assert res_bad_range.cited_count == 1
    assert res_bad_range.matched_count == 0
    assert res_bad_range.unmatched_labels == ["handbook.pdf | Trang 5-99"]

    two_pdfs = [_pdf_cit("a.pdf", 5), _pdf_cit("b.pdf", 5)]
    res_amb = check_inline_citations("Xem [Trang 5].", two_pdfs)
    assert res_amb.cited_count == 1
    assert res_amb.matched_count == 0
    assert res_amb.unmatched_labels == ["Trang 5"]


def test_resolve_citation_api_endpoint_is_scoped_to_turn_evidence_only(tmp_path: Path) -> None:
    app = create_app(_build_test_container(tmp_path))
    with TestClient(app) as client:
        # Even after vault sync puts handbook.pdf in store, passing empty turn citations -> invalid
        sync_resp = client.post("/api/vault/sync")
        assert sync_resp.status_code == 200

        empty_resp = client.post(
            "/api/chat/resolve-citation",
            json={"label": "[handbook.pdf | Trang 1]", "citations": []},
        )
        assert empty_resp.status_code == 200
        body_empty = empty_resp.json()
        assert body_empty["state"] == "invalid"
        assert body_empty["indices"] == []
        assert body_empty["evidence_refs"] == []

        turn_cits = [_pdf_cit("handbook.pdf", 5)]
        ok_resp = client.post(
            "/api/chat/resolve-citation",
            json={"label": "[Trang 5]", "citations": turn_cits},
        )
        assert ok_resp.status_code == 200
        body_ok = ok_resp.json()
        assert body_ok["state"] == "resolved"
        assert body_ok["indices"] == [0]
        assert body_ok["primary_index"] == 0
        assert len(body_ok["evidence_refs"]) == 1
        assert body_ok["evidence_refs"][0]["title"] == "handbook.pdf"

        two_cits = [_pdf_cit("a.pdf", 5), _pdf_cit("b.pdf", 5)]
        amb_resp = client.post(
            "/api/chat/resolve-citation",
            json={"label": "[Trang 5]", "citations": two_cits},
        )
        assert amb_resp.status_code == 200
        body_amb = amb_resp.json()
        assert body_amb["state"] == "ambiguous"
        assert body_amb["primary_index"] is None
        assert body_amb["indices"] == [0, 1]

        # Malformed citation field types must fail-safe to 200 invalid, never 500
        malformed_cits = [
            {
                "source_type": "chunk",
                "chunk_id": "bad-id",
                "file_id": 12345,
                "title": "handbook.pdf",
                "page_start": "not-an-int",
                "page_end": True,
                "label": ["unexpected-list"],
            },
            {
                "source_type": "chunk",
                "chunk_id": 2,
                "file_id": "fid-bool",
                "title": "handbook.pdf",
                "page_start": True,
                "page_end": False,
            },
            {
                "source_type": "tabular",
                "title": "rates.xlsx",
                "sheet_name": "BT2026",
                "row_index": "bad-row",
            },
        ]
        for bad_label in (
            "[handbook.pdf | Trang 1]",
            "[Trang 1]",
            "[rates.xlsx | Sheet BT2026, Dòng 1]",
            "   ",
        ):
            bad_resp = client.post(
                "/api/chat/resolve-citation",
                json={"label": bad_label, "citations": malformed_cits},
            )
            assert bad_resp.status_code == 200
            bad_body = bad_resp.json()
            assert bad_body["state"] == "invalid"
            assert bad_body["indices"] == []
            assert bad_body["primary_index"] is None
            assert bad_body["evidence_refs"] == []


def test_resolve_citation_handles_malformed_types_without_raising() -> None:
    malformed: list[Any] = [
        None,
        "not-a-dict",
        {"title": "a.pdf", "page_start": "abc", "page_end": "xyz"},
        {"title": "a.pdf", "page_start": True, "page_end": 5},
        {"title": "a.pdf", "page_start": 3.5},
        {"title": "a.pdf", "page_start": 0},
        {"title": "a.pdf", "page_start": 5, "page_end": "bad"},
        {"title": "b.md", "line_start": [1], "line_end": {"bad": 2}},
        {"title": 999, "page_start": 5},
    ]
    for lbl in ("[a.pdf | Trang 1]", "[a.pdf | Trang 5]", "[Trang 5]", "[b.md | Dòng 1]"):
        res = resolve_citation(lbl, malformed)  # type: ignore[arg-type]
        assert res.state == "invalid"
        assert res.indices == []
        assert res.primary_index is None
        assert res.evidence_refs == []


def test_generic_evidence_resolution_across_languages_and_rejects_random_numbers() -> None:
    # Japanese page citation format emitted by evidence (zero hard-coded words)
    jp_pdf = {
        "source_type": "chunk",
        "chunk_id": 10,
        "file_id": "fid-jp",
        "title": "guide.pdf",
        "rel_path": "docs/guide.pdf",
        "label": "guide.pdf | ページ 5",
        "page_start": 5,
        "page_end": 5,
        "content": "Content",
    }
    assert resolve_citation("[ページ 5]", [jp_pdf]).state == "resolved"
    assert resolve_citation("[ページ5]", [jp_pdf]).state == "resolved"
    assert resolve_citation("[guide.pdf | ページ 50]", [jp_pdf]).state == "invalid"
    assert resolve_citation("[guide.pdf | ページ 5-99]", [jp_pdf]).state == "invalid"

    # Two PDFs with non-VN/EN prefix -> ambiguous
    jp_pdf_2 = {
        **jp_pdf,
        "file_id": "fid-jp2",
        "title": "other.pdf",
        "label": "other.pdf | ページ 2",
        "page_start": 2,
        "page_end": 2,
    }
    assert resolve_citation("[ページ 5]", [jp_pdf, jp_pdf_2]).state == "ambiguous"

    # Arbitrary prefix or random number must NEVER match page 5
    assert resolve_citation("[guide.pdf | Arbitrary 5]", [jp_pdf]).state == "invalid"
    assert resolve_citation("[Figure 5]", [jp_pdf]).state == "invalid"
    assert resolve_citation("[5]", [jp_pdf]).state == "invalid"

    # Code-check ignores non-citation [Figure 5], accepts [ページ 5], flags [guide.pdf | Foo 5]
    cc_ok = check_inline_citations("Xem [Figure 5] tại [ページ 5].", [jp_pdf])
    assert (cc_ok.cited_count, cc_ok.matched_count, cc_ok.unmatched_labels) == (1, 1, [])
    cc_bad = check_inline_citations("Xem [guide.pdf | Foo 5].", [jp_pdf])
    assert (cc_bad.cited_count, cc_bad.matched_count, cc_bad.unmatched_labels) == (
        1,
        0,
        ["guide.pdf | Foo 5"],
    )

    # French tabular & Spanish chunk & section labels
    fr_tab = {
        "source_type": "tabular",
        "chunk_id": -42,
        "file_id": "fid-fr",
        "title": "tarifs.xlsx",
        "rel_path": "tables/tarifs.xlsx",
        "label": "tarifs.xlsx | Feuille T2026, Ligne 42",
        "sheet_name": "T2026",
        "row_index": 42,
        "content": "Row 42",
    }
    assert resolve_citation("[tarifs.xlsx | Feuille T2026, Ligne 42]", [fr_tab]).state == "resolved"
    assert resolve_citation("[tarifs.xlsx | Feuille T2026, Ligne 4]", [fr_tab]).state == "invalid"
    assert resolve_citation("[tarifs.xlsx | Feuille T2026, Bogus 42]", [fr_tab]).state == "invalid"

    es_chunk = {
        "source_type": "chunk",
        "chunk_id": 7,
        "file_id": "fid-es",
        "title": "notas.md",
        "rel_path": "docs/notas.md",
        "label": "notas.md | Bloque #7",
        "content": "Nota",
    }
    assert resolve_citation("[notas.md | Bloque #7]", [es_chunk]).state == "resolved"
    assert resolve_citation("[notas.md | Bloque #8]", [es_chunk]).state == "invalid"

    sec_chunk = {
        "source_type": "chunk",
        "chunk_id": 9,
        "file_id": "fid-sec",
        "title": "manual.md",
        "rel_path": "docs/manual.md",
        "label": "manual.md | § 2.1 Overview",
        "section_path": "§ 2.1 Overview",
        "line_start": 10,
        "line_end": 20,
        "content": "Sec",
    }
    assert resolve_citation("[manual.md | § 2.1 Overview]", [sec_chunk]).state == "resolved"

    # Minimal structured evidence payloads omitting "label" resolve cleanly without keywords
    unlabeled_pdf = [{"title": "manual.pdf", "file_id": "f1", "page_start": 5, "page_end": 5}]
    assert resolve_citation("Page 5", unlabeled_pdf).state == "resolved"
    assert resolve_citation("[manual.pdf | Page 5]", unlabeled_pdf).state == "resolved"
    assert resolve_citation("[5]", unlabeled_pdf).state == "invalid"
    unlabeled_tab = [
        {
            "title": "rates.xlsx",
            "file_id": "f2",
            "source_type": "tabular",
            "sheet_name": "Data",
            "row_index": 2,
        }
    ]
    assert resolve_citation("rates.xlsx | Sheet Data, Row 2", unlabeled_tab).state == "resolved"


def test_adr05_zero_regex_in_citation_ref_and_verifier_plus_bracket_edge_cases() -> None:
    import ast
    from pathlib import Path

    for rel in ("myrag/rag/citation_ref.py", "myrag/rag/verifier.py"):
        tree = ast.parse(Path(rel).read_text(encoding="utf-8"))
        imported_mods = {
            alias.name
            for node in ast.walk(tree)
            if isinstance(node, ast.Import)
            for alias in node.names
        }
        assert "re" not in imported_mods, f"{rel} must not import `re`"

    ev = [{"title": "a.pdf", "label": "a.pdf | Trang 2", "page_start": 2, "page_end": 2}]
    # Markdown links [text](url) are ignored while inline citation [a.pdf | Trang 2] resolves
    from myrag.rag.verifier import check_inline_citations

    cc = check_inline_citations("Xem [link](https://example.com) và [a.pdf | Trang 2].", ev)
    assert (cc.cited_count, cc.matched_count, cc.unmatched_labels) == (1, 1, [])
    # Unicode superscript digit must safely resolve to invalid without raising ValueError
    assert (
        resolve_citation("[a.pdf | Trang 2]", [{"title": "a.pdf", "page_start": "²"}]).state
        == "invalid"
    )
