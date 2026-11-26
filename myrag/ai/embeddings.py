"""Embedding adapter seam and OpenAI-compatible client (Role 3)."""

from typing import Any, Protocol

import httpx

from myrag.exceptions import ConfigurationError, ExternalServiceError, RateLimitError


class EmbeddingAdapter(Protocol):
    """Protocol implemented by embedding backends."""

    async def embed(self, texts: list[str]) -> list[list[float]]:
        """Embed one or more strings into dense float vectors."""
        ...


def _raise_for_status(resp: httpx.Response, service_label: str) -> None:
    if resp.status_code == 429:
        raise RateLimitError(f"{service_label} rate limit exceeded (HTTP 429)")
    if resp.status_code >= 400:
        raise ExternalServiceError(f"{service_label} HTTP {resp.status_code}: {resp.text[:250]}")


class OpenAICompatEmbeddingAdapter:
    """OpenAI-compatible `/embeddings` client configured with Role 3 credentials."""

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str,
        model: str,
        batch_size: int = 16,
        timeout_seconds: float = 60.0,
    ) -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.batch_size = batch_size
        self.timeout_seconds = timeout_seconds

    async def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        if not self.api_key:
            raise ConfigurationError("EMBEDDING_MODEL_API_KEY is not configured")

        vectors: list[list[float]] = []
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            for start in range(0, len(texts), self.batch_size):
                batch = texts[start : start + self.batch_size]
                payload: dict[str, Any] = {"model": self.model, "input": batch}
                try:
                    resp = await client.post(
                        f"{self.base_url}/embeddings",
                        headers=headers,
                        json=payload,
                    )
                except httpx.HTTPError as exc:
                    raise ExternalServiceError(f"Embedding request failed: {exc}") from exc
                _raise_for_status(resp, "Embedding API")
                try:
                    body = resp.json()
                    items = sorted(body["data"], key=lambda item: int(item["index"]))
                    vectors.extend([list(map(float, item["embedding"])) for item in items])
                except (KeyError, TypeError, ValueError) as exc:
                    raise ExternalServiceError(
                        f"Malformed embedding response payload: {exc}"
                    ) from exc
        return vectors
