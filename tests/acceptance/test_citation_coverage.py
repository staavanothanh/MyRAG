"""M2/M4 acceptance at verifier public seams, with deterministic external AI boundary."""

import pytest

from myrag.ai.system_one import SystemOneJudge
from myrag.db.store import LocalStore
from myrag.rag.verifier import AnswerVerifier, check_inline_citations
from tests.fakes import FakeSystemOneAdapter


def pdf_page(page=5, *, title="manual.pdf", file_id="pdf-a", content="Value = 10"):
    return {
        "file_id": file_id,
        "title": title,
        "source_type": "chunk",
        "label": f"{title} | Trang {page}",
        "content": content,
        "page_start": page,
        "page_end": page,
    }


def test_short_page_resolves_only_with_single_pdf():
    result = check_inline_citations("Value [Trang 5]", [pdf_page()])
    assert (result.cited_count, result.matched_count) == (1, 1)


def test_short_page_with_two_pdfs_is_not_silently_ignored_or_assigned():
    result = check_inline_citations(
        "Value [Trang 5]",
        [pdf_page(), pdf_page(title="second.pdf", file_id="pdf-b")],
    )
    assert result.cited_count == 1
    assert result.matched_count == 0
    assert result.unmatched_labels


@pytest.mark.parametrize(
    "label",
    [
        "manual.pdf | Trang 50",
        "manual.pdf | Trang 5-99",
        "manual.pdf | Trang 5-999999999",
    ],
)
def test_unsupported_pages_and_partial_ranges_are_invalid(label):
    result = check_inline_citations(f"Value [{label}]", [pdf_page()])
    assert result.cited_count == 1
    assert result.matched_count == 0
    assert result.unmatched_labels == [label]


def test_fully_supported_page_interval_is_accepted():
    result = check_inline_citations(
        "Value [manual.pdf | Trang 5-6]",
        [pdf_page(5), pdf_page(6)],
    )
    assert (result.cited_count, result.matched_count) == (1, 1)
    assert not result.unmatched_labels


@pytest.mark.parametrize("pages", [(5,), (5, 6), (5, 7)])
def test_every_accepted_page_interval_is_subset_of_turn_evidence(pages):
    evidence = [pdf_page(p) for p in pages]
    for start in range(4, 9):
        for end in range(start, 10):
            label = f"manual.pdf | Trang {start}-{end}"
            result = check_inline_citations(f"Value [{label}]", evidence)
            if result.matched_count:
                assert set(range(start, end + 1)) <= set(pages), label


async def verify(tmp_path, citations, answer):
    store = LocalStore(tmp_path / "verification.sqlite", embedding_dim=1024)
    await store.initialize()
    session = await store.create_session()
    adapter = FakeSystemOneAdapter()
    report = await AnswerVerifier(judge=SystemOneJudge(adapter), store=store).verify(
        session_id=session["id"],
        question="Report all numeric values",
        answer=answer,
        citations=citations,
    )
    return report, adapter


@pytest.mark.asyncio
async def test_twenty_citations_with_wrong_final_number_never_fully_verified(tmp_path):
    citations = [pdf_page(p) for p in range(1, 21)]
    answer = "\n".join(
        f"Value = {999 if p == 20 else 10} [manual.pdf | Trang {p}]" for p in range(1, 21)
    )
    report, adapter = await verify(tmp_path, citations, answer)
    # Optimistic fake scores must not override deterministic incompleteness.
    assert report.status == "caution"
    coverage = report.to_dict().get("coverage")
    assert coverage is not None
    assert coverage["total"] == 20
    assert coverage["checked"] <= 16
    assert len(adapter.calls[0]["state"]["evidence"]) <= 16


@pytest.mark.asyncio
async def test_answer_tail_after_4000_chars_cannot_get_full_verification(tmp_path):
    answer = "Verified description. " * 220 + "Value = 999 [manual.pdf | Trang 5]"
    report, adapter = await verify(tmp_path, [pdf_page()], answer)
    checked = adapter.calls[0]["state"]["answer"]
    assert len(answer) > 4000
    assert report.status == "caution"
    coverage = report.to_dict().get("coverage")
    assert coverage is not None
    assert coverage["answer_total_chars"] == len(answer)
    assert coverage["answer_checked_chars"] == len(checked) < len(answer)


@pytest.mark.asyncio
async def test_truncated_evidence_excerpt_is_not_counted_fully_checked(tmp_path):
    report, _adapter = await verify(
        tmp_path,
        [pdf_page(content="Evidence " * 1000)],
        "Value = 10 [manual.pdf | Trang 5]",
    )
    assert report.status == "caution"
    coverage = report.to_dict().get("coverage")
    assert coverage is not None
    assert coverage["total"] == 1
    assert coverage["checked"] == 0


@pytest.mark.asyncio
async def test_fully_checked_short_answer_has_complete_coverage(tmp_path):
    answer = "Value = 10 [manual.pdf | Trang 5]"
    report, _adapter = await verify(tmp_path, [pdf_page()], answer)
    assert report.status == "verified"
    assert report.to_dict().get("coverage") == {
        "checked": 1,
        "total": 1,
        "answer_checked_chars": len(answer),
        "answer_total_chars": len(answer),
    }
