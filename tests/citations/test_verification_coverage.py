"""Tests for M4 Chốt 3 verification coverage, prioritization, truncation, and SSE persistence."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from myrag.ai.system_one import CHOT3_MAX_ANSWER_CHARS, SystemOneJudge
from myrag.api.main import create_app
from myrag.db.store import LocalStore
from myrag.exceptions import ExternalServiceError, RateLimitError
from myrag.rag.verifier import AnswerVerifier
from tests.api.test_api_vertical_slice import _build_test_container, _parse_sse
from tests.fakes import FakeLLMAdapter, FakeSystemOneAdapter


def _page_cits(count: int, *, content_len: int = 120) -> list[dict[str, Any]]:
    pad = "x" * max(0, content_len - 30)
    return [
        {
            "source_type": "chunk",
            "chunk_id": i,
            "file_id": "fid-doc",
            "title": "doc.pdf",
            "rel_path": "docs/doc.pdf",
            "label": f"doc.pdf | Trang {i}",
            "page_start": i,
            "page_end": i,
            "content": f"Trang {i} giá trị={i * 10}. {pad}",
        }
        for i in range(1, count + 1)
    ]


@pytest.mark.asyncio
async def test_verifier_more_than_16_citations_prioritizes_numeric_claims_and_reports_partial(
    tmp_path: Path,
) -> None:
    store = LocalStore(tmp_path / "cov16.sqlite", embedding_dim=1024)
    await store.initialize()
    sess = await store.create_session()

    captured_labels: list[str] = []

    def scorer(state: dict[str, Any], _q: Any) -> dict[str, float]:
        captured_labels.extend(str(item["label"]) for item in state.get("evidence", []))
        return {
            "answerable": 0.95,
            "declines": 0.02,
            "supported": 0.95,
            "citation_supports_claim": 0.95,
        }

    cits = _page_cits(22, content_len=120)
    # Answer cites page 22 with a numeric claim (beyond index 16 in retrieval order!)
    answer = "Mức trần ở cuối tài liệu là 220 [doc.pdf | Trang 22]."
    rep = await AnswerVerifier(
        judge=SystemOneJudge(FakeSystemOneAdapter(scorer)),
        store=store,
    ).verify(
        session_id=sess["id"],
        question="Mức trần là bao nhiêu?",
        answer=answer,
        citations=cits,
    )

    # Prioritization MUST pull cited numeric page 22 into the 16 items sent to System One
    assert len(captured_labels) == 16
    assert "doc.pdf | Trang 22" in captured_labels

    # Code-check checked all 22 citations and found page 22 valid
    assert rep.code_check.cited_count == 1
    assert rep.code_check.matched_count == 1
    assert rep.code_check.unmatched_labels == []

    # Coverage is 16/22 -> MUST be caution (partial), NEVER verified!
    assert rep.status == "caution"
    payload = rep.to_dict()
    assert payload["coverage"] == {
        "checked": 16,
        "total": 22,
        "answer_checked_chars": len(answer),
        "answer_total_chars": len(answer),
    }


@pytest.mark.asyncio
async def test_verifier_more_than_16_citations_detects_wrong_tail_number_or_marks_partial(
    tmp_path: Path,
) -> None:
    store = LocalStore(tmp_path / "cov16_bad.sqlite", embedding_dim=1024)
    await store.initialize()
    sess = await store.create_session()

    def tail_detecting_scorer(state: dict[str, Any], _q: Any) -> dict[str, float]:
        ev_texts = " ".join(str(item.get("excerpt", "")) for item in state.get("evidence", []))
        # Page 20 has "200", answer claims "99999" at page 20
        if "99999" in str(state.get("answer", "")) and "Trang 20 giá trị=200" in ev_texts:
            return {
                "answerable": 0.95,
                "declines": 0.02,
                "supported": 0.10,
                "citation_supports_claim": 0.15,
            }
        return {
            "answerable": 0.95,
            "declines": 0.02,
            "supported": 0.95,
            "citation_supports_claim": 0.95,
        }

    cits = _page_cits(20, content_len=100)
    answer = "Mục đầu là 10 [doc.pdf | Trang 1]. Mục cuối là 99999 [doc.pdf | Trang 20]."
    rep = await AnswerVerifier(
        judge=SystemOneJudge(FakeSystemOneAdapter(tail_detecting_scorer)),
        store=store,
    ).verify(
        session_id=sess["id"],
        question="Giá trị mục đầu và cuối?",
        answer=answer,
        citations=cits,
    )
    assert rep.status == "caution"
    assert rep.risk >= 0.80
    assert rep.to_dict()["coverage"]["checked"] == 16
    assert rep.to_dict()["coverage"]["total"] == 20


@pytest.mark.asyncio
async def test_verifier_answer_over_4000_chars_is_never_verified_even_if_s1_approves_prefix(
    tmp_path: Path,
) -> None:
    store = LocalStore(tmp_path / "cov4000.sqlite", embedding_dim=1024)
    await store.initialize()
    sess = await store.create_session()

    cits = _page_cits(2, content_len=80)
    prefix = "Thông tin đúng [doc.pdf | Trang 1]. " + ("a " * 2050)
    assert len(prefix) > CHOT3_MAX_ANSWER_CHARS
    long_answer = prefix + " Số liệu sai ở cuối là 999999 [doc.pdf | Trang 2]."

    rep = await AnswerVerifier(
        judge=SystemOneJudge(FakeSystemOneAdapter()),
        store=store,
    ).verify(
        session_id=sess["id"],
        question="Tóm tắt dài?",
        answer=long_answer,
        citations=cits,
    )
    assert rep.status == "caution"
    cov = rep.to_dict()["coverage"]
    assert cov["checked"] == 2
    assert cov["total"] == 2
    assert cov["answer_checked_chars"] == CHOT3_MAX_ANSWER_CHARS
    assert cov["answer_total_chars"] == len(long_answer)


@pytest.mark.asyncio
async def test_verifier_truncated_excerpt_does_not_count_as_checked(tmp_path: Path) -> None:
    store = LocalStore(tmp_path / "cov_excerpt.sqlite", embedding_dim=1024)
    await store.initialize()
    sess = await store.create_session()

    huge_cit = [
        {
            "source_type": "chunk",
            "chunk_id": 1,
            "file_id": "fid-1",
            "title": "big.pdf",
            "label": "big.pdf | Trang 1",
            "page_start": 1,
            "page_end": 1,
            "content": "A" * 5000,  # exceeds single-citation max excerpt budget (3600)
        }
    ]
    rep = await AnswerVerifier(
        judge=SystemOneJudge(FakeSystemOneAdapter()),
        store=store,
    ).verify(
        session_id=sess["id"],
        question="Nội dung?",
        answer="Tóm tắt [big.pdf | Trang 1].",
        citations=huge_cit,
    )
    assert rep.status == "caution"
    assert rep.to_dict()["coverage"]["checked"] == 0
    assert rep.to_dict()["coverage"]["total"] == 1


@pytest.mark.asyncio
async def test_verifier_system_one_errors_bubble(tmp_path: Path) -> None:
    store = LocalStore(tmp_path / "cov_err.sqlite", embedding_dim=1024)
    await store.initialize()
    sess = await store.create_session()
    cits = _page_cits(1)

    class _ErrS1:
        model = "err"

        def __init__(self, exc: Exception) -> None:
            self._exc = exc

        async def ask(self, state: Any, questions: Any) -> dict[str, float]:
            raise self._exc

    with pytest.raises(RateLimitError):
        await AnswerVerifier(
            judge=SystemOneJudge(_ErrS1(RateLimitError("429"))),  # type: ignore[arg-type]
            store=store,
        ).verify(
            session_id=sess["id"], question="q", answer="a [doc.pdf | Trang 1]", citations=cits
        )

    with pytest.raises(ExternalServiceError):
        await AnswerVerifier(
            judge=SystemOneJudge(_ErrS1(ExternalServiceError("502"))),  # type: ignore[arg-type]
            store=store,
        ).verify(
            session_id=sess["id"], question="q", answer="a [doc.pdf | Trang 1]", citations=cits
        )


def test_sse_verification_coverage_and_persisted_old_new_messages(tmp_path: Path) -> None:
    container = _build_test_container(tmp_path)
    long_tail = "x" * 4200
    container.llm = FakeLLMAdapter(
        [f"Audit logs must be retained for 365 days [rules.md | Dòng 1-2]. {long_tail}"]
    )
    container.chat_rag.llm = container.llm

    app = create_app(container)
    with TestClient(app) as client:
        assert client.post("/api/vault/sync").status_code == 200
        sess = client.post("/api/chat/sessions", json={"title": "Coverage SSE"}).json()

        # Legacy persisted message without `coverage`
        import asyncio

        asyncio.run(
            container.store.add_message(
                session_id=sess["id"],
                role="assistant",
                content="Legacy verified answer",
                citations=[],
                metadata={
                    "verification": {
                        "status": "verified",
                        "risk": 0.05,
                        "reason": "Legacy payload",
                    }
                },
            )
        )

        resp = client.post(
            "/api/chat/stream",
            json={
                "session_id": sess["id"],
                "query": "Audit logs retained 365 days?",
                "collections": ["legal"],
            },
        )
        assert resp.status_code == 200
        events = _parse_sse(resp.text)
        ver_evt = next(d for name, d in events if name == "verification")
        assert ver_evt["status"] == "caution"
        assert "coverage" in ver_evt
        assert ver_evt["coverage"]["answer_checked_chars"] == CHOT3_MAX_ANSWER_CHARS
        assert ver_evt["coverage"]["answer_total_chars"] > CHOT3_MAX_ANSWER_CHARS

        msgs = client.get(f"/api/chat/sessions/{sess['id']}/messages").json()
        legacy_msg = next(m for m in msgs if m["content"] == "Legacy verified answer")
        assert "coverage" not in legacy_msg["metadata"]["verification"]
        new_msg = msgs[-1]
        assert new_msg["metadata"]["verification"]["status"] == "caution"
        assert (
            new_msg["metadata"]["verification"]["coverage"]["answer_checked_chars"]
            == CHOT3_MAX_ANSWER_CHARS
        )
