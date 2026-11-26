"""Golden evaluation dataset loader, deterministic scorer, and Baseline vs MyRAG runner."""

from myrag.eval.dataset import GOLDEN_DATASET_PATH, GoldenCase, load_golden_dataset
from myrag.eval.harness import EvalReport, run_golden_eval
from myrag.eval.scorer import CaseOutcome, CaseResult, score_case

__all__ = [
    "CaseOutcome",
    "CaseResult",
    "EvalReport",
    "GOLDEN_DATASET_PATH",
    "GoldenCase",
    "load_golden_dataset",
    "run_golden_eval",
    "score_case",
]
