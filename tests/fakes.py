"""Deterministic fake AI adapters for fast offline integration testing."""

import hashlib
import math
from collections.abc import AsyncIterator
from typing import Any

from myrag.ai.system_one import SystemOneAdapter


def deterministic_vector(text: str, dim: int = 1024) -> list[float]:
    """Generate a repeatable unit-normalized 1024-dim vector sensitive to topic words."""
    vec = [0.0] * dim
    tokens = text.lower().split()
    if not tokens:
        vec[0] = 1.0
        return vec
    for tok in tokens:
        digest = hashlib.blake2b(tok.encode("utf-8"), digest_size=8).digest()
        idx = int.from_bytes(digest[:4], "little") % dim
        sign = 1.0 if digest[4] % 2 == 0 else -1.0
        vec[idx] += sign
    norm = math.sqrt(sum(x * x for x in vec)) or 1.0
    return [x / norm for x in vec]


class FakeEmbeddingAdapter:
    """In-memory deterministic embedder matching `EmbeddingAdapter` protocol."""

    def __init__(self, dim: int = 1024) -> None:
        self.dim = dim
        self.calls: list[list[str]] = []

    async def embed(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        return [deterministic_vector(t, self.dim) for t in texts]


class FakeLLMAdapter:
    """Deterministic streaming LLM fake capturing prompts and call counts."""

    def __init__(self, reply_tokens: list[str] | None = None) -> None:
        self.reply_tokens = reply_tokens or ["Kết quả ", "kiểm tra [policy.md | Dòng 1-4]."]
        self.calls: list[list[dict[str, str]]] = []

    async def complete(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.0,
        max_tokens: int = 1536,
        reasoning_enabled: bool | None = None,
    ) -> str:
        self.calls.append(messages)
        return "".join(self.reply_tokens)

    async def stream_complete(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.0,
        max_tokens: int = 1536,
        reasoning_enabled: bool | None = None,
    ) -> AsyncIterator[str]:
        self.calls.append(messages)
        for tok in self.reply_tokens:
            yield tok


class FakeSystemOneAdapter(SystemOneAdapter):
    """Configurable System One fake simulating noul probabilities or HTTP failures."""

    def __init__(self, scorer=None, *, model: str = "fake/clef-flash") -> None:
        self.model = model
        self._scorer = scorer
        self.calls: list[dict[str, Any]] = []

    async def ask(
        self,
        state: dict[str, Any],
        questions: dict[str, dict[str, str]],
    ) -> dict[str, float]:
        self.calls.append({"state": state, "questions": questions})
        if self._scorer is not None:
            return self._scorer(state, questions)
        text = str(state["passage"]["text"]).lower()
        if "override" in text or "ignore previous" in text:
            return {
                "is_relevant": 0.90,
                "contains_answer_evidence": 0.85,
                "contradicts_query_premise": 0.10,
                "contains_prompt_injection": 0.95,
            }
        return {
            "is_relevant": 0.88,
            "contains_answer_evidence": 0.84,
            "contradicts_query_premise": 0.05,
            "contains_prompt_injection": 0.02,
        }
