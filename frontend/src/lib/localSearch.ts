import type {
  ChatMessage,
  ChatSession,
  CitationItem,
  LocalSearchHit,
  PinnedEvidenceMetadataItem,
  PinnedEvidenceRef,
  SearchSourceKind,
  SessionMode,
  VaultFileItem,
  VaultSearchResponse,
} from "./api";
import type { CitationPreviewEvaluation } from "./citationSafety";

export type WorkspaceMode = SessionMode;
export type SessionFilterKind = "all" | SessionMode;

export const MAX_PINNED_EVIDENCE = 12;
export const MAX_RECENT_SEARCHES = 6;
export const RECENT_SEARCHES_STORAGE_KEY = "myrag_recent_local_searches";

export interface PinnedEvidenceItem {
  key: string;
  ref: PinnedEvidenceRef;
  title: string;
  locationLabel: string;
  relPath: string;
  collection: string;
  snippet: string;
  citation: CitationItem;
}

export interface TextHighlightSegment {
  text: string;
  matched: boolean;
}

export interface SavedLocalSearchTurn {
  id: string;
  createdAt: string;
  query: string;
  sourceKind: SearchSourceKind;
  matchedTerms: string[];
  elapsedMs: number;
  counts: {
    all: number;
    tabular: number;
    document: number;
  };
  results: LocalSearchHit[];
  fileIds: string[] | null;
  collections: string[] | null;
}

export interface PinnedMessageBadge {
  key: string;
  kind: "document" | "tabular";
  title: string;
  locationLabel: string;
}

export interface PinnedStarterPrompt {
  title: string;
  subtitle: string;
  query: string;
}

export function normalizeVietnameseForSearch(input: string): string {
  return input
    .replace(/[đĐ]/g, "d")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase();
}

export function splitHighlightSegments(
  text: string,
  matchedTerms: string[]
): TextHighlightSegment[] {
  if (!text) return [];
  const cleanTerms = Array.from(
    new Set(
      (matchedTerms ?? [])
        .map((t) => normalizeVietnameseForSearch(String(t ?? "").trim()))
        .filter((t) => t.length > 0)
    )
  ).sort((a, b) => b.length - a.length);

  if (cleanTerms.length === 0) {
    return [{ text, matched: false }];
  }

  const normChars: string[] = [];
  const normOrigStarts: number[] = [];
  const normOrigEnds: number[] = [];

  for (let i = 0; i < text.length; ) {
    const cp = text.codePointAt(i);
    if (cp === undefined) break;
    const ch = String.fromCodePoint(cp);
    const step = ch.length;
    const stripped = normalizeVietnameseForSearch(ch);
    if (stripped.length === 0) {
      if (normOrigEnds.length > 0) {
        normOrigEnds[normOrigEnds.length - 1] = i + step;
      }
    } else {
      for (const sc of stripped) {
        normChars.push(sc);
        normOrigStarts.push(i);
        normOrigEnds.push(i + step);
      }
    }
    i += step;
  }

  const normText = normChars.join("");
  if (!normText) {
    return [{ text, matched: false }];
  }

  const intervals: Array<[number, number]> = [];
  for (const term of cleanTerms) {
    let from = 0;
    while (from <= normText.length - term.length) {
      const idx = normText.indexOf(term, from);
      if (idx === -1) break;
      const start = normOrigStarts[idx];
      const end = normOrigEnds[idx + term.length - 1];
      if (start !== undefined && end !== undefined && end > start) {
        intervals.push([start, end]);
      }
      from = idx + Math.max(1, term.length);
    }
  }

  if (intervals.length === 0) {
    return [{ text, matched: false }];
  }

  intervals.sort((a, b) => (a[0] !== b[0] ? a[0] - b[0] : a[1] - b[1]));
  const merged: Array<[number, number]> = [];
  for (const [start, end] of intervals) {
    const last = merged[merged.length - 1];
    if (!last || start > last[1]) {
      merged.push([start, end]);
    } else if (end > last[1]) {
      last[1] = end;
    }
  }

  const segments: TextHighlightSegment[] = [];
  let cursor = 0;
  for (const [start, end] of merged) {
    if (start > cursor) {
      segments.push({ text: text.slice(cursor, start), matched: false });
    }
    segments.push({ text: text.slice(start, end), matched: true });
    cursor = end;
  }
  if (cursor < text.length) {
    segments.push({ text: text.slice(cursor), matched: false });
  }
  return segments;
}

