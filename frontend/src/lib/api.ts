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
}

export interface CitationItem {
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
  excerpt: string;
  content: string;
  s1_rel: number;
  s1_evid: number;
  s1_contra: number;
  is_conflict: boolean;
}

export interface ChatSession {
  id: string;
  title: string;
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
  metadata: Record<string, unknown>;
  created_at: string;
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
  memory_mode: "command_only" | "confirm" | "auto";
  docs_update_mode: "command_only" | "confirm";
  daily_budget_usd: number;
  openrouter_data_collection: string;
  s1_thresholds: {
    injection: number;
    relevance: number;
    evidence: number;
    contradiction: number;
  };
}

export interface SettingsUpdatePayload {
  memory_mode?: "command_only" | "confirm" | "auto";
  docs_update_mode?: "command_only" | "confirm";
  daily_budget_usd?: number;
  llm_reasoning_enabled?: boolean;
}

async function apiFetch<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
  });
  if (!res.ok) {
    let msg = `HTTP ${res.status}`;
    try {
      const errBody = (await res.json()) as { detail?: string };
      if (errBody.detail) msg = errBody.detail;
    } catch {
      // ignore non-json error body
    }
    throw new Error(msg);
  }
  if (res.status === 204) {
    return undefined as T;
  }
  return (await res.json()) as T;
}

export const myragApi = {
  getVaultTree: () => apiFetch<VaultTreeResponse>("/api/vault/tree"),
  syncVault: () => apiFetch<SyncResponse>("/api/vault/sync", { method: "POST" }),
  getChunkDetail: (chunkId: number) =>
    apiFetch<ChunkDetailResponse>(`/api/vault/chunks/${chunkId}`),
  listSessions: () => apiFetch<ChatSession[]>("/api/chat/sessions"),
  createSession: (collections: string[] = []) =>
    apiFetch<ChatSession>("/api/chat/sessions", {
      method: "POST",
      body: JSON.stringify({ title: "Cuộc trò chuyện mới", collections }),
    }),
  deleteSession: (sessionId: string) =>
    apiFetch<void>(`/api/chat/sessions/${sessionId}`, { method: "DELETE" }),
  listMessages: (sessionId: string) =>
    apiFetch<ChatMessage[]>(`/api/chat/sessions/${sessionId}/messages`),
  getSettings: () => apiFetch<SettingsResponse>("/api/settings"),
  updateSettings: (payload: SettingsUpdatePayload) =>
    apiFetch<SettingsResponse>("/api/settings", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
};

export interface StreamHandlers {
  onStatus?: (message: string) => void;
  onToken?: (text: string) => void;
  onCitations?: (citations: CitationItem[]) => void;
  onDone?: (payload: { message_id: string; abstained: boolean }) => void;
  onError?: (detail: string) => void;
}

export async function streamChat(
  payload: { session_id: string; query: string; collections: string[] | null },
  handlers: StreamHandlers,
  signal?: AbortSignal
): Promise<void> {
  const res = await fetch("/api/chat/stream", {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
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
    throw new Error(msg);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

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
    if (eventName === "status") {
      handlers.onStatus?.(String(parsed.message ?? ""));
    } else if (eventName === "token") {
      handlers.onToken?.(String(parsed.text ?? ""));
    } else if (eventName === "citations") {
      handlers.onCitations?.((parsed.citations as CitationItem[]) ?? []);
    } else if (eventName === "done") {
      handlers.onDone?.({
        message_id: String(parsed.message_id ?? ""),
        abstained: Boolean(parsed.abstained),
      });
    } else if (eventName === "error") {
      handlers.onError?.(String(parsed.detail ?? "Lỗi xử lý"));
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
}
