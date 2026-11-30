"""Chat session CRUD and real-time SSE RAG streaming endpoints."""

import json
from collections.abc import AsyncIterator
from typing import Any, Literal

from fastapi import APIRouter, Depends, status
from fastapi.responses import StreamingResponse
from loguru import logger
from pydantic import BaseModel, Field

from myrag.api.dependencies import AppContainer, get_container
from myrag.api.schemas import (
    ChatStreamRequest,
    MessageResponse,
    SessionCreate,
    SessionResponse,
    SessionUpdate,
)
from myrag.exceptions import InvalidInputError, MyRAGError, format_user_error
from myrag.rag.citation_ref import resolve_citation

router = APIRouter(prefix="/api/chat", tags=["chat"])


class ResolveCitationRequest(BaseModel):
    """Turn-scoped citation resolution request (never grants Vault file access)."""

    label: str = Field(default="", max_length=500)
    citations: list[dict[str, Any]] = Field(default_factory=list)


class ResolveCitationResponse(BaseModel):
    """Structured outcome returned by the common citation resolver."""

    state: Literal["resolved", "ambiguous", "invalid"]
    indices: list[int]
    primary_index: int | None
    evidence_refs: list[dict[str, Any]]
    parsed: dict[str, Any] | None = None
    reason: str = ""


def _format_sse(event: str, data: dict[str, object]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.get("/sessions", response_model=list[SessionResponse])
async def list_sessions(
    container: AppContainer = Depends(get_container),
) -> list[SessionResponse]:
    rows = await container.store.list_sessions()
    return [SessionResponse(**row) for row in rows]


@router.post("/sessions", response_model=SessionResponse, status_code=status.HTTP_201_CREATED)
async def create_session(
    payload: SessionCreate,
    container: AppContainer = Depends(get_container),
) -> SessionResponse:
    row = await container.store.create_session(
        title=payload.title,
        collections=payload.collections,
    )
    return SessionResponse(**row)


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_session(
    session_id: str,
    container: AppContainer = Depends(get_container),
) -> None:
    await container.store.delete_session(session_id)


@router.patch("/sessions/{session_id}", response_model=SessionResponse)
async def update_session(
    session_id: str,
    payload: SessionUpdate,
    container: AppContainer = Depends(get_container),
) -> SessionResponse:
    await container.store.get_session(session_id)
    clean_title = payload.title.strip() if payload.title is not None else None
    if clean_title is not None and not clean_title:
        raise InvalidInputError("Session title must not be empty")
    await container.store.update_session(
        session_id,
        title=clean_title,
        collections=payload.collections,
    )
    updated = await container.store.get_session(session_id)
    return SessionResponse(**updated)


@router.get("/sessions/{session_id}/messages", response_model=list[MessageResponse])
async def list_session_messages(
    session_id: str,
    container: AppContainer = Depends(get_container),
) -> list[MessageResponse]:
    await container.store.get_session(session_id)
    rows = await container.store.list_messages(session_id)
    return [MessageResponse(**row) for row in rows]


class ChatAttemptResponse(BaseModel):
    id: str
    session_id: str
    query: str
    status: Literal["unresolved"]
    created_at: str
    assistant_message_id: str | None


@router.get("/sessions/{session_id}/unresolved-attempts", response_model=list[ChatAttemptResponse])
async def list_unresolved_attempts(
    session_id: str,
    container: AppContainer = Depends(get_container),
) -> list[ChatAttemptResponse]:
    """Unresolved includes active requests; it does not prove a provider was contacted."""
    await container.store.get_session(session_id)
    rows = await container.store.list_unresolved_chat_attempts(session_id)
    return [ChatAttemptResponse(**row) for row in rows]


@router.post("/stream")
async def stream_chat(
    payload: ChatStreamRequest,
    container: AppContainer = Depends(get_container),
) -> StreamingResponse:
    """Stream UnifiedChatRAG events (`status`, `token`, `citations`, `done`, `error`) over SSE."""
    await container.store.get_session(payload.session_id)

    async def event_generator() -> AsyncIterator[str]:
        try:
            attempt_id = await container.store.create_chat_attempt(
                payload.session_id, payload.query
            )
            yield _format_sse("attempt", {"attempt_id": attempt_id})
            async for evt in container.chat_rag.stream_answer(
                session_id=payload.session_id,
                user_query=payload.query,
                collections=payload.collections,
                file_ids=payload.file_ids,
            ):
                if evt.event == "done" and isinstance(evt.data.get("message_id"), str):
                    await container.store.complete_chat_attempt(
                        attempt_id, str(evt.data["message_id"])
                    )
                yield _format_sse(evt.event, evt.data)
        except MyRAGError as exc:
            logger.opt(exception=exc).error(
                "Chat stream failed [{}] (session={}): {}",
                exc.error_code,
                payload.session_id,
                exc,
            )
            yield _format_sse(
                "error",
                {"detail": format_user_error(exc), "error_code": exc.error_code},
            )
        except Exception as exc:
            logger.opt(exception=exc).error(
                "Unexpected chat stream error (session={}): {}",
                payload.session_id,
                exc,
            )
            yield _format_sse(
                "error",
                {"detail": format_user_error(exc), "error_code": "internal_error"},
            )

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/resolve-citation", response_model=ResolveCitationResponse)
async def resolve_turn_citation(payload: ResolveCitationRequest) -> ResolveCitationResponse:
    """Resolve an inline citation label strictly against the current turn's evidence."""
    res = resolve_citation(payload.label, payload.citations)
    return ResolveCitationResponse(
        state=res.state,
        indices=res.indices,
        primary_index=res.primary_index,
        evidence_refs=res.evidence_refs,
        parsed=res.parsed.to_dict(),
        reason=res.reason,
    )