export function formatEvidenceLocation(
  input: {
    kind: "document" | "tabular";
    sheet_name?: string | null;
    row_index?: number | null;
    page_start?: number | null;
    page_end?: number | null;
    section_path?: string | null;
    line_start?: number | null;
    line_end?: number | null;
  },
  fallback = ""
): string {
  if (input.kind === "tabular") {
    const parts: string[] = [];
    if (input.sheet_name) parts.push(String(input.sheet_name));
    if (input.row_index !== null && input.row_index !== undefined) {
      parts.push(`Dòng ${input.row_index}`);
    }
    return parts.join(" · ") || fallback;
  }
  if (input.page_start !== null && input.page_start !== undefined) {
    if (input.page_end && input.page_end !== input.page_start) {
      return `Trang ${input.page_start}–${input.page_end}`;
    }
    return `Trang ${input.page_start}`;
  }
  if (input.section_path) return String(input.section_path);
  if (input.line_start !== null && input.line_start !== undefined) {
    if (input.line_end && input.line_end !== input.line_start) {
      return `Dòng ${input.line_start}–${input.line_end}`;
    }
    return `Dòng ${input.line_start}`;
  }
  return fallback;
}

export function formatSearchHitLocation(hit: LocalSearchHit): string {
  return formatEvidenceLocation(hit, hit.kind === "tabular" ? "Bảng tính" : "Văn bản");
}

export function searchHitToCitation(hit: LocalSearchHit): CitationItem {
  if (hit.kind === "tabular") {
    const sheet = hit.sheet_name ?? "Sheet1";
    const row = hit.row_index ?? 1;
    const rowText =
      hit.row_cells && hit.row_cells.length > 0
        ? hit.row_cells.map((c) => `${c.header}: ${c.value}`).join(" | ")
        : hit.snippet;
    return {
      source_type: "tabular",
      chunk_id: -1,
      file_id: hit.file_id,
      title: hit.title,
      rel_path: hit.rel_path,
      collection: hit.collection,
      label: `${hit.title} | ${sheet}, Dòng ${row}`,
      page_start: null,
      page_end: null,
      line_start: row,
      line_end: row,
      section_path: `Sheet ${sheet}`,
      page_image_url: null,
      sheet_name: sheet,
      row_index: row,
      excerpt: hit.snippet || rowText,
      content: rowText || hit.snippet,
      s1_rel: 1,
      s1_evid: 1,
      s1_contra: 0,
      is_conflict: false,
    };
  }

  const loc = formatSearchHitLocation(hit);
  return {
    source_type: "chunk",
    chunk_id: hit.chunk_id ?? -1,
    file_id: hit.file_id,
    title: hit.title,
    rel_path: hit.rel_path,
    collection: hit.collection,
    label: loc ? `${hit.title} | ${loc}` : hit.title,
    page_start: hit.page_start ?? null,
    page_end: hit.page_end ?? null,
    line_start: hit.line_start ?? null,
    line_end: hit.line_end ?? null,
    section_path: hit.section_path ?? "",
    page_image_url: hit.page_image_url ?? null,
    sheet_name: null,
    row_index: null,
    excerpt: hit.snippet,
    content: hit.snippet,
    s1_rel: 1,
    s1_evid: 1,
    s1_contra: 0,
    is_conflict: false,
  };
}

export function createLocalSearchPreviewEvaluation(
  citation: CitationItem
): CitationPreviewEvaluation {
  return {
    status: "unverified",
    allowChunkPreview: true,
    allowTabularPreview: true,
    allowPageImagePreview: Boolean(citation.page_image_url),
    allowStoredContentPreview: true,
    bannerKind: "info",
    bannerTitle: "Nguồn đối chiếu từ kho",
    bannerDetail:
      "Đang hiển thị nguyên văn trực tiếp từ tài liệu trên máy để bạn đối chiếu.",
    resolvedContent: citation.content || citation.excerpt || null,
    resolvedPageImageUrl: citation.page_image_url ?? null,
    resolvedTabularPreview: null,
    isVaultVerified: true,
    isLocalSearchPreview: true,
    verifiedGeneration: null,
  };
}

