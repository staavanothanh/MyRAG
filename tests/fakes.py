"""Deterministic fake AI adapters for fast offline integration testing."""

import hashlib
import math
from collections.abc import AsyncIterator, Callable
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
    """Deterministic streaming, text completion, and vision fake tracking call counts."""

    def __init__(
        self,
        reply_tokens: list[str] | None = None,
        *,
        sql_response: str | None = None,
        vision_response: str = "## Scanned OCR Content\nVerified text from page image.",
    ) -> None:
        self.reply_tokens = reply_tokens or ["Kết quả ", "kiểm tra [policy.md | Dòng 1-4]."]
        self.sql_response = sql_response
        self.vision_response = vision_response
        self.calls: list[list[dict[str, str]]] = []
        self.vision_calls: list[tuple[str, int]] = []

    async def complete(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.0,
        max_tokens: int = 1536,
        reasoning_enabled: bool | None = None,
    ) -> str:
        self.calls.append(messages)
        if self.sql_response is not None and any(
            "DuckDB SQL" in m.get("content", "") for m in messages
        ):
            return self.sql_response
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

    async def complete_with_image(
        self,
        prompt: str,
        image_bytes: bytes,
        *,
        mime_type: str = "image/png",
        max_tokens: int = 4096,
    ) -> str:
        self.vision_calls.append((prompt, len(image_bytes)))
        return self.vision_response


class FakeSystemOneAdapter(SystemOneAdapter):
    """Configurable System One fake simulating noul + choice across Chốt 1/2/3 & Image Screen."""

    def __init__(
        self,
        scorer: Callable[[dict[str, Any], dict[str, dict[str, str]]], dict[str, float]]
        | None = None,
        *,
        model: str = "fake/clef-flash",
    ) -> None:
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
            return dict(self._scorer(state, questions))

        if "contains_informational_visual" in questions:
            return {"contains_informational_visual": 0.90}

        if "supported" in questions and "citation_supports_claim" in questions:
            return {
                "answerable": 0.95,
                "declines": 0.05,
                "supported": 0.92,
                "citation_supports_claim": 0.93,
            }

        if "node_likely_contains_answer" in questions:
            node = state.get("node") or {}
            haystack = (
                f"{node.get('doc_title', '')} {node.get('section_path', '')} "
                f"{node.get('summary', '')}"
            ).lower()
            q_words = [w for w in str(state.get("query", "")).lower().split() if len(w) >= 3]
            matched = any(w in haystack for w in q_words) if q_words else True
            return {"node_likely_contains_answer": 0.90 if matched else 0.15}

        if "needs_retrieval" in questions:
            return {
                "needs_retrieval": 0.92,
                "query_ambiguous": 0.05,
                "prefers_tabular_lookup": 0.10,
                "prefers_structured_tree": 0.10,
                "needs_text_chunks": 0.90,
            }

        if "contradicts_claim" in questions:
            return {"contradicts_claim": 0.05, "supersedes_by_date_or_authority": 0.05}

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
