export interface VaultFileItem {
  id: string;
  rel_path: string;
  collection: string;
  title: string;
  file_ext: string;
  size_bytes: number;
  track: string;
  status: string;
  status_message: string;
  chunk_count: number;
  indexed_at: string;
  lifecycle_status?: string;
  effective_note?: string;
}

export interface VaultCollectionGroup {
  name: string;
  file_count: number;
  chunk_count: number;
  files: VaultFileItem[];
}

export interface VaultTreeResponse {
  collections: VaultCollectionGroup[];
  total_files: number;
  total_chunks: number;
  last_indexed_at: string | null;
}

export interface SyncResponse {
  added: number;
  updated: number;
  deleted: number;
  unchanged: number;
  skipped: number;
  errors: string[];
  duration_ms: number;
  scan_complete?: boolean | null;
  outcome?: "completed" | "completed_with_errors" | string | null;
}

export interface SyncJobStatusResponse {
  job_id: string;
  status:
    | "idle"
    | "running"
    | "completed"
    | "completed_with_errors"
    | "failed"
    | "interrupted"
    | "unknown"
    | (string & {});
  phase: string;
  current_file: string;
  processed_files: number;
  total_files: number;
  detail: string;
  result: SyncResponse | null;
  error: string;
  started_at: string;
  updated_at: string;
}

export interface InspectionFileError {
  rel_path: string;
  status: string;
}

export interface KnowledgeInspectionResponse {
  checked_at: string;
  last_sync_status: string | null;
  last_sync_at: string | null;
  last_sync_errors: string[];
  scan_complete: boolean;
  root_accessible: boolean;
  scan_errors: string[];
  scan_skipped: string[];
  added: string[];
  modified: string[];
  deleted: string[];
  pending_changes: number | null;
  file_errors: InspectionFileError[];
  unsupported: string[];
  integrity: string;
  compatibility: string;
  conflict_coverage: string;
  generation: string | null;
}

export interface ChunkDetailResponse {
  id: number;
  file_id: string;
  rel_path: string;
  title: string;
  collection: string;
  chunk_index: number;
  content: string;
  token_count: number;
  page_start: number | null;
  page_end: number | null;
  section_path: string;
  line_start: number | null;
  line_end: number | null;
  page_image_url?: string | null;
}

export interface TabularPreviewResponse {
  file_id: string;
  sheet_name: string;
  table_name: string;
  highlight_row: number | null;
  target_row?: number | null;
  total_rows?: number;
  window_start?: number | null;
  window_end?: number | null;
  available_sheets?: string[];
  columns: string[];
  column_headers?: Record<string, string>;
  row_contexts?: Record<string, string>;
  rows: Record<string, unknown>[];
}

export interface PageMetaResponse {
  file_id: string;
  page: number;
  total_pages: number;
  page_width: number;
  page_height: number;
  is_ocr: boolean;
  highlights: number[][];
}

export interface ChunkContextResponse {
  file_id: string;
  title: string;
  rel_path: string;
  file_ext: string;
  total_chunks: number;
  target_chunk_id: number;
  target_chunk_index: number;
  window_start: number;
  window_end: number;
  chunks: ChunkDetailResponse[];
}

export interface CitationItem {
  source_type?: "chunk" | "tabular";
  chunk_id: number;
  file_id: string;
  title: string;
  rel_path: string;
  collection: string;
  label: string;
  page_start: number | null;
  page_end: number | null;
  line_start: number | null;
  line_end: number | null;
  section_path: string;
  page_image_url?: string | null;
  sheet_name?: string | null;
  row_index?: number | null;
  excerpt: string;
  content: string;
  s1_rel: number;
  s1_evid: number;
  s1_contra: number;
  is_conflict: boolean;
}

export interface VerificationCoverage {
  checked: number;
  total: number;
  answer_checked_chars: number;
  answer_total_chars: number;
}

export interface VerificationResult {
  status: "verifying" | "verified" | "caution" | "error";
  risk?: number;
  reason?: string;
  code_check?: {
    cited_count: number;
    matched_count: number;
    unmatched_labels: string[];
  };
  coverage?: VerificationCoverage;
}

export interface ResolveCitationResponse {
  state: "resolved" | "ambiguous" | "invalid";
  indices: number[];
  primary_index: number | null;
  evidence_refs: CitationItem[];
  parsed?: Record<string, unknown> | null;
  reason: string;
}

export interface HistoricalCitationPreviewResponse {
  verified?: boolean;
  generation?: string | null;
  file_id?: string | null;
  chunk_id?: number | null;
  content?: string | null;
  page_image_url?: string | null;
  total_pages?: number | null;
  tabular_preview?: TabularPreviewResponse | null;
  reason?: string | null;
}

export interface MemoryItem {
  id: string;
  memory_key: string;
  content: string;
  category: string;
  source_session_id?: string | null;
  status: string;
  superseded_by: string;
  created_at: string;
  updated_at: string;
}

export interface MemoryEventPayload {
  event_type: "proposed" | "suggested" | "auto_saved" | "saved" | "superseded";
  action?: string;
  memory?: MemoryItem | null;
  suggested_content?: string;
  score?: number;
}

