"""Pydantic v2 API request and response schemas."""

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator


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
    scan_complete: bool | None = None
    outcome: str | None = None


class SyncJobStatusResponse(BaseModel):
    job_id: str
    status: str
    phase: str = ""
    current_file: str = ""
    processed_files: int = 0
    total_files: int = 0
    detail: str = ""
    result: SyncResponse | None = None
    error: str = ""
    started_at: str = ""
    updated_at: str = ""


class InspectionFileError(BaseModel):
    rel_path: str
    status: str


class KnowledgeInspectionResponse(BaseModel):
    checked_at: str
    last_sync_status: str | None
    last_sync_at: str | None
    last_sync_errors: list[str]
    scan_complete: bool
    root_accessible: bool
    scan_errors: list[str]
    scan_skipped: list[str]
    added: list[str]
    modified: list[str]
    deleted: list[str]
    pending_changes: int | None
    file_errors: list[InspectionFileError]
    unsupported: list[str]
    integrity: str
    compatibility: str
    conflict_coverage: str
    generation: str | None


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
    lifecycle_status: str = "active"
    effective_note: str = ""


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
    target_row: int | None = None
    total_rows: int = 0
    window_start: int | None = None
    window_end: int | None = None
    available_sheets: list[str] = Field(default_factory=list)
    columns: list[str]
    column_headers: dict[str, str] = Field(default_factory=dict)
    row_contexts: dict[str, str] = Field(default_factory=dict)
    rows: list[dict[str, Any]]


class PageMetaResponse(BaseModel):
    file_id: str
    page: int
    total_pages: int
    page_width: float
    page_height: float
    is_ocr: bool = False
    highlights: list[list[float]] = Field(default_factory=list)


class ChunkContextResponse(BaseModel):
    file_id: str
    title: str
    rel_path: str
    file_ext: str
    total_chunks: int
    target_chunk_id: int
    target_chunk_index: int
    window_start: int
    window_end: int
    chunks: list[ChunkDetailResponse]


class HistoricalCitationPreviewResponse(BaseModel):
    verified: bool = False
    generation: str | None = None
    file_id: str | None = None
    chunk_id: int | None = None
    content: str | None = None
    page_image_url: str | None = None
    total_pages: int | None = None
    tabular_preview: TabularPreviewResponse | None = None
    reason: str | None = None


class SessionCreate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    collections: list[str] = Field(default_factory=list)
    mode: Literal["chat", "search"] = "chat"
    source_session_id: str | None = Field(default=None, max_length=128)


class SessionUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    collections: list[str] | None = None


class SessionResponse(BaseModel):
    id: str
    title: str
    collections: list[str]
    mode: Literal["chat", "search"] = "chat"
    source_session_id: str | None = None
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


class SearchRowCell(BaseModel):
    header: str
    value: str
    matched: bool = False


class LocalSearchHit(BaseModel):
    hit_id: str
    kind: Literal["tabular", "document"]
    file_id: str
    title: str
    collection: str
    rel_path: str
    score: float
    snippet: str
    matched_terms: list[str] = Field(default_factory=list)
    chunk_id: int | None = None
    page_start: int | None = None
    page_end: int | None = None
    section_path: str | None = None
    line_start: int | None = None
    line_end: int | None = None
    page_image_url: str | None = None
    sheet_name: str | None = None
    row_index: int | None = None
    matched_columns: list[str] | None = None
    row_cells: list[SearchRowCell] | None = None
    parent_context: str | None = None


class VaultSearchCounts(BaseModel):
    all: int
    tabular: int
    document: int


class VaultSearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    session_id: str | None = Field(default=None, min_length=1, max_length=128)
    collections: list[str] | None = None
    file_ids: list[str] | None = None
    source_kind: Literal["all", "tabular", "document"] = "all"
    limit: int = Field(default=40, ge=1, le=100)
    offset: int = Field(default=0, ge=0, le=500)
    save_to_history: bool = True
    bypass_cache: bool = False

    @field_validator("query")
    @classmethod
    def _validate_trimmed_query(cls, value: str) -> str:
        trimmed = value.strip()
        if not trimmed or len(trimmed) > 500:
            raise ValueError("query must be 1..500 non-whitespace characters")
        return trimmed


class VaultSearchResponse(BaseModel):
    query: str
    session_id: str | None = None
    matched_terms: list[str] = Field(default_factory=list)
    elapsed_ms: float
    engine: Literal["local_fts_duckdb"] = "local_fts_duckdb"
    counts: VaultSearchCounts
    results: list[LocalSearchHit] = Field(default_factory=list)


class PinnedEvidenceRef(BaseModel):
    kind: Literal["document", "tabular"]
    file_id: str = Field(min_length=1, max_length=128)
    chunk_id: int | None = Field(default=None, ge=1)
    sheet_name: str | None = Field(default=None, min_length=1, max_length=200)
    row_index: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def _validate_kind_fields(self) -> "PinnedEvidenceRef":
        if self.kind == "document":
            if self.chunk_id is None:
                raise ValueError("Document pinned_evidence requires chunk_id")
        elif self.kind == "tabular":
            if not self.sheet_name or not self.sheet_name.strip() or self.row_index is None:
                raise ValueError("Tabular pinned_evidence requires sheet_name and row_index")
            self.sheet_name = self.sheet_name.strip()
        return self