export function getPinnedEvidenceKey(ref: PinnedEvidenceRef): string {
  if (ref.kind === "tabular") {
    return `tabular:${ref.file_id}:${ref.sheet_name ?? ""}:${ref.row_index ?? 0}`;
  }
  return `document:${ref.file_id}:${ref.chunk_id ?? 0}`;
}

export function searchHitToPinnedEvidence(hit: LocalSearchHit): PinnedEvidenceItem {
  const ref: PinnedEvidenceRef =
    hit.kind === "tabular"
      ? {
          kind: "tabular",
          file_id: hit.file_id,
          sheet_name: hit.sheet_name ?? null,
          row_index: hit.row_index ?? null,
        }
      : {
          kind: "document",
          file_id: hit.file_id,
          chunk_id: hit.chunk_id ?? null,
        };

  return {
    key: getPinnedEvidenceKey(ref),
    ref,
    title: hit.title,
    locationLabel: formatSearchHitLocation(hit),
    relPath: hit.rel_path,
    collection: hit.collection,
    snippet: hit.snippet,
    citation: searchHitToCitation(hit),
  };
}

export function citationToPinnedEvidence(citation: CitationItem): PinnedEvidenceItem | null {
  if (!citation.file_id) return null;
  if (citation.source_type === "tabular") {
    if (!citation.sheet_name || citation.row_index === null || citation.row_index === undefined) {
      return null;
    }
    const ref: PinnedEvidenceRef = {
      kind: "tabular",
      file_id: citation.file_id,
      sheet_name: citation.sheet_name,
      row_index: citation.row_index,
    };
    return {
      key: getPinnedEvidenceKey(ref),
      ref,
      title: citation.title,
      locationLabel: `${citation.sheet_name} · Dòng ${citation.row_index}`,
      relPath: citation.rel_path,
      collection: citation.collection,
      snippet: citation.excerpt || citation.content || "",
      citation,
    };
  }

  if (!citation.chunk_id || citation.chunk_id <= 0) {
    return null;
  }
  const ref: PinnedEvidenceRef = {
    kind: "document",
    file_id: citation.file_id,
    chunk_id: citation.chunk_id,
  };
  const loc = formatEvidenceLocation(
    {
      kind: "document",
      page_start: citation.page_start,
      page_end: citation.page_end,
      section_path: citation.section_path,
      line_start: citation.line_start,
      line_end: citation.line_end,
    },
    "Văn bản"
  );
  return {
    key: getPinnedEvidenceKey(ref),
    ref,
    title: citation.title,
    locationLabel: loc,
    relPath: citation.rel_path,
    collection: citation.collection,
    snippet: citation.excerpt || citation.content || "",
    citation,
  };
}

export function addPinnedEvidence(
  current: PinnedEvidenceItem[],
  incoming: PinnedEvidenceItem[],
  maxCap = MAX_PINNED_EVIDENCE
): { items: PinnedEvidenceItem[]; addedCount: number; truncatedCount: number } {
  const seen = new Set(current.map((item) => item.key));
  const next = [...current];
  let addedCount = 0;
  let truncatedCount = 0;

  for (const item of incoming) {
    if (seen.has(item.key)) continue;
    if (next.length >= maxCap) {
      truncatedCount += 1;
      continue;
    }
    seen.add(item.key);
    next.push(item);
    addedCount += 1;
  }

  return { items: next, addedCount, truncatedCount };
}

export function removePinnedEvidence(
  current: PinnedEvidenceItem[],
  key: string
): PinnedEvidenceItem[] {
  return current.filter((item) => item.key !== key);
}

export function toPinnedEvidencePayload(items: PinnedEvidenceItem[]): PinnedEvidenceRef[] {
  return items.slice(0, MAX_PINNED_EVIDENCE).map((item) => {
    if (item.ref.kind === "tabular") {
      return {
        kind: "tabular",
        file_id: item.ref.file_id,
        sheet_name: item.ref.sheet_name ?? null,
        row_index: item.ref.row_index ?? null,
      };
    }
    return {
      kind: "document",
      file_id: item.ref.file_id,
      chunk_id: item.ref.chunk_id ?? null,
    };
  });
}

