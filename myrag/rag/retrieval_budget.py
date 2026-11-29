"""Explicit limits for retrieval inventories."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class RetrievalBudget:
    """Maximum number of sheets presented to the planner in one call."""

    max_planner_sheets: int = 256

    def __post_init__(self) -> None:
        if self.max_planner_sheets < 1:
            raise ValueError("max_planner_sheets must be positive")
