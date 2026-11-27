"""Tests for `AnswerVerifier` (inline citation check and System One groundedness verify)."""

from pathlib import Path

import pytest

from myrag.ai.system_one import SystemOneJudge
from myrag.db.store import LocalStore
from myrag.exceptions import RateLimitError
from myrag.rag.verifier import AnswerVerifier, check_inline_citations
from tests.fakes import FakeSystemOneAdapter


def test_code_check_detects_matched_and_fabricated_citations() -> None:
    citations = [
        {"title": "policy.md", "label": "policy.md | Dòng 1-4", "line_start": 1, "line_end": 4},
        {"title": "guide.pdf", "label": "guide.pdf | Trang 2", "page_start": 2, "page_end": 2},
    ]

    ok = check_inline_citations(
        "Keys rotate every 90 days [policy.md | Dòng 1-4] per [guide.pdf | Trang 2].",
        citations,
    )
    assert ok.cited_count == 2
    assert ok.matched_count == 2
    assert ok.unmatched_labels == []

    bad = check_inline_citations(
        "Secret limit is 999 [fake_doc.pdf | Trang 99].",
        citations,
    )
    assert bad.cited_count == 1
    assert bad.unmatched_labels == ["fake_doc.pdf | Trang 99"]


@pytest.mark.asyncio
async def test_answer_verifier_verified_caution_and_fail_loud(tmp_path: Path) -> None:
    store = LocalStore(tmp_path / "myrag.sqlite", embedding_dim=1024)
    await store.initialize()
    sess = await store.create_session()

    citations = [
        {
            "title": "policy.md",
            "label": "policy.md | Dòng 1-4",
            "content": "Keys rotate every 90 days.",
            "line_start": 1,
            "line_end": 4,
        }
    ]

    # 1. Verified
    v_ok = AnswerVerifier(judge=SystemOneJudge(FakeSystemOneAdapter()), store=store)
    rep_ok = await v_ok.verify(
        session_id=sess["id"],
        question="Key rotation?",
        answer="Keys rotate every 90 days [policy.md | Dòng 1-4].",
        citations=citations,
    )
    assert rep_ok.status == "verified"
    assert rep_ok.risk < 0.35

    # 2. Fabricated citation flagged as caution even if S1 scores look good
    rep_fab = await v_ok.verify(
        session_id=sess["id"],
        question="Key rotation?",
        answer="Keys rotate every 90 days [invented.pdf | Trang 88].",
        citations=citations,
    )
    assert rep_fab.status == "caution"
    assert rep_fab.code_check.unmatched_labels == ["invented.pdf | Trang 88"]

    # 3. Low groundedness from System One triggers caution
    low_sup_judge = SystemOneJudge(
        FakeSystemOneAdapter(
            lambda _s, _q: {
                "answerable": 0.90,
                "declines": 0.05,
                "supported": 0.15,
                "citation_supports_claim": 0.20,
            }
        )
    )
    rep_halluc = await AnswerVerifier(judge=low_sup_judge, store=store).verify(
        session_id=sess["id"],
        question="Key rotation?",
        answer="Keys rotate every 3 days [policy.md | Dòng 1-4].",
        citations=citations,
    )
    assert rep_halluc.status == "caution"
    assert rep_halluc.risk >= 0.75

    # 4. Fail-loud when System One errors
    class RateLimitedS1:
        model = "rl"

        async def ask(self, state, questions):
            raise RateLimitError("HTTP 429")

    with pytest.raises(RateLimitError):
        await AnswerVerifier(judge=SystemOneJudge(RateLimitedS1()), store=store).verify(
            session_id=sess["id"],
            question="q",
            answer="a",
            citations=citations,
        )