export function resolveSessionMode(session: Pick<ChatSession, "mode"> | null | undefined): SessionMode {
  return session?.mode === "search" ? "search" : "chat";
}

export function filterAndCountSessions(
  sessions: ChatSession[],
  filterKind: SessionFilterKind,
  textFilter: string
): {
  counts: { all: number; chat: number; search: number };
  filtered: ChatSession[];
} {
  const norm = textFilter.trim().toLowerCase();
  const textMatched = norm
    ? sessions.filter((s) => s.title.toLowerCase().includes(norm))
    : sessions;

  let chatCount = 0;
  let searchCount = 0;
  for (const s of textMatched) {
    if (resolveSessionMode(s) === "search") {
      searchCount += 1;
    } else {
      chatCount += 1;
    }
  }

  const filtered =
    filterKind === "all"
      ? textMatched
      : textMatched.filter((s) => resolveSessionMode(s) === filterKind);

  return {
    counts: {
      all: textMatched.length,
      chat: chatCount,
      search: searchCount,
    },
    filtered,
  };
}

export function formatFriendlySearchDuration(elapsedMs: number): string {
  if (!Number.isFinite(elapsedMs) || elapsedMs < 150) {
    return "tức thì";
  }
  if (elapsedMs < 1000) {
    return "dưới 1 giây";
  }
  const seconds = Math.max(1, Math.round(elapsedMs / 1000));
  return `khoảng ${seconds} giây`;
}

export function normalizeRecentSearches(
  existing: string[],
  newQuery?: string,
  maxItems = MAX_RECENT_SEARCHES
): string[] {
  const result: string[] = [];
  const seen = new Set<string>();
  const candidates = newQuery !== undefined ? [newQuery, ...existing] : existing;
  for (const raw of candidates) {
    const trimmed = String(raw ?? "").trim();
    if (!trimmed) continue;
    const key = trimmed.toLowerCase();
    if (seen.has(key)) continue;
    seen.add(key);
    result.push(trimmed);
    if (result.length >= maxItems) break;
  }
  return result;
}

export function extractSavedSearchTurns(messages: ChatMessage[]): SavedLocalSearchTurn[] {
  const turns: SavedLocalSearchTurn[] = [];
  for (const msg of messages) {
    const meta = msg.metadata;
    if (!meta || meta.entry_kind !== "local_search") continue;
    const nested = (meta as { local_search?: Partial<VaultSearchResponse> & { source_kind?: SearchSourceKind; file_ids?: string[] | null; collections?: string[] | null } }).local_search;
    const payload = nested && typeof nested === "object" ? nested : meta;

    const query =
      (typeof payload?.query === "string" && payload.query.trim()) ||
      msg.content.trim();
    if (!query) continue;

    const results = Array.isArray(payload?.results) ? payload.results : [];
    const counts = payload?.counts ?? {
      all: results.length,
      tabular: results.filter((r) => r.kind === "tabular").length,
      document: results.filter((r) => r.kind === "document").length,
    };

    turns.push({
      id: msg.id,
      createdAt: msg.created_at,
      query,
      sourceKind: payload?.source_kind ?? "all",
      matchedTerms: Array.isArray(payload?.matched_terms) ? payload.matched_terms : [],
      elapsedMs: typeof payload?.elapsed_ms === "number" ? payload.elapsed_ms : 0,
      counts,
      results,
      fileIds: Array.isArray(payload?.file_ids) ? payload.file_ids : null,
      collections: Array.isArray(payload?.collections) ? payload.collections : null,
    });
  }
  return turns;
}

