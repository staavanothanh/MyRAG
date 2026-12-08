"""Chat session CRUD and real-time SSE RAG streaming endpoints."""

import json
from collections.abc import AsyncIterator
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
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
from myrag.rag.pinned_evidence import PinnedEvidenceBundle, rehydrate_pinned_evidence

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
    mode: Literal["chat", "search"] | None = Query(default=None),
    container: AppContainer = Depends(get_container),
) -> list[SessionResponse]:
    rows = await container.store.list_sessions(mode=mode)
    return [SessionResponse(**row) for row in rows]


@router.post("/sessions", response_model=SessionResponse, status_code=status.HTTP_201_CREATED)
async def create_session(
    payload: SessionCreate,
    container: AppContainer = Depends(get_container),
) -> SessionResponse:
    row = await container.store.create_session(
        title=payload.title,
        collections=payload.collections,
        mode=payload.mode,
        source_session_id=payload.source_session_id,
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
    if len(rows) > 100:
        raise HTTPException(
            status_code=409, detail="Too many unresolved attempts; use paginated endpoint"
        )
    return [ChatAttemptResponse(**row) for row in rows]


class ChatAttemptCursor(BaseModel):
    created_at: str
    id: str


class ChatAttemptPage(BaseModel):
    items: list[ChatAttemptResponse]
    next_cursor: ChatAttemptCursor | None


@router.get("/sessions/{session_id}/unresolved-attempts/page", response_model=ChatAttemptPage)
async def list_unresolved_attempts_page(
    session_id: str,
    limit: int = Query(default=100, ge=1, le=100),
    before_created_at: str | None = Query(default=None, min_length=1, max_length=64),
    before_id: str | None = Query(default=None, min_length=1, max_length=64),
    container: AppContainer = Depends(get_container),
) -> ChatAttemptPage:
    """Keyset pagination, newest first; cursors are exclusive and scoped to this session."""
    if (before_created_at is None) != (before_id is None):
        raise HTTPException(status_code=422, detail="Both cursor fields are required")
    await container.store.get_session(session_id)
    before = (before_created_at, before_id) if before_created_at and before_id else None
    rows = await container.store.list_unresolved_chat_attempts(session_id, limit + 1, before)
    items = rows[:limit]
    cursor = None
    if len(rows) > limit:
        cursor = ChatAttemptCursor(created_at=items[-1]["created_at"], id=items[-1]["id"])
    return ChatAttemptPage(items=[ChatAttemptResponse(**row) for row in items], next_cursor=cursor)


@router.post("/stream")
async def stream_chat(
    payload: ChatStreamRequest,
    container: AppContainer = Depends(get_container),
) -> StreamingResponse:
    """Stream UnifiedChatRAG events (`status`, `token`, `citations`, `done`, `error`) over SSE."""
    session = await container.store.get_session(payload.session_id)
    if session.get("mode", "chat") != "chat":
        raise InvalidInputError(
            "Không thể gửi tin nhắn AI trong phiên Tra cứu.",
            error_code="invalid_session_mode",
        )

    prehydrated_pinned: PinnedEvidenceBundle | None = None
    if payload.pinned_evidence:
        prehydrated_pinned = await rehydrate_pinned_evidence(
            store=container.store,
            tabular_store=container.tabular_store,
            refs=payload.pinned_evidence,
        )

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
                pinned_evidence=payload.pinned_evidence,
                pinned_scope_mode=payload.pinned_scope_mode,
                prehydrated_pinned=prehydrated_pinned,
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
