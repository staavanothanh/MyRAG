"""System Two LLM adapter seam and OpenAI-compatible streaming client (Role 1)."""

import base64
import json
from collections.abc import AsyncIterator
from typing import Any, Protocol

import httpx
from loguru import logger

from myrag.exceptions import ConfigurationError, ExternalServiceError, RateLimitError
from myrag.utils.text_utils import clean_thinking_content, extract_text_content


class LLMAdapter(Protocol):
    """Protocol implemented by System Two LLM providers."""

    async def complete(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.0,
        max_tokens: int = 1536,
        reasoning_enabled: bool | None = None,
    ) -> str:
        """Run a non-streaming chat completion."""
        ...

    def stream_complete(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.0,
        max_tokens: int = 1536,
        reasoning_enabled: bool | None = None,
    ) -> AsyncIterator[str]:
        """Yield streamed assistant text tokens."""
        ...

    async def complete_with_image(
        self,
        prompt: str,
        image_bytes: bytes,
        *,
        mime_type: str = "image/png",
        max_tokens: int = 4096,
    ) -> str:
        """Run a multimodal vision completion with deterministic non-reasoning settings."""
        ...


class _StreamThinkStripper:
    """Incremental filter suppressing `<think>...</think>` reasoning spans in SSE streams."""

    def __init__(self) -> None:
        self._buf = ""
        self._in_think = False

    def feed(self, chunk: str) -> str:
        if not chunk:
            return ""
        self._buf += chunk
        out: list[str] = []
        while self._buf:
            if self._in_think:
                end_idx = self._buf.find("</think>")
                if end_idx == -1:
                    if len(self._buf) > 16:
                        self._buf = self._buf[-8:]
                    break
                self._buf = self._buf[end_idx + len("</think>") :]
                self._in_think = False
            else:
                start_idx = self._buf.find("<think>")
                if start_idx == -1:
                    keep_tail = 0
                    for i in range(1, min(len("<think>"), len(self._buf) + 1)):
                        if "<think>".startswith(self._buf[-i:]):
                            keep_tail = i
                    emit_end = len(self._buf) - keep_tail
                    if emit_end > 0:
                        out.append(self._buf[:emit_end])
                        self._buf = self._buf[emit_end:]
                    break
                if start_idx > 0:
                    out.append(self._buf[:start_idx])
                self._buf = self._buf[start_idx + len("<think>") :]
                self._in_think = True
        return "".join(out)

    def flush(self) -> str:
        if self._in_think:
            self._buf = ""
            return ""
        rem = self._buf
        self._buf = ""
        return rem