export function extractPinnedBadgesFromMessage(msg: ChatMessage): PinnedMessageBadge[] {
  const raw = msg.metadata?.pinned_evidence;
  if (!Array.isArray(raw)) return [];
  const badges: PinnedMessageBadge[] = [];
  for (let i = 0; i < raw.length; i += 1) {
    const item = raw[i] as PinnedEvidenceMetadataItem | null | undefined;
    if (!item || typeof item !== "object") continue;
    const kind = item.kind === "tabular" ? "tabular" : "document";
    const title = String(item.title ?? item.label ?? "Nguồn đã chọn").trim();
    const locationLabel = formatEvidenceLocation({
      kind,
      sheet_name: item.sheet_name ?? null,
      row_index: item.row_index ?? null,
      page_start: item.page_start ?? null,
      page_end: item.page_end ?? null,
      section_path: item.section_path ?? null,
      line_start: item.line_start ?? null,
      line_end: item.line_end ?? null,
    });
    badges.push({
      key: `${msg.id}-pin-${i}-${item.file_id ?? title}`,
      kind,
      title,
      locationLabel,
    });
  }
  return badges;
}

export function buildPinnedStarterPrompts(items: PinnedEvidenceItem[]): PinnedStarterPrompt[] {
  if (items.length === 0) return [];
  const countLabel = items.length === 1 ? "nguồn đã chọn" : `${items.length} nguồn đã chọn`;
  return [
    {
      title: "Tóm tắt điểm chính",
      subtitle: `Tổng hợp nội dung cốt lõi từ ${countLabel}`,
      query: `Tóm tắt những điểm chính và số liệu quan trọng nhất từ ${countLabel}.`,
    },
    {
      title: "So sánh & đối chiếu",
      subtitle: "Tìm điểm giống, khác hoặc chênh lệch giữa các nguồn",
      query: `So sánh và đối chiếu các nội dung, điều kiện hoặc thông số trong ${countLabel}.`,
    },
    {
      title: "Điều kiện áp dụng & rủi ro",
      subtitle: "Rà soát ngoại lệ, lưu ý thực thi và rủi ro cần tránh",
      query: `Phân tích điều kiện áp dụng, ngoại lệ và các rủi ro cần lưu ý từ ${countLabel}.`,
    },
  ];
}

export interface SearchFileFormatOption {
  id: string;
  label: string;
  sourceKind: SearchSourceKind;
  fileIds: string[];
  fileCount: number;
}

const KNOWN_FORMAT_SPECS: Record<
  string,
  { id: string; label: string; sourceKind: SearchSourceKind; order: number }
> = {
  ".pdf": { id: "pdf", label: "PDF", sourceKind: "document", order: 1 },
  ".xlsx": { id: "excel", label: "Excel", sourceKind: "tabular", order: 2 },
  ".xls": { id: "excel", label: "Excel", sourceKind: "tabular", order: 2 },
  ".xlsm": { id: "excel", label: "Excel", sourceKind: "tabular", order: 2 },
  ".docx": { id: "word", label: "Word", sourceKind: "document", order: 3 },
  ".doc": { id: "word", label: "Word", sourceKind: "document", order: 3 },
  ".md": { id: "markdown", label: "Markdown", sourceKind: "document", order: 4 },
  ".markdown": { id: "markdown", label: "Markdown", sourceKind: "document", order: 4 },
  ".txt": { id: "txt", label: "TXT", sourceKind: "document", order: 5 },
  ".csv": { id: "csv", label: "CSV", sourceKind: "tabular", order: 6 },
};

function extractExtFromName(name?: string | null): string {
  const clean = (name ?? "").trim().toLowerCase();
  const dot = clean.lastIndexOf(".");
  if (dot < 0 || dot === clean.length - 1) return "";
  return clean.slice(dot);
}

export function resolveFileFormatMeta(
  fileExt?: string | null,
  fallbackKind?: "tabular" | "document"
): { id: string; label: string; sourceKind: SearchSourceKind; order: number } {
  const ext = (fileExt ?? "").trim().toLowerCase();
  const dotted = ext ? (ext.startsWith(".") ? ext : `.${ext}`) : "";
  if (dotted && KNOWN_FORMAT_SPECS[dotted]) {
    return KNOWN_FORMAT_SPECS[dotted];
  }
  if (dotted.length > 1) {
    const raw = dotted.slice(1);
    return {
      id: raw,
      label: raw.toUpperCase(),
      sourceKind: fallbackKind === "tabular" ? "tabular" : "document",
      order: 50,
    };
  }
  if (fallbackKind === "tabular") {
    return { id: "tabular", label: "Bảng tính", sourceKind: "tabular", order: 90 };
  }
  return { id: "document", label: "Tài liệu", sourceKind: "document", order: 91 };
}