export interface ConflictItem {
  id: string;
  file_id_a: string;
  file_id_b: string;
  rel_path_a: string;
  rel_path_b: string;
  excerpt_a: string;
  excerpt_b: string;
  conflict_type: string;
  description: string;
  resolution_status: "pending" | "resolved";
  resolution_action: string;
  resolution_note: string;
  s1_scores: Record<string, number>;
  created_at: string;
  resolved_at?: string | null;
}

export interface ConflictEventPayload {
  new_conflicts: number;
  total_pending: number;
}

export interface PendingDiffResponse {
  added: string[];
  modified: string[];
  deleted: string[];
  version_pairs: { new_path: string; existing_path: string }[];
  total_changes: number;
}

export interface DocsUpdateScanResponse {
  sync: SyncResponse;
  new_conflicts: ConflictItem[];
  total_pending_conflicts: number;
}

export interface GDriveStatusResponse {
  configured: boolean;
  folder_ids: string[];
  states: { folder_id: string; last_sync_at: string; files_synced: number }[];
}

export interface GDriveSyncResponse {
  folders_synced: number;
  downloaded: number;
  exported: number;
  deleted: number;
  unchanged: number;
  errors: string[];
  vault_sync: SyncResponse;
  duration_ms: number;
}

export type SessionMode = "chat" | "search";

export type SearchSourceKind = "all" | "tabular" | "document";

export type PinnedScopeMode = "pinned_plus_retrieve" | "pinned_files_only";

export interface TabularRowCell {
  header: string;
  value: string;
  matched: boolean;
}

export interface LocalSearchHit {
  hit_id: string;
  kind: "tabular" | "document";
  file_id: string;
  title: string;
  collection: string;
  rel_path: string;
  score: number;
  snippet: string;
  matched_terms: string[];
  chunk_id?: number | null;
  page_start?: number | null;
  page_end?: number | null;
  section_path?: string | null;
  line_start?: number | null;
  line_end?: number | null;
  page_image_url?: string | null;
  sheet_name?: string | null;
  row_index?: number | null;
  matched_columns?: string[];
  row_cells?: TabularRowCell[];
  parent_context?: string | null;
}

export interface VaultSearchRequest {
  query: string;
  session_id?: string | null;
  collections?: string[] | null;
  file_ids?: string[] | null;
  source_kind?: SearchSourceKind;
  limit?: number;
  offset?: number;
  save_to_history?: boolean;
  bypass_cache?: boolean;
}

export interface VaultSearchResponse {
  query: string;
  session_id: string | null;
  matched_terms: string[];
  elapsed_ms: number;
  engine: string;
  counts: {
    all: number;
    tabular: number;
    document: number;
  };
  results: LocalSearchHit[];
}

export interface PinnedEvidenceRef {
  kind: "document" | "tabular";
  file_id: string;
  chunk_id?: number | null;
  sheet_name?: string | null;
  row_index?: number | null;
}

export interface PinnedEvidenceMetadataItem {
  kind?: "document" | "tabular";
  file_id?: string;
  title?: string;
  label?: string;
  rel_path?: string;
  collection?: string;
  chunk_id?: number | null;
  page_start?: number | null;
  page_end?: number | null;
  line_start?: number | null;
  line_end?: number | null;
  section_path?: string | null;
  page_image_url?: string | null;
  sheet_name?: string | null;
  row_index?: number | null;
}

export interface ChatSession {
  id: string;
  title: string;
  mode?: SessionMode;
  source_session_id?: string | null;
  collections: string[];
  created_at: string;
  updated_at: string;
}

export interface ChatMessage {
  id: string;
  session_id: string;
  role: "user" | "assistant" | "system";
  content: string;
  citations: CitationItem[];
  metadata: Record<string, unknown> & {
    verification?: VerificationResult;
    memory_event?: MemoryEventPayload;
    route?: string;
    abstained?: boolean;
    entry_kind?: string;
    query?: string;
    source_kind?: SearchSourceKind;
    collections?: string[] | null;
    file_ids?: string[] | null;
    matched_terms?: string[];
    elapsed_ms?: number;
    engine?: string;
    counts?: {
      all: number;
      tabular: number;
      document: number;
    };
    results?: LocalSearchHit[];
    pinned_evidence?: PinnedEvidenceMetadataItem[];
    pinned_scope_mode?: PinnedScopeMode;
  };
  created_at: string;
}

export interface UnresolvedChatAttempt {
  id: string;
  session_id: string;
  query: string;
  status: "unresolved";
  created_at: string;
  assistant_message_id: string | null;
}

export interface ChatAttemptCursor {
  created_at: string;
  id: string;
}

export interface UnresolvedChatAttemptPage {
  items: UnresolvedChatAttempt[];
  next_cursor: ChatAttemptCursor | null;
}

export interface UnresolvedAttemptsLoadResult {
  attempts: UnresolvedChatAttempt[];
  isComplete: boolean;
  pagesFetched: number;
  error: string | null;
}

export interface LoadAllUnresolvedAttemptsOptions {
  limit?: number;
  maxPages?: number;
  signal?: AbortSignal;
  isCurrent?: () => boolean;
}

