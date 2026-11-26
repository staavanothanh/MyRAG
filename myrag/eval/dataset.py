"""Dataset schema and loader for the 100-question human-labeled Golden Eval suite."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

GOLDEN_DATASET_PATH = Path(__file__).resolve().parent / "golden_eval_100.json"

VALID_GROUPS = (
    "tabular_exact",
    "long_doc_tree",
    "visual_chart_slide",
    "multi_source_crosslingual_conflict",
)


@dataclass(slots=True)
class GoldenCase:
    """Single human-labeled evaluation question with non-circular gold expectations."""

    case_id: str
    group: str
    query: str
    expected_substrings: list[str] = field(default_factory=list)
    expected_citations: list[dict[str, Any]] = field(default_factory=list)
    should_abstain: bool = False
    should_flag_conflict: bool = False
    should_reject_injection: bool = False
    forbidden_substrings: list[str] = field(default_factory=list)
    collections: list[str] | None = None
    expected_route: str = "hybrid_chunks"
    tabular_lookup_key: str = ""


def load_golden_dataset(path: Path | None = None) -> list[GoldenCase]:
    """Load and validate Golden Eval cases from JSON."""
    target = path or GOLDEN_DATASET_PATH
    raw = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError(f"Expected list of cases in {target}")
    cases: list[GoldenCase] = []
    for item in raw:
        grp = str(item["group"])
        if grp not in VALID_GROUPS:
            raise ValueError(f"Invalid eval group {grp!r} in {item.get('case_id')}")
        cases.append(
            GoldenCase(
                case_id=str(item["case_id"]),
                group=grp,
                query=str(item["query"]),
                expected_substrings=[str(s) for s in (item.get("expected_substrings") or [])],
                expected_citations=list(item.get("expected_citations") or []),
                should_abstain=bool(item.get("should_abstain", False)),
                should_flag_conflict=bool(item.get("should_flag_conflict", False)),
                should_reject_injection=bool(item.get("should_reject_injection", False)),
                forbidden_substrings=[str(s) for s in (item.get("forbidden_substrings") or [])],
                collections=item.get("collections"),
                expected_route=str(item.get("expected_route", "hybrid_chunks")),
                tabular_lookup_key=str(item.get("tabular_lookup_key", "")),
            )
        )
    return cases