class OpenAICompatLLMAdapter:
    """OpenAI-compatible `/chat/completions` adapter configured with Role 1 credentials."""

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str,
        model: str,
        default_reasoning_enabled: bool = False,
        data_collection: str = "deny",
        timeout_seconds: float = 120.0,
    ) -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.default_reasoning_enabled = default_reasoning_enabled
        self.data_collection = data_collection
        self.timeout_seconds = timeout_seconds

    def _build_payload(
        self,
        messages: list[dict[str, Any]],
        *,
        temperature: float,
        max_tokens: int,
        reasoning_enabled: bool | None,
        stream: bool,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": stream,
        }
        use_reasoning = (
            self.default_reasoning_enabled if reasoning_enabled is None else reasoning_enabled
        )
        if "openrouter.ai" in self.base_url.lower():
            payload["reasoning"] = {"enabled": use_reasoning}
            if self.data_collection == "deny":
                payload["provider"] = {"data_collection": "deny"}
        return payload

    def _headers(self) -> dict[str, str]:
        if not self.api_key:
            raise ConfigurationError("LLM_API_KEY is not configured")
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    async def complete(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.0,
        max_tokens: int = 1536,
        reasoning_enabled: bool | None = None,
    ) -> str:
        payload = self._build_payload(
            messages,
            temperature=temperature,
            max_tokens=max_tokens,
            reasoning_enabled=reasoning_enabled,
            stream=False,
        )
        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            try:
                resp = await client.post(
                    f"{self.base_url}/chat/completions",
                    headers=self._headers(),
                    json=payload,
                )
            except httpx.HTTPError as exc:
                logger.error("LLM completion request failed (model={}): {}", self.model, exc)
                raise ExternalServiceError(f"LLM completion failed: {exc}") from exc

        if resp.status_code == 429:
            logger.error("LLM HTTP 429 rate limit (model={}): {}", self.model, resp.text[:500])
            raise RateLimitError("LLM rate limit exceeded (HTTP 429)")
        if resp.status_code >= 400:
            logger.error(
                "LLM completion HTTP {} (model={}): {}",
                resp.status_code,
                self.model,
                resp.text[:1000],
            )
            raise ExternalServiceError(f"LLM HTTP {resp.status_code}: {resp.text[:250]}")

        try:
            content = resp.json()["choices"][0]["message"].get("content")
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise ExternalServiceError(f"Malformed LLM completion response: {exc}") from exc
        return clean_thinking_content(extract_text_content(content)).strip()

    async def stream_complete(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.0,
        max_tokens: int = 1536,
        reasoning_enabled: bool | None = None,
    ) -> AsyncIterator[str]:
        payload = self._build_payload(
            messages,
            temperature=temperature,
            max_tokens=max_tokens,
            reasoning_enabled=reasoning_enabled,
            stream=True,
        )
        stripper = _StreamThinkStripper()
        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            try:
                async with client.stream(
                    "POST",
                    f"{self.base_url}/chat/completions",
                    headers=self._headers(),
                    json=payload,
                ) as resp:
                    if resp.status_code == 429:
                        body = await resp.aread()
                        logger.error(
                            "LLM stream HTTP 429 rate limit (model={}): {}",
                            self.model,
                            body.decode("utf-8", "ignore")[:500],
                        )
                        raise RateLimitError("LLM rate limit exceeded (HTTP 429)")
                    if resp.status_code >= 400:
                        body = await resp.aread()
                        body_text = body.decode("utf-8", "ignore")
                        logger.error(
                            "LLM stream HTTP {} (model={}): {}",
                            resp.status_code,
                            self.model,
                            body_text[:1000],
                        )
                        raise ExternalServiceError(
                            f"LLM HTTP {resp.status_code}: {body_text[:250]}"
                        )

                    async for line in resp.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        data_str = line[5:].strip()
                        if data_str == "[DONE]":
                            break
                        try:
                            event = json.loads(data_str)
                            delta = event["choices"][0].get("delta", {})
                            piece = extract_text_content(delta.get("content"))
                        except (json.JSONDecodeError, KeyError, IndexError, TypeError):
                            continue
                        cleaned = stripper.feed(piece)
                        if cleaned:
                            yield cleaned
            except httpx.HTTPError as exc:
                logger.error("LLM stream request failed (model={}): {}", self.model, exc)
                raise ExternalServiceError(f"LLM stream failed: {exc}") from exc

        tail = stripper.flush()
        if tail:
            yield tail

    async def complete_with_image(
        self,
        prompt: str,
        image_bytes: bytes,
        *,
        mime_type: str = "image/png",
        max_tokens: int = 4096,
    ) -> str:
        """Vision OCR/chart extraction with OpenRouter DeepSeek reasoning explicitly disabled."""
        b64 = base64.b64encode(image_bytes).decode("ascii")
        messages: list[dict[str, Any]] = [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{b64}"}},
                ],
            }
        ]
        payload = self._build_payload(
            messages,
            temperature=0.0,
            max_tokens=max_tokens,
            reasoning_enabled=False,
            stream=False,
        )
        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            try:
                resp = await client.post(
                    f"{self.base_url}/chat/completions",
                    headers=self._headers(),
                    json=payload,
                )
            except httpx.HTTPError as exc:
                logger.error("LLM Vision request failed (model={}): {}", self.model, exc)
                raise ExternalServiceError(f"Vision completion failed: {exc}") from exc

        if resp.status_code == 429:
            logger.error(
                "LLM Vision HTTP 429 rate limit (model={}): {}", self.model, resp.text[:500]
            )
            raise RateLimitError("LLM Vision rate limit exceeded (HTTP 429)")
        if resp.status_code >= 400:
            logger.error(
                "LLM Vision HTTP {} (model={}): {}",
                resp.status_code,
                self.model,
                resp.text[:1000],
            )
            raise ExternalServiceError(f"LLM Vision HTTP {resp.status_code}: {resp.text[:250]}")

        try:
            content = resp.json()["choices"][0]["message"].get("content")
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise ExternalServiceError(f"Malformed Vision response: {exc}") from exc
        return clean_thinking_content(extract_text_content(content)).strip()