export interface S1Thresholds {
  injection: number;
  relevance: number;
  evidence: number;
  contradiction: number;
  image_visual: number;
  needs_retrieval: number;
  query_ambiguous: number;
  verification_risk_max: number;
  tree_node: number;
}

export interface SettingsResponse {
  llm_model: string;
  llm_optional_free_model: string;
  llm_base_url: string;
  llm_key_configured: boolean;
  llm_reasoning_enabled: boolean;
  system_one_model: string;
  decision_model_base_url: string;
  decision_key_configured: boolean;
  embedding_model: string;
  embedding_model_base_url: string;
  embedding_key_configured: boolean;
  vault_dir: string;
  index_dir: string;
  chunk_size: number;
  chunk_overlap: number;
  memory_mode: "command_only" | "suggest" | "auto";
  docs_update_mode: "command_only" | "auto_detect";
  daily_budget_usd: number;
  openrouter_data_collection: string;
  gdrive_configured: boolean;
  gdrive_folder_ids: string[];
  s1_thresholds: S1Thresholds;
}

export interface SettingsUpdatePayload {
  memory_mode?: "command_only" | "suggest" | "auto";
  docs_update_mode?: "command_only" | "auto_detect";
  daily_budget_usd?: number;
  llm_reasoning_enabled?: boolean;
  s1_thresholds?: S1Thresholds;
}

export interface SecurityPostureResponse {
  remote_access_mode: string;
  app_password_configured: boolean;
  app_password_strong: boolean;
  cf_access_enabled: boolean;
  cf_access_configured: boolean;
  cf_allowed_emails_count: number;
  rate_limit_rpm: number;
  chat_rate_limit_rpm: number;
  warnings: string[];
}

export interface TelemetryGateStats {
  gate: string;
  count: number;
  p50_latency_ms: number;
  p95_latency_ms: number;
  avg_candidates: number;
  accept_rate: number;
  conflict_rate: number;
  reject_rate: number;
}

export interface TelemetrySummaryResponse {
  days: number;
  total_calls: number;
  gates: TelemetryGateStats[];
  recent_rows: Record<string, unknown>[];
  active_thresholds: S1Thresholds;
  recommended_thresholds: S1Thresholds;
  diagnostics: string[];
}

export interface CalibrationApplyResponse {
  applied_thresholds: S1Thresholds;
  message: string;
}

export interface PendingUpdateInfo {
  version: string;
  notes: string;
  sha256: string;
  staged_at: string;
  source: string;
  files_count: number;
}

export interface SystemVersionResponse {
  current_version: string;
  manifest_configured: boolean;
  is_portable: boolean;
  pending_update: PendingUpdateInfo | null;
}

export interface SystemUpdateCheckResponse {
  current_version: string;
  manifest_configured: boolean;
  latest_version: string;
  update_available: boolean;
  notes: string;
  download_url: string;
  sha256: string;
  published_at: string;
}

export interface SystemUpdateRestartResponse {
  restarting: boolean;
  portable: boolean;
  message: string;
}

export interface DocumentTreeNodeItem {
  node_id: string;
  title: string;
  level: number;
  page_start: number | null;
  page_end: number | null;
  line_start: number | null;
  line_end: number | null;
  summary: string;
  children: DocumentTreeNodeItem[];
}

export interface DocumentTreeResponse {
  file_id: string;
  rel_path: string;
  collection: string;
  title: string;
  node_count: number;
  max_depth: number;
  tree: {
    source?: string;
    nodes?: DocumentTreeNodeItem[];
  };
  tree_file_rel_path: string;
  indexed_at: string;
  lifecycle_status: string;
}

const AUTH_TOKEN_KEY = "myrag_auth_token";

