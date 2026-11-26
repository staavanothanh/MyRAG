"""Pydantic v2 API request and response schemas."""

from typing import Any

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: str
    db_ok: bool
    vault_dir: str
    vault_exists: bool
    file_count: int
    chunk_count: int
    session_count: int
    llm_model: str
    system_one_model: str
    embedding_model: str


class SyncResponse(BaseModel):
    added: int
    updated: int
    deleted: int
    unchanged: int
    skipped: int
    errors: list[str]
    duration_ms: float


class VaultFileItem(BaseModel):
    id: str
    rel_path: str
    collection: str
    title: str
    file_ext: str
    size_bytes: int
    track: str
    status: str
    status_message: str
    chunk_count: int
    indexed_at: str


class VaultCollectionGroup(BaseModel):
    name: str
    file_count: int
    chunk_count: int
    files: list[VaultFileItem]


class VaultTreeResponse(BaseModel):
    collections: list[VaultCollectionGroup]
    total_files: int
    total_chunks: int
    last_indexed_at: str | None


class ChunkDetailResponse(BaseModel):
    id: int
    file_id: str
    rel_path: str
    title: str
    collection: str
    chunk_index: int
    content: str
    token_count: int
    page_start: int | None
    page_end: int | None
    section_path: str
    line_start: int | None
    line_end: int | None
    page_image_url: str | None = None


class TabularPreviewResponse(BaseModel):
    file_id: str
    sheet_name: str
    table_name: str
    highlight_row: int | None = None
    columns: list[str]
    rows: list[dict[str, Any]]


class SessionCreate(BaseModel):
    title: str = Field(default="Cuộc trò chuyện mới", min_length=1, max_length=200)
    collections: list[str] = Field(default_factory=list)


class SessionResponse(BaseModel):
    id: str
    title: str
    collections: list[str]
    created_at: str
    updated_at: str


class MessageResponse(BaseModel):
    id: str
    session_id: str
    role: str
    content: str
    citations: list[dict[str, Any]]
    metadata: dict[str, Any]
    created_at: str


class ChatStreamRequest(BaseModel):
    session_id: str = Field(min_length=1)
    query: str = Field(min_length=1, max_length=8000)
    collections: list[str] | None = None


class S1ThresholdsSchema(BaseModel):
    injection: float = Field(default=0.65, ge=0.0, le=1.0)
    relevance: float = Field(default=0.30, ge=0.0, le=1.0)
    evidence: float = Field(default=0.30, ge=0.0, le=1.0)
    contradiction: float = Field(default=0.50, ge=0.0, le=1.0)


class SettingsResponse(BaseModel):
    llm_model: str
    llm_optional_free_model: str
    llm_base_url: str
    llm_key_configured: bool
    llm_reasoning_enabled: bool

    system_one_model: str
    decision_model_base_url: str
    decision_key_configured: bool

    embedding_model: str
    embedding_model_base_url: str
    embedding_key_configured: bool

    vault_dir: str
    index_dir: str
    chunk_size: int
    chunk_overlap: int
    memory_mode: str
    docs_update_mode: str
    daily_budget_usd: float
    openrouter_data_collection: str
    s1_thresholds: S1ThresholdsSchema


class SettingsUpdateRequest(BaseModel):
    memory_mode: str | None = Field(default=None, pattern="^(command_only|confirm|auto)$")
    docs_update_mode: str | None = Field(default=None, pattern="^(command_only|confirm)$")
    daily_budget_usd: float | None = Field(default=None, ge=0.0, le=1000.0)
    llm_reasoning_enabled: bool | None = None
    s1_thresholds: S1ThresholdsSchema | None = None
