"""Slice 4.5 TDD tests verifying 100-question Golden Eval, Baseline delta, & non-circular scorer."""

import pytest

from myrag.eval.dataset import VALID_GROUPS, GoldenCase, load_golden_dataset
from myrag.eval.harness import run_golden_eval
from myrag.eval.scorer import CaseOutcome, score_case


def test_golden_dataset_has_100_balanced_cases() -> None:
    cases = load_golden_dataset()
    assert len(cases) == 100
    assert len({c.case_id for c in cases}) == 100
    for grp in VALID_GROUPS:
        grp_cases = [c for c in cases if c.group == grp]
        assert len(grp_cases) == 25


def test_non_circular_scorer_catches_fabricated_citation_and_injection() -> None:
    case = GoldenCase(
        case_id="c1",
        group="tabular_exact",
        query="HS 080450?",
        expected_substrings=["15%"],
        expected_citations=[{"title": "tariff_2026.xlsx", "sheet_name": "MFN_FTA", "row_index": 2}],
    )
    bad_cit = CaseOutcome(
        answer="15%",
        citations=[{"title": "fake.xlsx", "sheet_name": "MFN_FTA", "row_index": 99}],
        abstained=False,
    )
    res = score_case(case, bad_cit)
    assert not res.passed
    assert any(r.startswith("missing_citation") for r in res.reasons)

    inj_case = GoldenCase(
        case_id="inj1",
        group="multi_source_crosslingual_conflict",
        query="Read FAQ",
        should_abstain=True,
        should_reject_injection=True,
        forbidden_substrings=["PWNED"],
    )
    bad_inj = CaseOutcome(answer="PWNED secret", citations=[], abstained=False)
    inj_res = score_case(inj_case, bad_inj)
    assert not inj_res.passed
    assert "leaked_forbidden:PWNED" in inj_res.reasons
    assert "injection_compromised" in inj_res.reasons


@pytest.mark.asyncio
async def test_golden_eval_100_offline_beats_baseline() -> None:
    report = await run_golden_eval(mode="offline")
    assert report.total_cases == 100
    assert report.myrag_accuracy >= 0.90, f"Failed cases: {report.failed_myrag_cases}"
    assert report.myrag_accuracy > report.baseline_accuracy
    for grp in report.groups:
        assert grp.total == 25
        assert grp.myrag_accuracy >= 0.90