export function formatFriendlyError(
  raw: string | undefined | null,
  fallback = "Đã xảy ra lỗi khi xử lý yêu cầu."
): string {
  const text = (raw ?? "").trim();
  if (!text) return fallback;
  if (text.includes('{"error"') || text.includes('\\"code\\"') || text.includes('"error_code"')) {
    const httpMatch = text.match(/^(.+?HTTP\s+\d{3})\s*[:\-–]?/i);
    if (httpMatch?.[1]) {
      return `${httpMatch[1].trim()} — Xem chi tiết kỹ thuật trên terminal backend.`;
    }
    const stripped = text.replace(/\s*[:\-–]?\s*[\{\[].*$/, "").trim();
    return stripped
      ? `${stripped} — Xem chi tiết kỹ thuật trên terminal backend.`
      : fallback;
  }
  return text;
}

export function getStoredAuthToken(): string {
  if (typeof window === "undefined") return "";
  try {
    return window.sessionStorage.getItem(AUTH_TOKEN_KEY) ?? "";
  } catch {
    return "";
  }
}

export function setStoredAuthToken(token: string): void {
  if (typeof window === "undefined") return;
  try {
    const clean = token.trim();
    if (clean) {
      window.sessionStorage.setItem(AUTH_TOKEN_KEY, clean);
    } else {
      window.sessionStorage.removeItem(AUTH_TOKEN_KEY);
    }
  } catch {
    // ignore storage quota errors
  }
}

export function buildAuthHeaders(extra?: HeadersInit): HeadersInit {
  const token = getStoredAuthToken();
  return {
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...(extra ?? {}),
  };
}

export class ApiError extends Error {
  readonly status: number;
  readonly errorCode: string | null;

  constructor(message: string, status: number, errorCode: string | null = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.errorCode = errorCode;
  }
}

export function isSyncOutcomeUnknownError(err: unknown): boolean {
  if (!err || typeof err !== "object") return false;
  const maybe = err as { status?: unknown; errorCode?: unknown; message?: unknown };
  if (maybe.errorCode === "sync_outcome_unknown") return true;
  if (maybe.status === 409) {
    return (
      typeof maybe.errorCode !== "string" ||
      maybe.errorCode === "" ||
      maybe.errorCode === "sync_outcome_unknown"
    );
  }
  return false;
}

export function isHistoricalCitationUnverifiedError(err: unknown): boolean {
  if (!err || typeof err !== "object") return false;
  const maybe = err as { status?: unknown; errorCode?: unknown };
  return (
    maybe.errorCode === "historical_citation_unverified" ||
    maybe.status === 409
  );
}

export function buildHistoricalCitationPreviewPath(
  messageId: string,
  citationIndex: number
): string | null {
  if (typeof messageId !== "string") return null;
  const cleanId = messageId.trim();
  if (!cleanId || typeof citationIndex !== "number" || !Number.isInteger(citationIndex) || citationIndex < 0) {
    return null;
  }
  return `/api/vault/historical-citations/${encodeURIComponent(cleanId)}/${citationIndex}/preview`;
}

async function parseErrorResponse(res: Response): Promise<ApiError> {
  let msg = `HTTP ${res.status}`;
  let errorCode: string | null = null;
  try {
    const errBody = (await res.json()) as { detail?: unknown; error_code?: string };
    if (typeof errBody.detail === "string" && errBody.detail.trim()) {
      msg = errBody.detail;
    } else if (Array.isArray(errBody.detail) && errBody.detail.length > 0) {
      const parts = errBody.detail
        .map((item) => {
          if (typeof item === "string") return item;
          if (item && typeof item === "object" && "msg" in item) {
            return String((item as { msg?: unknown }).msg ?? "");
          }
          return JSON.stringify(item);
        })
        .filter(Boolean);
      if (parts.length > 0) msg = parts.join("; ");
    }
    if (typeof errBody.error_code === "string" && errBody.error_code.trim()) {
      errorCode = errBody.error_code.trim();
    }
  } catch {
    // ignore non-json error body
  }
  return new ApiError(msg, res.status, errorCode);
}

async function apiFetch<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...buildAuthHeaders(init?.headers),
    },
  });
  if (!res.ok) {
    throw await parseErrorResponse(res);
  }
  if (res.status === 204) {
    return undefined as T;
  }
  return (await res.json()) as T;
}

export const MAX_IDEMPOTENCY_KEY_LENGTH = 255;
export const IDEMPOTENCY_KEY_HEADER = "Idempotency-Key";

export interface VaultSyncRequestOptions {
  idempotencyKey?: string;
}

let idempotencyFallbackSeq = 0;

export function normalizeIdempotencyKey(rawKey: string): string {
  const key = rawKey.trim();
  if (key.length < 1 || key.length > MAX_IDEMPOTENCY_KEY_LENGTH) {
    throw new Error("Idempotency-Key phải là chuỗi printable dài từ 1 đến 255 ký tự.");
  }
  for (let i = 0; i < key.length; i += 1) {
    const code = key.charCodeAt(i);
    if (code < 0x20 || code === 0x7f || code > 0xff) {
      throw new Error("Idempotency-Key phải là chuỗi printable dài từ 1 đến 255 ký tự.");
    }
  }
  return key;
}

export function createIdempotencyKey(prefix = "vault-sync"): string {
  const cleanPrefix = prefix
    .trim()
    .replace(/[^a-zA-Z0-9_-]/g, "")
    .slice(0, 32);
  const head = cleanPrefix || "vault-sync";

  let token = "";
  const webCrypto = typeof globalThis !== "undefined" ? globalThis.crypto : undefined;
  if (webCrypto && typeof webCrypto.randomUUID === "function") {
    token = webCrypto.randomUUID();
  } else if (webCrypto && typeof webCrypto.getRandomValues === "function") {
    const bytes = new Uint8Array(16);
    webCrypto.getRandomValues(bytes);
    token = Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
  } else {
    idempotencyFallbackSeq += 1;
    const rand = Math.random().toString(36).slice(2, 12);
    token = `${Date.now().toString(36)}-${idempotencyFallbackSeq.toString(36)}-${rand}`;
  }

  return normalizeIdempotencyKey(`${head}-${token}`);
}

function resolveVaultSyncIdempotencyKey(options?: VaultSyncRequestOptions): string {
  if (options?.idempotencyKey !== undefined) {
    return normalizeIdempotencyKey(options.idempotencyKey);
  }
  return createIdempotencyKey("vault-sync");
}

function isDeterministicIdempotencyRejection(err: unknown): boolean {
  if (!(err instanceof ApiError)) return false;
  return err.status === 400 || err.status === 409 || err.status === 422;
}

export class VaultSyncIdempotencyController {
  private currentKey: string | null = null;

  peekKey(): string | null {
    return this.currentKey;
  }

