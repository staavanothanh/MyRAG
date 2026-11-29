"""Deep module for System One Chốt 3: $0 citation check + groundedness verification."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from myrag.ai.system_one import CHOT3_MAX_EVIDENCE_ITEMS, Chot3JudgeScores, SystemOneJudge
from myrag.db.store import LocalStore
from myrag.rag.citation_ref import extract_citation_candidates, resolve_citation


def _extract_numeric_tokens(text: str) -> set[str]:
    """Extract contiguous numeric tokens (including internal `.` or `,` separators)."""
    tokens: set[str] = set()
    length = len(text)
    idx = 0
    while idx < length:
        if not text[idx].isdigit():
            idx += 1
            continue
        start = idx
        while idx < length:
            if text[idx].isdigit():
                idx += 1
            elif text[idx] in (".", ",") and idx + 1 < length and text[idx + 1].isdigit():
                idx += 2
            else:
                break
        tokens.add(text[start:idx])
    return tokens


@dataclass(slots=True)
class CodeCheckResult:
    """Deterministic $0 verification of inline citations against retrieved evidence."""

    cited_count: int
    matched_count: int
    unmatched_labels: list[str]


@dataclass(slots=True)
class VerificationCoverage:
    """Explicit coverage accounting for Chốt 3 semantic verification."""

    checked: int
    total: int
    answer_checked_chars: int
    answer_total_chars: int

    @property
    def is_complete(self) -> bool:
        return self.checked == self.total and self.answer_checked_chars >= self.answer_total_chars

    def to_dict(self) -> dict[str, int]:
        return {
            "checked": self.checked,
            "total": self.total,
            "answer_checked_chars": self.answer_checked_chars,
            "answer_total_chars": self.answer_total_chars,
        }


@dataclass(slots=True)
class VerificationReport:
    """Final Chốt 3 status emitted via SSE `verification` event and persisted."""

    status: str  # "verified" | "caution"
    risk: float
    reason: str
    code_check: CodeCheckResult
    s1_scores: Chot3JudgeScores | None = None
    coverage: VerificationCoverage | None = None

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "status": self.status,
            "risk": self.risk,
            "reason": self.reason,
            "code_check": {
                "cited_count": self.code_check.cited_count,
                "matched_count": self.code_check.matched_count,
                "unmatched_labels": self.code_check.unmatched_labels,
            },
        }
        if self.s1_scores is not None:
            payload["s1_scores"] = {
                "answerable": round(self.s1_scores.answerable, 4),
                "declines": round(self.s1_scores.declines, 4),
                "supported": round(self.s1_scores.supported, 4),
                "citation_supports_claim": round(self.s1_scores.citation_supports_claim, 4),
                "latency_ms": round(self.s1_scores.latency_ms, 2),
                "model": self.s1_scores.model,
            }
        if self.coverage is not None:
            payload["coverage"] = self.coverage.to_dict()
        return payload


def check_inline_citations(answer: str, citations: list[dict[str, Any]]) -> CodeCheckResult:
    """Check inline citations in `answer` using the common `CitationRef` resolver."""
    cit_candidates = [raw for raw, _, _ in extract_citation_candidates(answer, citations)]
    if not cit_candidates:
        return CodeCheckResult(cited_count=0, matched_count=0, unmatched_labels=[])

    matched = 0
    unmatched: list[str] = []
    for raw_cit in cit_candidates:
        resolution = resolve_citation(raw_cit, citations)
        if resolution.state == "resolved":
            matched += 1
        else:
            unmatched.append(raw_cit)

    return CodeCheckResult(
        cited_count=len(cit_candidates),
        matched_count=matched,
        unmatched_labels=unmatched,
    )


def _citation_text(cit: dict[str, Any]) -> str:
    if cit.get("content") is not None:
        return str(cit["content"])
    return str(cit.get("excerpt") or "")


def _select_prioritized_citations(
    answer: str,
    citations: list[dict[str, Any]],
    *,
    max_items: int = CHOT3_MAX_EVIDENCE_ITEMS,
) -> list[dict[str, Any]]:
    """Select up to `max_items` citations, prioritizing cited claims with numbers."""
    if len(citations) <= max_items:
        return list(citations)

    cited_indices: set[int] = set()
    cited_with_digits: set[int] = set()
    for raw_cit, start, end in extract_citation_candidates(answer, citations):
        res = resolve_citation(raw_cit, citations)
        if not res.indices:
            continue
        before = answer[max(0, start - 140) : start]
        after = answer[end : min(len(answer), end + 40)]
        has_digits = any(ch.isdigit() for ch in (before + after))
        for idx in res.indices:
            cited_indices.add(idx)
            if has_digits:
                cited_with_digits.add(idx)

    answer_nums = _extract_numeric_tokens(answer)

    def _priority_key(
        idx_and_cit: tuple[int, dict[str, Any]],
    ) -> tuple[int, int, int, int, int, int]:
        idx, cit = idx_and_cit
        text = _citation_text(cit)
        num_overlap = sum(1 for tok in answer_nums if tok in text) if answer_nums else 0
        has_digits = 1 if any(ch.isdigit() for ch in text) else 0
        is_tabular = 1 if cit.get("source_type") == "tabular" else 0
        return (
            1 if idx in cited_with_digits else 0,
            1 if idx in cited_indices else 0,
            num_overlap,
            is_tabular,
            has_digits,
            -idx,
        )

    ranked = sorted(enumerate(citations), key=_priority_key, reverse=True)
    return [cit for _, cit in ranked[:max_items]]


class AnswerVerifier:
    """Runs Chốt 3 ($0 quote check + System One groundedness verifier)."""

    def __init__(
        self,
        *,
        judge: SystemOneJudge,
        store: LocalStore,
        risk_threshold: float = 0.35,
    ) -> None:
        self.judge = judge
        self.store = store
        self.risk_threshold = risk_threshold

    async def verify(
        self,
        *,
        session_id: str,
        question: str,
        answer: str,
        citations: list[dict[str, Any]],
        risk_threshold: float | None = None,
    ) -> VerificationReport:
        active_risk = self.risk_threshold if risk_threshold is None else risk_threshold
        code_res = check_inline_citations(answer, citations)
        selected_cits = _select_prioritized_citations(
            answer, citations, max_items=CHOT3_MAX_EVIDENCE_ITEMS
        )
        total_budget = 12_800
        excerpt_limit = min(3600, max(750, total_budget // max(1, len(selected_cits))))
        evidence_items: list[dict[str, str]] = []
        checked_citations = 0
        for c in selected_cits:
            raw_content = _citation_text(c)
            excerpt = raw_content[:excerpt_limit]
            if len(raw_content) <= excerpt_limit:
                checked_citations += 1
            evidence_items.append(
                {
                    "label": str(c.get("label", "")),
                    "excerpt": excerpt,
                }
            )

        # Strict fail-loud: let RateLimitError / ExternalServiceError bubble to caller
        s1_scores = await self.judge.verify_answer_and_citations(
            question=question,
            evidence_items=evidence_items,
            answer=answer,
            has_matched_citations=(code_res.matched_count > 0 and not code_res.unmatched_labels),
        )
        coverage = VerificationCoverage(
            checked=checked_citations,
            total=len(citations),
            answer_checked_chars=s1_scores.answer_checked_chars,
            answer_total_chars=s1_scores.answer_total_chars,
        )

        if code_res.unmatched_labels:
            status = "caution"
            final_risk = max(s1_scores.risk, 0.75)
            reason = "Phát hiện trích dẫn chưa khớp với bằng chứng đã tìm: " + ", ".join(
                code_res.unmatched_labels[:3]
            )
        elif s1_scores.risk >= active_risk:
            status = "caution"
            final_risk = s1_scores.risk
            reason = "System One cảnh báo một phần khẳng định chưa đủ căn cứ vững chắc."
        elif not coverage.is_complete:
            status = "caution"
            final_risk = s1_scores.risk
            reason = (
                "Mới đối chiếu một phần: "
                f"đã kiểm ngữ nghĩa {coverage.checked}/{coverage.total} trích dẫn "
                f"và {coverage.answer_checked_chars}/{coverage.answer_total_chars} "
                "ký tự câu trả lời."
            )
        else:
            status = "verified"
            final_risk = s1_scores.risk
            reason = "Đã kiểm tra trích dẫn & xác minh bằng chứng (System One)."

        await self.store.log_system_one_telemetry(
            session_id=session_id,
            query=question,
            gate="chot3_verifier",
            model=s1_scores.model,
            candidate_count=1,
            accepted_count=1 if status == "verified" else 0,
            conflicting_count=0,
            rejected_count=0 if status == "verified" else 1,
            latency_ms=s1_scores.latency_ms,
            metadata={
                "status": status,
                "risk": final_risk,
                "unmatched_citations": code_res.unmatched_labels,
                "coverage": coverage.to_dict(),
            },
        )

        return VerificationReport(
            status=status,
            risk=final_risk,
            reason=reason,
            code_check=code_res,
            s1_scores=s1_scores,
            coverage=coverage,
        )