@pytest.mark.asyncio
async def test_answer_verifier_ignores_noisy_declines_when_strongly_supported_with_citations(
    tmp_path: Path,
) -> None:
    store = LocalStore(tmp_path / "myrag.sqlite", embedding_dim=1024)
    await store.initialize()
    sess = await store.create_session()
    citations = [
        {
            "title": "policy.md",
            "label": "policy.md | Dòng 1-4",
            "content": "Keys rotate every 90 days.",
            "line_start": 1,
            "line_end": 4,
        }
    ]

    # Case 1: Noisy declines=0.65 despite strong support + matched citation -> verified
    noisy_judge = SystemOneJudge(
        FakeSystemOneAdapter(
            lambda _s, _q: {
                "answerable": 0.96,
                "declines": 0.65,
                "supported": 0.92,
                "citation_supports_claim": 0.84,
            }
        )
    )
    rep_ok = await AnswerVerifier(judge=noisy_judge, store=store).verify(
        session_id=sess["id"],
        question="Key rotation?",
        answer="Keys rotate every 90 days [policy.md | Dòng 1-4].",
        citations=citations,
    )
    assert rep_ok.status == "verified"
    assert rep_ok.risk < 0.35

    # Case 2: Genuine false abstention (0 matched citations, unsupported, high declines) -> caution
    false_abstain_judge = SystemOneJudge(
        FakeSystemOneAdapter(
            lambda _s, _q: {
                "answerable": 0.94,
                "declines": 0.88,
                "supported": 0.20,
                "citation_supports_claim": 0.15,
            }
        )
    )
    rep_bad = await AnswerVerifier(judge=false_abstain_judge, store=store).verify(
        session_id=sess["id"],
        question="Key rotation?",
        answer="Không có thông tin.",
        citations=citations,
    )
    assert rep_bad.status == "caution"
    assert rep_bad.risk >= 0.90


@pytest.mark.asyncio
async def test_answer_verifier_passes_up_to_16_cited_evidences_to_chot3(tmp_path: Path) -> None:
    store = LocalStore(tmp_path / "chot3_window.sqlite", embedding_dim=1024)
    await store.initialize()
    sess = await store.create_session()

    captured_evidence: list[dict[str, str]] = []

    def capture_scorer(state, _q):
        captured_evidence.extend(state.get("evidence") or [])
        return {
            "answerable": 0.95,
            "declines": 0.02,
            "supported": 0.92,
            "citation_supports_claim": 0.91,
        }

    citations = [
        {
            "title": "doc.pdf",
            "label": f"doc.pdf | Trang {i}",
            "content": f"Evidence paragraph for page {i}.",
            "page_start": i,
            "page_end": i,
        }
        for i in range(1, 13)
    ]
    rep = await AnswerVerifier(
        judge=SystemOneJudge(FakeSystemOneAdapter(capture_scorer)),
        store=store,
    ).verify(
        session_id=sess["id"],
        question="Liệt kê toàn bộ trang 1 đến 12",
        answer="Tổng hợp trang 1 [doc.pdf | Trang 1] và trang 12 [doc.pdf | Trang 12].",
        citations=citations,
    )
    assert rep.status == "verified"
    assert len(captured_evidence) == 12
    assert any(item["label"] == "doc.pdf | Trang 12" for item in captured_evidence)


@pytest.mark.asyncio
async def test_answer_verifier_preserves_full_wide_tabular_row_within_budget(
    tmp_path: Path,
) -> None:
    store = LocalStore(tmp_path / "chot3_wide_row.sqlite", embedding_dim=1024)
    await store.initialize()
    sess = await store.create_session()

    captured_evidence: list[dict[str, str]] = []

    def capture_scorer(state, _q):
        captured_evidence.extend(state.get("evidence") or [])
        return {
            "answerable": 0.95,
            "declines": 0.02,
            "supported": 0.94,
            "citation_supports_claim": 0.92,
        }

    wide_content = (
        "[BIEU_THUE.xlsx | Sheet BT2026, Dòng 8118] Mã hàng=52082200, "
        + ("thuế_suất=0%, " * 120)
        + "Chính sách mặt hàng=Kiểm tra chuyên ngành"
    )
    assert len(wide_content) > 1500
    citations = [
        {
            "source_type": "tabular",
            "title": "BIEU_THUE.xlsx",
            "label": "BIEU_THUE.xlsx | Sheet BT2026, Dòng 8118",
            "content": wide_content,
            "row_index": 8118,
        }
    ]
    rep = await AnswerVerifier(
        judge=SystemOneJudge(FakeSystemOneAdapter(capture_scorer)),
        store=store,
    ).verify(
        session_id=sess["id"],
        question="Thuế suất và chính sách mã 52082200?",
        answer="Áp dụng kiểm tra chuyên ngành [BIEU_THUE.xlsx | Sheet BT2026, Dòng 8118].",
        citations=citations,
    )
    assert rep.status == "verified"
    assert len(captured_evidence) == 1
    assert "Kiểm tra chuyên ngành" in captured_evidence[0]["excerpt"]