  getOrCreateKey(): string {
    if (this.currentKey === null) {
      this.currentKey = createIdempotencyKey("vault-sync");
    }
    return this.currentKey;
  }

  markAccepted(): void {
    this.currentKey = null;
  }

  markError(err: unknown): void {
    if (isDeterministicIdempotencyRejection(err)) {
      this.currentKey = null;
    }
  }

  reset(): void {
    this.currentKey = null;
  }

  async execute<T>(fn: (options: VaultSyncRequestOptions) => Promise<T>): Promise<T> {
    const idempotencyKey = this.getOrCreateKey();
    try {
      const result = await fn({ idempotencyKey });
      this.markAccepted();
      return result;
    } catch (err) {
      this.markError(err);
      throw err;
    }
  }
}

export function createVaultSyncIdempotencyController(): VaultSyncIdempotencyController {
  return new VaultSyncIdempotencyController();
}

export const myragApi = {
  getVaultTree: () => apiFetch<VaultTreeResponse>("/api/vault/tree"),
  getVaultInspection: () =>
    apiFetch<KnowledgeInspectionResponse | null>("/api/vault/inspect"),
  inspectVault: () =>
    apiFetch<KnowledgeInspectionResponse>("/api/vault/inspect", { method: "POST" }),
  syncVault: async (options?: VaultSyncRequestOptions): Promise<SyncResponse> =>
    apiFetch<SyncResponse>("/api/vault/sync", {
      method: "POST",
      headers: { [IDEMPOTENCY_KEY_HEADER]: resolveVaultSyncIdempotencyKey(options) },
    }),
  startVaultSync: async (options?: VaultSyncRequestOptions): Promise<SyncJobStatusResponse> =>
    apiFetch<SyncJobStatusResponse>("/api/vault/sync/start", {
      method: "POST",
      headers: { [IDEMPOTENCY_KEY_HEADER]: resolveVaultSyncIdempotencyKey(options) },
    }),
  getVaultSyncStatus: () => apiFetch<SyncJobStatusResponse>("/api/vault/sync/status"),
  getChunkDetail: (chunkId: number) =>
    apiFetch<ChunkDetailResponse>(`/api/vault/chunks/${chunkId}`),
  getChunkContext: (
    chunkId: number,
    options?: { radius?: number; centerIndex?: number; signal?: AbortSignal }
  ) => {
    const params = new URLSearchParams();
    params.set("radius", String(options?.radius ?? 3));
    if (options?.centerIndex !== undefined) {
      params.set("center_index", String(options.centerIndex));
    }
    return apiFetch<ChunkContextResponse>(
      `/api/vault/chunks/${chunkId}/context?${params.toString()}`,
      { signal: options?.signal }
    );
  },
  getPageMeta: (
    fileId: string,
    pageNum: number,
    chunkId?: number | null,
    options?: { signal?: AbortSignal }
  ) => {
    const params = new URLSearchParams();
    if (typeof chunkId === "number" && chunkId > 0) {
      params.set("chunk_id", String(chunkId));
    }
    const qs = params.toString();
    return apiFetch<PageMetaResponse>(
      `/api/vault/pages/${encodeURIComponent(fileId)}/${pageNum}/meta${qs ? `?${qs}` : ""}`,
      { signal: options?.signal }
    );
  },
  getRawFileUrl: (fileId: string, download = false) =>
    `/api/vault/files/${encodeURIComponent(fileId)}/raw${download ? "?download=1" : ""}`,
  getTabularPreview: (
    fileId: string,
    sheetName: string,
    rowIndex: number,
    options?: { radius?: number; targetRow?: number | null; signal?: AbortSignal }
  ) => {
    const params = new URLSearchParams();
    params.set("row_index", String(Math.max(1, rowIndex)));
    params.set("radius", String(options?.radius ?? 15));
    if (typeof options?.targetRow === "number" && options.targetRow >= 1) {
      params.set("target_row", String(options.targetRow));
    }
    return apiFetch<TabularPreviewResponse>(
      `/api/vault/tabular/${encodeURIComponent(fileId)}/${encodeURIComponent(sheetName)}?${params.toString()}`,
      { signal: options?.signal }
    );
  },
  getHistoricalCitationPreview: async (
    messageId: string,
    citationIndex: number,
    options?: { signal?: AbortSignal }
  ): Promise<HistoricalCitationPreviewResponse> => {
    const path = buildHistoricalCitationPreviewPath(messageId, citationIndex);
    if (!path) {
      throw new ApiError(
        "Thiếu mã tin nhắn hoặc vị trí trích dẫn hợp lệ.",
        400,
        "historical_citation_unverified"
      );
    }
    return apiFetch<HistoricalCitationPreviewResponse>(path, { signal: options?.signal });
  },
  getGDriveStatus: () => apiFetch<GDriveStatusResponse>("/api/vault/gdrive/status"),
  syncGDrive: () => apiFetch<GDriveSyncResponse>("/api/vault/gdrive/sync", { method: "POST" }),
  listMemories: () => apiFetch<MemoryItem[]>("/api/memories"),
  createMemory: (content: string, category = "general") =>
    apiFetch<MemoryItem>("/api/memories", {
      method: "POST",
      body: JSON.stringify({ content, category }),
    }),
  updateMemory: (id: string, content: string, category?: string) =>
    apiFetch<MemoryItem>(`/api/memories/${encodeURIComponent(id)}`, {
      method: "PUT",
      body: JSON.stringify({ content, ...(category ? { category } : {}) }),
    }),
  deleteMemory: (id: string) =>
    apiFetch<void>(`/api/memories/${encodeURIComponent(id)}`, { method: "DELETE" }),
  listConflicts: () => apiFetch<ConflictItem[]>("/api/conflicts"),
  getPendingDiff: () => apiFetch<PendingDiffResponse>("/api/conflicts/pending-diff"),
  scanDocsUpdate: () => apiFetch<DocsUpdateScanResponse>("/api/conflicts/scan", { method: "POST" }),
  resolveConflict: (
    conflictId: string,
    action: "keep_new_archive_old" | "keep_both_parallel" | "keep_old_ignore_new",
    note = ""
  ) =>
    apiFetch<ConflictItem>(`/api/conflicts/${encodeURIComponent(conflictId)}/resolve`, {
      method: "POST",
      body: JSON.stringify({ action, note }),
    }),
  searchVault: (payload: VaultSearchRequest, options?: { signal?: AbortSignal }) =>
    apiFetch<VaultSearchResponse>("/api/vault/search", {
      method: "POST",
      body: JSON.stringify(payload),
      signal: options?.signal,
    }),
  listSessions: (mode?: SessionMode) => {
    const qs = mode ? `?mode=${encodeURIComponent(mode)}` : "";
    return apiFetch<ChatSession[]>(`/api/chat/sessions${qs}`);
  },
  createSession: (
    collections: string[] = [],
    options?: {
      mode?: SessionMode;
      title?: string;
      source_session_id?: string | null;
    }
  ) =>
    apiFetch<ChatSession>("/api/chat/sessions", {
      method: "POST",
      body: JSON.stringify({
        title:
          options?.title ??
          (options?.mode === "search" ? "Tra cứu mới" : "Cuộc trò chuyện mới"),
        collections,
        ...(options?.mode ? { mode: options.mode } : {}),
        ...(options?.source_session_id !== undefined
          ? { source_session_id: options.source_session_id }
          : {}),
      }),
    }),
  deleteSession: (sessionId: string) =>
    apiFetch<void>(`/api/chat/sessions/${sessionId}`, { method: "DELETE" }),
  renameSession: (sessionId: string, title: string) =>
    apiFetch<ChatSession>(`/api/chat/sessions/${sessionId}`, {
      method: "PATCH",
      body: JSON.stringify({ title }),
    }),
  listMessages: (sessionId: string) =>
    apiFetch<ChatMessage[]>(`/api/chat/sessions/${encodeURIComponent(sessionId)}/messages`),
  listUnresolvedAttempts: (sessionId: string) =>
    apiFetch<UnresolvedChatAttempt[]>(
      `/api/chat/sessions/${encodeURIComponent(sessionId)}/unresolved-attempts`
    ),
  listUnresolvedAttemptsPage: (
    sessionId: string,
    options?: {
      limit?: number;
      beforeCreatedAt?: string;
      beforeId?: string;
      signal?: AbortSignal;
    }
  ) => {
    const params = new URLSearchParams();
    if (options?.limit !== undefined) {
      params.set("limit", String(options.limit));
    }
    const hasCreatedAt =
      typeof options?.beforeCreatedAt === "string" && options.beforeCreatedAt.length > 0;
    const hasId = typeof options?.beforeId === "string" && options.beforeId.length > 0;
    if (hasCreatedAt !== hasId) {
      throw new Error("Both beforeCreatedAt and beforeId are required for keyset pagination.");
    }
    if (hasCreatedAt && hasId) {
      params.set("before_created_at", options!.beforeCreatedAt!);
      params.set("before_id", options!.beforeId!);
    }
    const qs = params.toString();
    return apiFetch<UnresolvedChatAttemptPage>(
      `/api/chat/sessions/${encodeURIComponent(sessionId)}/unresolved-attempts/page${qs ? `?${qs}` : ""}`,
      { signal: options?.signal }
    );
  },
  listAllUnresolvedAttempts: (
    sessionId: string,
    options?: LoadAllUnresolvedAttemptsOptions
  ) => fetchAllUnresolvedAttempts(sessionId, options),
  resolveCitation: (
    label: string,
    citations: CitationItem[],
    options?: { signal?: AbortSignal }
  ) =>
    apiFetch<ResolveCitationResponse>("/api/chat/resolve-citation", {
      method: "POST",
      body: JSON.stringify({ label, citations }),
      signal: options?.signal,
    }),
  getSettings: () => apiFetch<SettingsResponse>("/api/settings"),
  updateSettings: (payload: SettingsUpdatePayload) =>
    apiFetch<SettingsResponse>("/api/settings", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  getSecurityPosture: () => apiFetch<SecurityPostureResponse>("/api/settings/security"),
  getTelemetrySummary: (days = 30) =>
    apiFetch<TelemetrySummaryResponse>(`/api/telemetry/summary?days=${days}`),
  applyCalibration: (thresholds: S1Thresholds) =>
    apiFetch<CalibrationApplyResponse>("/api/telemetry/apply-calibration", {
      method: "POST",
      body: JSON.stringify(thresholds),
    }),
  getDocumentTree: (fileId: string) =>
    apiFetch<DocumentTreeResponse>(`/api/vault/trees/${encodeURIComponent(fileId)}`),
  getHealth: () => apiFetch<{ status: string }>("/api/health"),
  getSystemVersion: () => apiFetch<SystemVersionResponse>("/api/system/version"),
  checkSystemUpdate: () =>
    apiFetch<SystemUpdateCheckResponse>("/api/system/update/check", { method: "POST" }),
  stageSystemUpdate: (expectedVersion?: string) =>
    apiFetch<PendingUpdateInfo>("/api/system/update/stage", {
      method: "POST",
      body: JSON.stringify({ expected_version: expectedVersion ?? null }),
    }),
  uploadSystemUpdate: async (file: File): Promise<PendingUpdateInfo> => {
    const res = await fetch("/api/system/update/upload", {
      method: "POST",
      headers: {
        "Content-Type": "application/zip",
        ...buildAuthHeaders(),
      },
      body: file,
    });
    if (!res.ok) {
      throw await parseErrorResponse(res);
    }
    return (await res.json()) as PendingUpdateInfo;
  },
  restartForUpdate: () =>
    apiFetch<SystemUpdateRestartResponse>("/api/system/update/restart", { method: "POST" }),
};

export type ChatStreamInterruptionKind =
  | "aborted"
  | "stream_error"
  | "premature_end"
  | "network_error";

export class ChatStreamInterruptedError extends Error {
  readonly kind: ChatStreamInterruptionKind;

  constructor(kind: ChatStreamInterruptionKind, message: string) {
    super(message);
    this.name = "ChatStreamInterruptedError";
    this.kind = kind;
  }
}

export interface StreamHandlers {
  onAttempt?: (payload: { attempt_id: string }) => void;
  onStatus?: (message: string, phase?: string) => void;
  onToken?: (text: string) => void;
  onCitations?: (citations: CitationItem[]) => void;
  onVerification?: (verification: VerificationResult) => void;
  onMemoryEvent?: (evt: MemoryEventPayload) => void;
  onConflictEvent?: (evt: ConflictEventPayload) => void;
  onDone?: (payload: { message_id: string; abstained: boolean }) => void;
  onError?: (detail: string) => void;
}

export async function streamChat(
  payload: {
    session_id: string;
    query: string;
    collections: string[] | null;
    file_ids?: string[] | null;
    pinned_evidence?: PinnedEvidenceRef[] | null;
    pinned_scope_mode?: PinnedScopeMode;
  },
  handlers: StreamHandlers,
  signal?: AbortSignal
): Promise<void> {
  const res = await fetch("/api/chat/stream", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "text/event-stream",
      ...buildAuthHeaders(),
    },
    body: JSON.stringify(payload),
    signal,
  });

  if (!res.ok || !res.body) {
    let msg = `HTTP ${res.status}`;
    try {
      const errBody = (await res.json()) as { detail?: string };
      if (errBody.detail) msg = errBody.detail;
    } catch {
      // ignore
    }
    throw new ChatStreamInterruptedError("stream_error", msg);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let sawDone = false;
  let streamErrorDetail: string | null = null;

  const processBlock = (block: string) => {
    const lines = block.split(/\r?\n/);
    let eventName = "message";
    const dataLines: string[] = [];
    for (const line of lines) {
      if (line.startsWith("event:")) {
        eventName = line.slice(6).trim();
      } else if (line.startsWith("data:")) {
        dataLines.push(line.slice(5).trim());
      }
    }
    if (dataLines.length === 0) return;
    const raw = dataLines.join("\n");
    const parsed = JSON.parse(raw) as Record<string, unknown>;
    if (eventName === "attempt") {
      handlers.onAttempt?.({ attempt_id: String(parsed.attempt_id ?? "") });
    } else if (eventName === "status") {
      handlers.onStatus?.(
        String(parsed.message ?? ""),
        parsed.phase ? String(parsed.phase) : undefined
      );
    } else if (eventName === "token") {
      handlers.onToken?.(String(parsed.text ?? ""));
    } else if (eventName === "citations") {
      handlers.onCitations?.((parsed.citations as CitationItem[]) ?? []);
    } else if (eventName === "verification") {
      handlers.onVerification?.(parsed as unknown as VerificationResult);
    } else if (eventName === "memory_event") {
      handlers.onMemoryEvent?.(parsed as unknown as MemoryEventPayload);
    } else if (eventName === "conflict_event") {
      handlers.onConflictEvent?.(parsed as unknown as ConflictEventPayload);
    } else if (eventName === "done") {
      sawDone = true;
      handlers.onDone?.({
        message_id: String(parsed.message_id ?? ""),
        abstained: Boolean(parsed.abstained),
      });
    } else if (eventName === "error") {
      streamErrorDetail = String(parsed.detail ?? "Lỗi xử lý");
      handlers.onError?.(streamErrorDetail);
    }
  };

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const parts = buffer.split(/\r?\n\r?\n/);
    buffer = parts.pop() ?? "";
    for (const part of parts) {
      if (part.trim()) {
        processBlock(part);
      }
    }
  }
  if (buffer.trim()) {
    processBlock(buffer);
  }

  if (streamErrorDetail !== null) {
    throw new ChatStreamInterruptedError("stream_error", streamErrorDetail);
  }
  if (!sawDone) {
    throw new ChatStreamInterruptedError(
      "premature_end",
      "Kết nối phản hồi bị ngắt trước khi máy chủ xác nhận hoàn tất."
    );
  }
}

