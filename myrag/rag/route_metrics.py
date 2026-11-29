"""Per-request monotonic timings, separate from model-call telemetry."""

from collections.abc import Callable
from dataclasses import dataclass, field
from time import perf_counter
from typing import Any


@dataclass
class RouteTrace:
    """Accumulate routing measurements without keeping user text or document content."""

    clock: Callable[[], float] = field(default=perf_counter, repr=False)
    chot1_action: str | None = None
    chot1_route: str | None = None
    executed_action: str | None = None
    executed_route: str | None = None
    planner_calls: int = 0
    planner_latency_ms: float = 0.0
    planner_used: bool = False
    citation_count: int = 0
    citation_payload_bytes: int = 0
    started_at: float = field(init=False)
    ttft_ms: float | None = None

    def __post_init__(self) -> None:
        self.started_at = self.clock()

    def mark_first_token(self) -> None:
        """Call only for nonempty answer text, never for status events."""
        if self.ttft_ms is None:
            self.ttft_ms = max(0.0, (self.clock() - self.started_at) * 1000)

    def finish(self, *, outcome: str) -> dict[str, Any]:
        """Missing timings remain null rather than fabricated zero-latency samples."""
        return {
            "chot1_action": self.chot1_action,
            "chot1_route": self.chot1_route,
            "executed_action": self.executed_action,
            "executed_route": self.executed_route,
            "planner_calls": self.planner_calls,
            "planner_latency_ms": round(self.planner_latency_ms, 2),
            "planner_wasted_calls": (
                self.planner_calls
                if not self.planner_used and self.executed_action != "retrieve"
                else 0
            ),
            "ttft_ms": None if self.ttft_ms is None else round(self.ttft_ms, 2),
            "total_latency_ms": round(max(0.0, (self.clock() - self.started_at) * 1000), 2),
            "outcome": outcome,
            "citation_count": self.citation_count,
            "citation_payload_bytes": self.citation_payload_bytes,
        }