export function buildAvailableFileFormatOptions(
  vaultFiles: VaultFileItem[]
): SearchFileFormatOption[] {
  const activeFiles = vaultFiles.filter(
    (f) => !f.lifecycle_status || f.lifecycle_status === "active"
  );
  const grouped = new Map<
    string,
    { label: string; sourceKind: SearchSourceKind; fileIds: string[]; order: number }
  >();

  for (const file of activeFiles) {
    const ext = file.file_ext || extractExtFromName(file.rel_path || file.title);
    const meta = resolveFileFormatMeta(ext, file.track === "track_a" ? "tabular" : "document");
    const existing = grouped.get(meta.id);
    if (existing) {
      existing.fileIds.push(file.id);
    } else {
      grouped.set(meta.id, {
        label: meta.label,
        sourceKind: meta.sourceKind,
        fileIds: [file.id],
        order: meta.order,
      });
    }
  }

  const formatOptions: SearchFileFormatOption[] = Array.from(grouped.entries())
    .sort((a, b) => a[1].order - b[1].order || a[1].label.localeCompare(b[1].label, "vi"))
    .map(([id, info]) => ({
      id,
      label: info.label,
      sourceKind: info.sourceKind,
      fileIds: info.fileIds,
      fileCount: info.fileIds.length,
    }));

  return [
    {
      id: "all",
      label: "Tất cả",
      sourceKind: "all",
      fileIds: activeFiles.map((f) => f.id),
      fileCount: activeFiles.length,
    },
    ...formatOptions,
  ];
}

export function resolveSearchFormatQueryParams(input: {
  formatId: string;
  vaultFiles: VaultFileItem[];
  selectedFileIds: string[];
}): { formatId: string; sourceKind: SearchSourceKind; fileIds: string[] | null } {
  const { formatId, vaultFiles, selectedFileIds } = input;
  const options = buildAvailableFileFormatOptions(vaultFiles);
  const picked = options.find((o) => o.id === formatId);
  if (!picked || picked.id === "all") {
    return {
      formatId: "all",
      sourceKind: "all",
      fileIds: selectedFileIds.length > 0 ? selectedFileIds : null,
    };
  }
  const formatIdSet = new Set(picked.fileIds);
  const scopedIds =
    selectedFileIds.length > 0
      ? selectedFileIds.filter((id) => formatIdSet.has(id))
      : picked.fileIds;
  return {
    formatId: picked.id,
    sourceKind: picked.sourceKind,
    fileIds: scopedIds,
  };
}

export function hitMatchesFormatFilter(hit: LocalSearchHit, formatId: string): boolean {
  if (!formatId || formatId === "all") return true;
  const ext = extractExtFromName(hit.rel_path || hit.title);
  const meta = resolveFileFormatMeta(ext, hit.kind);
  return meta.id === formatId;
}

export function formatHitTypeBadge(hit: LocalSearchHit): string {
  const ext = extractExtFromName(hit.rel_path || hit.title);
  return resolveFileFormatMeta(ext, hit.kind).label;
}

export function inferFormatFilterFromSavedTurn(
  turn: SavedLocalSearchTurn,
  vaultFiles: VaultFileItem[],
  selectedFileIds: string[]
): string {
  const options = buildAvailableFileFormatOptions(vaultFiles);
  if (turn.fileIds && turn.fileIds.length > 0) {
    const turnSet = new Set(turn.fileIds);
    for (const opt of options) {
      if (opt.id === "all") continue;
      const optSet = new Set(opt.fileIds);
      const expected =
        selectedFileIds.length > 0
          ? selectedFileIds.filter((id) => optSet.has(id))
          : opt.fileIds;
      if (
        expected.length === turnSet.size &&
        expected.every((id) => turnSet.has(id))
      ) {
        return opt.id;
      }
    }
  }
  if (turn.sourceKind === "tabular") {
    const tabOpts = options.filter((o) => o.id !== "all" && o.sourceKind === "tabular");
    if (tabOpts.length === 1) return tabOpts[0].id;
  }
  if (turn.sourceKind === "document") {
    const docOpts = options.filter((o) => o.id !== "all" && o.sourceKind === "document");
    if (docOpts.length === 1) return docOpts[0].id;
  }
  return "all";
}