function createRequestAbortError(): Error {
  const err = new Error("Aborted");
  err.name = "AbortError";
  return err;
}

function isRequestAbortError(err: unknown): boolean {
  return Boolean(
    err && typeof err === "object" && (err as { name?: unknown }).name === "AbortError"
  );
}

/**
 * Loads every page of unresolved attempts for a session using keyset pagination.
 * Never treats partial, aborted, or errored pagination as complete.
 */
export async function fetchAllUnresolvedAttempts(
  sessionId: string,
  options?: LoadAllUnresolvedAttemptsOptions
): Promise<UnresolvedAttemptsLoadResult> {
  const cleanSessionId = typeof sessionId === "string" ? sessionId.trim() : "";
  if (!cleanSessionId) {
    return { attempts: [], isComplete: true, pagesFetched: 0, error: null };
  }

  const limit = options?.limit ?? 100;
  const maxPages = options?.maxPages ?? 200;
  const seenCursors = new Set<string>();
  const attemptsById = new Map<string, UnresolvedChatAttempt>();
  let cursor: ChatAttemptCursor | null = null;
  let pagesFetched = 0;

  const assertActive = () => {
    if (options?.signal?.aborted || (options?.isCurrent && !options.isCurrent())) {
      throw createRequestAbortError();
    }
  };

  while (true) {
    assertActive();
    if (pagesFetched >= maxPages) {
      return {
        attempts: Array.from(attemptsById.values()),
        isComplete: false,
        pagesFetched,
        error: "Vượt quá giới hạn số trang khi tải danh sách lượt chưa hoàn tất.",
      };
    }

    let page: UnresolvedChatAttemptPage;
    try {
      page = await myragApi.listUnresolvedAttemptsPage(cleanSessionId, {
        limit,
        beforeCreatedAt: cursor?.created_at,
        beforeId: cursor?.id,
        signal: options?.signal,
      });
    } catch (err) {
      if (
        isRequestAbortError(err) ||
        options?.signal?.aborted ||
        (options?.isCurrent && !options.isCurrent())
      ) {
        throw isRequestAbortError(err) ? err : createRequestAbortError();
      }
      const detail =
        err instanceof Error && err.message.trim()
          ? err.message.trim()
          : "Không thể tải danh sách lượt chưa hoàn tất.";
      return {
        attempts: Array.from(attemptsById.values()),
        isComplete: false,
        pagesFetched,
        error: detail,
      };
    }

    assertActive();

    if (!page || !Array.isArray(page.items)) {
      return {
        attempts: Array.from(attemptsById.values()),
        isComplete: false,
        pagesFetched,
        error: "Phản hồi phân trang lượt chưa hoàn tất không hợp lệ.",
      };
    }

    pagesFetched += 1;
    for (const item of page.items) {
      if (
        item &&
        typeof item.id === "string" &&
        item.id.trim() !== "" &&
        item.session_id === cleanSessionId &&
        !attemptsById.has(item.id)
      ) {
        attemptsById.set(item.id, item);
      }
    }

    if (page.next_cursor === null) {
      return {
        attempts: Array.from(attemptsById.values()),
        isComplete: true,
        pagesFetched,
        error: null,
      };
    }

    if (!page.next_cursor || typeof page.next_cursor !== "object") {
      return {
        attempts: Array.from(attemptsById.values()),
        isComplete: false,
        pagesFetched,
        error: "Thiếu cursor phân trang hợp lệ từ máy chủ.",
      };
    }

    const nextCreatedAt =
      typeof page.next_cursor.created_at === "string" ? page.next_cursor.created_at.trim() : "";
    const nextId = typeof page.next_cursor.id === "string" ? page.next_cursor.id.trim() : "";
    if (!nextCreatedAt || !nextId) {
      return {
        attempts: Array.from(attemptsById.values()),
        isComplete: false,
        pagesFetched,
        error: "Cursor phân trang từ máy chủ không hợp lệ.",
      };
    }

    if (page.items.length === 0) {
      return {
        attempts: Array.from(attemptsById.values()),
        isComplete: false,
        pagesFetched,
        error: "Trang rỗng nhưng máy chủ vẫn trả về next_cursor.",
      };
    }

    const cursorKey = `${nextCreatedAt}\u0000${nextId}`;
    if (seenCursors.has(cursorKey)) {
      return {
        attempts: Array.from(attemptsById.values()),
        isComplete: false,
        pagesFetched,
        error: "Phát hiện vòng lặp cursor khi tải danh sách lượt chưa hoàn tất.",
      };
    }

    seenCursors.add(cursorKey);
    cursor = { created_at: nextCreatedAt, id: nextId };
  }
}