class ChatStreamRequest(BaseModel):
    session_id: str = Field(min_length=1)
    query: str = Field(min_length=1, max_length=8000)
    collections: list[str] | None = None
    file_ids: list[str] | None = None
    pinned_evidence: list[PinnedEvidenceRef] | None = Field(default=None, max_length=12)
    pinned_scope_mode: Literal["pinned_plus_retrieve", "pinned_files_only"] = "pinned_plus_retrieve"


class S1ThresholdsSchema(BaseModel):
    injection: float = Field(default=0.65, ge=0.0, le=1.0)
    relevance: float = Field(default=0.30, ge=0.0, le=1.0)
    evidence: float = Field(default=0.30, ge=0.0, le=1.0)
    contradiction: float = Field(default=0.50, ge=0.0, le=1.0)
    image_visual: float = Field(default=0.50, ge=0.0, le=1.0)
    needs_retrieval: float = Field(default=0.30, ge=0.0, le=1.0)
    query_ambiguous: float = Field(default=0.70, ge=0.0, le=1.0)
    verification_risk_max: float = Field(default=0.35, ge=0.0, le=1.0)
    tree_node: float = Field(default=0.30, ge=0.0, le=1.0)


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
    gdrive_configured: bool = False
    gdrive_folder_ids: list[str] = Field(default_factory=list)
    s1_thresholds: S1ThresholdsSchema


class SettingsUpdateRequest(BaseModel):
    memory_mode: str | None = Field(default=None, pattern="^(command_only|suggest|auto)$")
    docs_update_mode: str | None = Field(default=None, pattern="^(command_only|auto_detect)$")
    daily_budget_usd: float | None = Field(default=None, ge=0.0, le=1000.0)
    llm_reasoning_enabled: bool | None = None
    s1_thresholds: S1ThresholdsSchema | None = None


class MemoryItem(BaseModel):
    id: str
    memory_key: str
    content: str
    category: str
    source_session_id: str | None = None
    status: str
    superseded_by: str = ""
    created_at: str
    updated_at: str


class MemoryCreateRequest(BaseModel):
    content: str = Field(min_length=1, max_length=2000)
    memory_key: str = Field(default="", max_length=120)
    category: str = Field(default="general", max_length=60)


class MemoryUpdateRequest(BaseModel):
    content: str = Field(min_length=1, max_length=2000)
    category: str | None = Field(default=None, max_length=60)


class ConflictItem(BaseModel):
    id: str
    file_id_a: str
    file_id_b: str
    rel_path_a: str
    rel_path_b: str
    excerpt_a: str
    excerpt_b: str
    conflict_type: str
    description: str
    resolution_status: str
    resolution_action: str
    resolution_note: str
    s1_scores: dict[str, Any]
    created_at: str
    resolved_at: str | None = None


class ConflictResolveRequest(BaseModel):
    action: str = Field(pattern="^(keep_new_archive_old|keep_both_parallel|keep_old_ignore_new)$")
    note: str = Field(default="", max_length=500)


class DocsUpdateScanResponse(BaseModel):
    sync: SyncResponse
    new_conflicts: list[ConflictItem]
    total_pending_conflicts: int


class PendingDiffResponse(BaseModel):
    added: list[str]
    modified: list[str]
    deleted: list[str]
    version_pairs: list[dict[str, str]]
    total_changes: int


class GDriveStatusResponse(BaseModel):
    configured: bool
    folder_ids: list[str]
    states: list[dict[str, Any]]


class GDriveSyncResponse(BaseModel):
    folders_synced: int
    downloaded: int
    exported: int
    deleted: int
    unchanged: int
    errors: list[str]
    vault_sync: SyncResponse
    duration_ms: float


class DocumentTreeResponse(BaseModel):
    file_id: str
    rel_path: str
    collection: str
    title: str
    node_count: int
    max_depth: int
    tree: dict[str, Any]
    tree_file_rel_path: str
    indexed_at: str
    lifecycle_status: str = "active"


class SecurityPostureResponse(BaseModel):
    remote_access_mode: str
    app_password_configured: bool
    app_password_strong: bool
    cf_access_enabled: bool
    cf_access_configured: bool
    cf_allowed_emails_count: int
    rate_limit_rpm: int
    chat_rate_limit_rpm: int
    warnings: list[str]


class TelemetryGateStats(BaseModel):
    gate: str
    count: int
    p50_latency_ms: float
    p95_latency_ms: float
    avg_candidates: float
    accept_rate: float
    conflict_rate: float
    reject_rate: float


class TelemetrySummaryResponse(BaseModel):
    days: int
    total_calls: int
    gates: list[TelemetryGateStats]
    recent_rows: list[dict[str, Any]]
    active_thresholds: S1ThresholdsSchema
    recommended_thresholds: S1ThresholdsSchema
    diagnostics: list[str]


class CalibrationApplyResponse(BaseModel):
    applied_thresholds: S1ThresholdsSchema
    message: str


class PendingUpdateSchema(BaseModel):
    version: str
    notes: str = ""
    sha256: str = ""
    staged_at: str = ""
    source: str = "manifest"
    files_count: int = 0


class SystemVersionResponse(BaseModel):
    current_version: str
    manifest_configured: bool
    is_portable: bool
    pending_update: PendingUpdateSchema | None = None


class SystemUpdateCheckResponse(BaseModel):
    current_version: str
    manifest_configured: bool
    latest_version: str = ""
    update_available: bool = False
    notes: str = ""
    download_url: str = ""
    sha256: str = ""
    published_at: str = ""


class SystemUpdateStageRequest(BaseModel):
    expected_version: str | None = None


class SystemUpdateRestartResponse(BaseModel):
    restarting: bool
    portable: bool
    message: str