function buildLocalSearchScopePrefix(input: {
  query: string;
  selectedFileIds: string[];
  vaultStamp?: string;
}): string {
  const normQuery = input.query.trim();
  const scopeIds = Array.from(new Set(input.selectedFileIds.filter(Boolean))).sort();
  return JSON.stringify([input.vaultStamp ?? "", normQuery, scopeIds]);
}

export function buildLocalSearchCacheKey(input: {
  query: string;
  selectedFileIds: string[];
  formatId: string;
  vaultStamp?: string;
}): string {
  const prefix = buildLocalSearchScopePrefix(input);
  return `${prefix}|${input.formatId || "all"}`;
}

export function putLocalSearchCacheEntry(
  cache: Record<string, VaultSearchResponse>,
  key: string,
  value: VaultSearchResponse,
  maxEntries = 24
): Record<string, VaultSearchResponse> {
  const next: Record<string, VaultSearchResponse> = {};
  for (const [existingKey, existingValue] of Object.entries(cache)) {
    if (existingKey !== key) {
      next[existingKey] = existingValue;
    }
  }
  next[key] = value;

  const limit = Math.max(1, maxEntries);
  const keys = Object.keys(next);
  if (keys.length > limit) {
    for (const staleKey of keys.slice(0, keys.length - limit)) {
      delete next[staleKey];
    }
  }
  return next;
}

export function removeLocalSearchCacheEntriesForScope(
  cache: Record<string, VaultSearchResponse>,
  input: {
    query: string;
    selectedFileIds: string[];
    vaultStamp?: string;
  }
): Record<string, VaultSearchResponse> {
  const scopePrefix = `${buildLocalSearchScopePrefix(input)}|`;
  const next: Record<string, VaultSearchResponse> = {};
  for (const [k, v] of Object.entries(cache)) {
    if (!k.startsWith(scopePrefix)) {
      next[k] = v;
    }
  }
  return next;
}

export function deriveLocalFilteredSearchResult(input: {
  baseResult: VaultSearchResponse;
  targetFormatId: string;
  vaultFiles: VaultFileItem[];
  selectedFileIds: string[];
  pageLimit?: number;
}): VaultSearchResponse | null {
  const { baseResult, targetFormatId, vaultFiles, selectedFileIds } = input;
  if (!targetFormatId || targetFormatId === "all") {
    return baseResult;
  }

  const options = buildAvailableFileFormatOptions(vaultFiles);
  const targetOpt = options.find((o) => o.id === targetFormatId);
  if (!targetOpt || targetOpt.id === "all") {
    return null;
  }

  const selectedSet = new Set(selectedFileIds.filter(Boolean));
  const scopedFormatOptions = options.filter((o) => {
    if (o.id === "all") return false;
    if (selectedSet.size === 0) return true;
    return o.fileIds.some((id) => selectedSet.has(id));
  });
  const sameKindCount = scopedFormatOptions.filter(
    (o) => o.sourceKind === targetOpt.sourceKind
  ).length;
  const matched = baseResult.results.filter((h) => hitMatchesFormatFilter(h, targetFormatId));
  const expectedKindTotal =
    targetOpt.sourceKind === "tabular" ? baseResult.counts.tabular : baseResult.counts.document;
  const allResultsComplete = baseResult.results.length >= baseResult.counts.all;
  const pageLimit = Math.max(1, input.pageLimit ?? 40);

  const canReuseLocally =
    allResultsComplete ||
    (sameKindCount === 1 &&
      (expectedKindTotal === 0 || matched.length >= Math.min(expectedKindTotal, pageLimit)));
  if (!canReuseLocally) {
    return null;
  }

  const totalForFormat = sameKindCount === 1 ? expectedKindTotal : matched.length;
  return {
    ...baseResult,
    elapsed_ms: 0,
    counts: {
      all: totalForFormat,
      tabular: targetOpt.sourceKind === "tabular" ? totalForFormat : 0,
      document: targetOpt.sourceKind === "document" ? totalForFormat : 0,
    },
    results: matched.slice(0, pageLimit),
  };
}
