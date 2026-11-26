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
