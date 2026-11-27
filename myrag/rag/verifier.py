"""Deep module for System One Chốt 3: $0 citation check + groundedness verification."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from myrag.ai.system_one import Chot3JudgeScores, SystemOneJudge
from myrag.db.store import LocalStore

# Match bracketed citations like [doc.pdf | Trang 3] without matching markdown links [text](url)
_BRACKET_CIT_RE = re.compile(r"\[([^\]\n]{3,160})\](?!\()")


@dataclass(slots=True)
class CodeCheckResult:
    """Deterministic $0 verification of inline citations against retrieved evidence."""

    cited_count: int
    matched_count: int
    unmatched_labels: list[str]


@dataclass(slots=True)
class VerificationReport:
    """Final Chốt 3 status emitted via SSE `verification` event and persisted."""

    status: str  # "verified" | "caution"
    risk: float
    reason: str
    code_check: CodeCheckResult
    s1_scores: Chot3JudgeScores | None = None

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
        return payload


def check_inline_citations(answer: str, citations: list[dict[str, Any]]) -> CodeCheckResult:
    """Check inline `[Title | Location]` tags in `answer` against actual `citations`."""
    raw_brackets = _BRACKET_CIT_RE.findall(answer)
    # Only evaluate brackets that look like source citations (contain `|` or `.ext`)
    cit_candidates = [
        b.strip()
        for b in raw_brackets
        if "|" in b
        or any(ext in b.lower() for ext in (".pdf", ".md", ".txt", ".docx", ".xlsx", ".csv"))
    ]
    if not cit_candidates:
        return CodeCheckResult(cited_count=0, matched_count=0, unmatched_labels=[])

    known_labels = {str(c.get("label", "")).strip().lower() for c in citations}
    known_titles = {str(c.get("title", "")).strip().lower() for c in citations}

    matched = 0
    unmatched: list[str] = []
    for raw_cit in cit_candidates:
        low = raw_cit.lower()
        if low in known_labels:
            matched += 1
            continue
        title_part = raw_cit.split("|", 1)[0].strip().lower()
        if title_part in known_titles:
            # Verify any cited page or row number exists for that title if numbers are given
            nums_in_cit = re.findall(r"\b\d+\b", raw_cit.split("|", 1)[1] if "|" in raw_cit else "")
            matching_rows = [
                c for c in citations if str(c.get("title", "")).strip().lower() == title_part
            ]
            if not nums_in_cit or any(
                any(
                    num
                    in {
                        str(c.get("page_start")),
                        str(c.get("page_end")),
                        str(c.get("line_start")),
                        str(c.get("line_end")),
                        str(c.get("row_index")),
                        *re.findall(r"\b\d+\b", str(c.get("label", ""))),
                    }
                    for num in nums_in_cit
                )
                for c in matching_rows
            ):
                matched += 1
                continue
        unmatched.append(raw_cit)

    return CodeCheckResult(
        cited_count=len(cit_candidates),
        matched_count=matched,
        unmatched_labels=unmatched,
    )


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
        tabular_cits = [c for c in citations if c.get("source_type") == "tabular"][:8]
        chunk_cits = [c for c in citations if c.get("source_type") != "tabular"][:16]
        balanced_cits = [*tabular_cits, *chunk_cits][:16]
        total_budget = 12_800
        excerpt_limit = min(3600, max(750, total_budget // max(1, len(balanced_cits))))
        evidence_items = [
            {
                "label": str(c.get("label", "")),
                "excerpt": str(c.get("content", ""))[:excerpt_limit],
            }
            for c in balanced_cits
        ]

        # Strict fail-loud: let RateLimitError / ExternalServiceError bubble to caller
        s1_scores = await self.judge.verify_answer_and_citations(
            question=question,
            evidence_items=evidence_items,
            answer=answer,
            has_matched_citations=(code_res.matched_count > 0 and not code_res.unmatched_labels),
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
            },
        )

        return VerificationReport(
            status=status,
            risk=final_risk,
            reason=reason,
            code_check=code_res,
            s1_scores=s1_scores,
        )
