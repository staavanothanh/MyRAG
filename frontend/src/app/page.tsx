"use client";

import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { ChatWorkspace } from "@/components/ChatWorkspace";
import { CitationInspector } from "@/components/CitationInspector";
import { ConflictDialog } from "@/components/ConflictDialog";
import { FileOutlineDialog } from "@/components/FileOutlineDialog";
import { MemoryDialog } from "@/components/MemoryDialog";
import { QuickSwitcherDialog } from "@/components/QuickSwitcherDialog";
import { CentralOmnibox } from "@/components/search/CentralOmnibox";
import { SearchWorkspace } from "@/components/search/SearchWorkspace";
import { SettingsDialog, type SettingsTab } from "@/components/SettingsDialog";
import { VaultSidebar } from "@/components/VaultSidebar";
import {
  type ChatSession,
  type CitationItem,
  type ConflictEventPayload,
  createVaultSyncIdempotencyController,
  formatFriendlyError,
  isSyncOutcomeUnknownError,
  type LocalSearchHit,
  type MemoryEventPayload,
  myragApi,
  type PinnedScopeMode,
  type SettingsUpdatePayload,
  streamChat,
  type VaultFileItem,
  type VaultSearchResponse,
  type VaultSyncIdempotencyController,
  type VerificationResult,
} from "@/lib/api";
import {
  deriveVaultStatusDisplay,
  isSyncRunningStale,
  shouldCheckDiffOnFocus,
} from "@/lib/knowledgeMaintenance";
import {
  classifyStreamFailure,
  type InterruptedChatTurn,
  resolveInterruptedWorkspaceState,
} from "@/lib/chatInterrupted";
import {
  addPinnedEvidence,
  buildLocalSearchCacheKey,
  citationToPinnedEvidence,
  createLocalSearchPreviewEvaluation,
  deriveLocalFilteredSearchResult,
  extractSavedSearchTurns,
  inferFormatFilterFromSavedTurn,
  normalizeRecentSearches,
  type PinnedEvidenceItem,
  putLocalSearchCacheEntry,
  RECENT_SEARCHES_STORAGE_KEY,
  removeLocalSearchCacheEntriesForScope,
  removePinnedEvidence,
  resolveSearchFormatQueryParams,
  resolveSessionMode,
  searchHitToCitation,
  searchHitToPinnedEvidence,
  toPinnedEvidencePayload,
  type WorkspaceMode,
} from "@/lib/localSearch";
import {
  type CitationInspectorState,
  decideCitationPreviewPolicy,
  evaluateCitationPreview,
  extractApiErrorInfo,
  mapResolvedIndicesForInspector,
  resolveInspectorSourceIndex,
} from "@/lib/citationSafety";

type PageInspectorState = CitationInspectorState & {
  isLocalSearch?: boolean;
  hitIds?: string[];
};

const EMPTY_RECENT_SEARCHES: string[] = [];
const RECENT_SEARCH_EVENT = "myrag-recent-searches-changed";
let cachedRecentRaw: string | null | undefined;
let cachedRecentParsed: string[] = EMPTY_RECENT_SEARCHES;

function subscribeRecentSearches(onStoreChange: () => void): () => void {
  if (typeof window === "undefined") return () => {};
  const handler = () => onStoreChange();
  window.addEventListener("storage", handler);
  window.addEventListener(RECENT_SEARCH_EVENT, handler);
  return () => {
    window.removeEventListener("storage", handler);
    window.removeEventListener(RECENT_SEARCH_EVENT, handler);
  };
}

function getRecentSearchesSnapshot(): string[] {
  if (typeof window === "undefined") return EMPTY_RECENT_SEARCHES;
  try {
    const raw = window.localStorage.getItem(RECENT_SEARCHES_STORAGE_KEY);
    if (raw === cachedRecentRaw) return cachedRecentParsed;
    cachedRecentRaw = raw;
    if (!raw) {
      cachedRecentParsed = EMPTY_RECENT_SEARCHES;
      return cachedRecentParsed;
    }
    const parsed = JSON.parse(raw) as unknown;
    cachedRecentParsed = Array.isArray(parsed)
      ? normalizeRecentSearches(parsed.map(String))
      : EMPTY_RECENT_SEARCHES;
    return cachedRecentParsed;
  } catch {
    return EMPTY_RECENT_SEARCHES;
  }
}

function getRecentSearchesServerSnapshot(): string[] {
  return EMPTY_RECENT_SEARCHES;
}

export default function HomePage() {
  const queryClient = useQueryClient();
  const [manualSessionId, setManualSessionId] = useState<string | null>(null);
  const [isDraftNewSession, setIsDraftNewSession] = useState(false);
  const [draftMode, setDraftMode] = useState<WorkspaceMode>("chat");
  const [selectedFileIds, setSelectedFileIds] = useState<string[]>([]);
  const [inspectorState, setInspectorState] = useState<PageInspectorState | null>(null);
  const resolveSeqRef = useRef(0);
  const resolveAbortRef = useRef<AbortController | null>(null);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [settingsInitialTab, setSettingsInitialTab] = useState<SettingsTab>("basic");
  const [memoriesOpen, setMemoriesOpen] = useState(false);
  const [conflictsOpen, setConflictsOpen] = useState(false);
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);
  const [desktopSidebarOpen, setDesktopSidebarOpen] = useState(true);
  const [quickSwitcherOpen, setQuickSwitcherOpen] = useState(false);
  const [inspectingFile, setInspectingFile] = useState<VaultFileItem | null>(null);

  // Local Search & Pinned AI Bridge state
  const [searchFormatFilter, setSearchFormatFilter] = useState<string>("all");
  const [searchFormatOverride, setSearchFormatOverride] = useState<{
    sessionId: string | null;
    turnId: string | null;
    formatId: string;
  } | null>(null);
  const recentSearches = useSyncExternalStore(
    subscribeRecentSearches,
    getRecentSearchesSnapshot,
    getRecentSearchesServerSnapshot
  );
  const [liveSearchState, setLiveSearchState] = useState<{
    sessionId: string | null;
    query: string;
    result: VaultSearchResponse | null;
    error: string | null;
  }>({ sessionId: null, query: "", result: null, error: null });
  const [selectedSearchTurnId, setSelectedSearchTurnId] = useState<string | null>(null);
  const [searchResultCache, setSearchResultCache] = useState<
    Record<string, VaultSearchResponse>
  >({});
  const [isSearching, setIsSearching] = useState(false);
  const searchAbortRef = useRef<AbortController | null>(null);

  const [pinnedItems, setPinnedItems] = useState<PinnedEvidenceItem[]>([]);
  const [pinnedScopeMode, setPinnedScopeMode] =
    useState<PinnedScopeMode>("pinned_plus_retrieve");

  const recordRecentSearch = useCallback((query: string) => {
    const next = normalizeRecentSearches(getRecentSearchesSnapshot(), query);
    try {
      const serialized = JSON.stringify(next);
      window.localStorage.setItem(RECENT_SEARCHES_STORAGE_KEY, serialized);
      cachedRecentRaw = serialized;
      cachedRecentParsed = next;
      window.dispatchEvent(new Event(RECENT_SEARCH_EVENT));
    } catch {
      // ignore storage quota errors
    }
  }, []);

  const clearRecentSearches = useCallback(() => {
    try {
      window.localStorage.removeItem(RECENT_SEARCHES_STORAGE_KEY);
      cachedRecentRaw = null;
      cachedRecentParsed = EMPTY_RECENT_SEARCHES;
      window.dispatchEvent(new Event(RECENT_SEARCH_EVENT));
    } catch {
      // ignore
    }
  }, []);

  useEffect(() => {
    const handleGlobalKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setQuickSwitcherOpen((prev) => !prev);
      }
    };
    window.addEventListener("keydown", handleGlobalKey);
    return () => window.removeEventListener("keydown", handleGlobalKey);
  }, []);

  const [isStreaming, setIsStreaming] = useState(false);
  const [pendingUserQuery, setPendingUserQuery] = useState<string | null>(null);
  const [streamingText, setStreamingText] = useState("");
  const [streamingStatus, setStreamingStatus] = useState("");
  const [streamingVerification, setStreamingVerification] =
    useState<VerificationResult | null>(null);
  const [pendingMemoryCard, setPendingMemoryCard] = useState<MemoryEventPayload | null>(null);
  const [pendingConflictCard, setPendingConflictCard] = useState<ConflictEventPayload | null>(null);
  const [recordedInterruptedTurn, setRecordedInterruptedTurn] =
    useState<InterruptedChatTurn | null>(null);
  const [dismissedInterruptKeys, setDismissedInterruptKeys] = useState<Record<string, boolean>>({});
  const abortControllerRef = useRef<AbortController | null>(null);
  const streamingTextRef = useRef("");
  const interruptSeqRef = useRef(0);

  const { data: tree } = useQuery({
    queryKey: ["vault-tree"],
    queryFn: myragApi.getVaultTree,
  });

  const vaultCacheStamp = useMemo(() => {
    if (!tree) return "none";
    const fileParts = tree.collections
      .flatMap((col) => col.files)
      .map((f) => `${f.id}:${f.chunk_count}:${f.status}:${f.lifecycle_status ?? ""}`)
      .sort()
      .join(";");
    return `${tree.total_files}|${fileParts}`;
  }, [tree]);

  const { data: sessions = [] } = useQuery({
    queryKey: ["chat-sessions"],
    queryFn: () => myragApi.listSessions(),
  });

  const activeSessionId = isDraftNewSession ? null : (manualSessionId ?? sessions[0]?.id ?? null);
  const activeSessionIdRef = useRef<string | null>(activeSessionId);

  useEffect(() => {
    activeSessionIdRef.current = activeSessionId;
    return () => {
      if (activeSessionId) {
        void queryClient.cancelQueries({ queryKey: ["unresolved-attempts", activeSessionId] });
      }
    };
  }, [activeSessionId, queryClient]);

  const { data: settings } = useQuery({
    queryKey: ["app-settings"],
    queryFn: myragApi.getSettings,
  });

  const { data: systemVersion } = useQuery({
    queryKey: ["system-version"],
    queryFn: myragApi.getSystemVersion,
  });

  const { data: backgroundUpdateCheck } = useQuery({
    queryKey: ["system-update-check"],
    queryFn: myragApi.checkSystemUpdate,
    enabled: Boolean(systemVersion?.manifest_configured),
    staleTime: 1000 * 60 * 30,
    retry: false,
  });

  const { data: securityPosture } = useQuery({
    queryKey: ["security-posture"],
    queryFn: myragApi.getSecurityPosture,
    enabled: settingsOpen,
  });

  const { data: telemetrySummary } = useQuery({
    queryKey: ["telemetry-summary"],
    queryFn: () => myragApi.getTelemetrySummary(30),
    enabled: settingsOpen,
  });

  const { data: memories = [] } = useQuery({
    queryKey: ["user-memories"],
    queryFn: myragApi.listMemories,
  });

  const { data: conflicts = [] } = useQuery({
    queryKey: ["doc-conflicts"],
    queryFn: myragApi.listConflicts,
  });

  const {
    data: inspection,
    isLoading: isLoadingInspection,
    isFetching: isFetchingInspection,
    isError: inspectionQueryError,
    error: inspectionQueryErrObj,
  } = useQuery({
    queryKey: ["vault-inspection"],
    queryFn: myragApi.getVaultInspection,
  });

  const lastInspectAttemptAtRef = useRef<number | null>(null);
  const manualInspectErrorToastRef = useRef(false);

  const {
    mutate: runInspectVault,
    isPending: isInspectPending,
    isError: inspectMutationError,
    error: inspectMutationErrObj,
  } = useMutation({
    mutationFn: myragApi.inspectVault,
    onMutate: async () => {
      await queryClient.cancelQueries({ queryKey: ["vault-inspection"] });
    },
    onSuccess: (fresh) => {
      manualInspectErrorToastRef.current = false;
      queryClient.setQueryData(["vault-inspection"], fresh);
    },
    onError: (err: Error) => {
      if (manualInspectErrorToastRef.current) {
        manualInspectErrorToastRef.current = false;
        toast.error(`Không thể kiểm tra thư mục: ${err.message}`);
      }
    },
  });

  const isCheckingDiff = isLoadingInspection || isFetchingInspection || isInspectPending;
  const inspectionHasError = inspectionQueryError || inspectMutationError;
  const inspectionErrObj = inspectMutationErrObj ?? inspectionQueryErrObj;

  const triggerInspect = useCallback(
    (manual = false) => {
      if (isInspectPending) return;
      manualInspectErrorToastRef.current = manual;
      lastInspectAttemptAtRef.current = Date.now();
      runInspectVault();
    },
    [isInspectPending, runInspectVault]
  );

  const { data: messages = [], isLoading: isLoadingMessages } = useQuery({
    queryKey: ["chat-messages", activeSessionId],
    queryFn: () => myragApi.listMessages(activeSessionId!),
    enabled: Boolean(activeSessionId),
  });

  const {
    data: unresolvedAttemptsResult,
    isLoading: isLoadingUnresolvedAttempts,
    isFetching: isFetchingUnresolvedAttempts,
    isError: unresolvedAttemptsError,
    error: unresolvedAttemptsQueryErrObj,
    refetch: refetchUnresolvedAttempts,
  } = useQuery({
    queryKey: ["unresolved-attempts", activeSessionId],
    queryFn: ({ signal }) => {
      const targetSessionId = activeSessionId!;
      return myragApi.listAllUnresolvedAttempts(targetSessionId, {
        signal,
        isCurrent: () => activeSessionIdRef.current === targetSessionId,
      });
    },
    enabled: Boolean(activeSessionId),
    staleTime: 0,
    retry: false,
  });

  const selectedCitation =
    inspectorState !== null ? (inspectorState.citations[inspectorState.index] ?? null) : null;
  const selectedSourceIndex =
    inspectorState !== null
      ? resolveInspectorSourceIndex({
          sourceIndices: inspectorState.sourceIndices,
          index: inspectorState.index,
          citationsLength: inspectorState.citations.length,
        })
      : null;

  const sawRunningJobRef = useRef<string | null>(null);
  const notifiedJobRef = useRef<string | null>(null);
  const syncIdempotencyRef = useRef<VaultSyncIdempotencyController | null>(null);
  const getSyncIdempotencyController = useCallback(() => {
    if (!syncIdempotencyRef.current) {
      syncIdempotencyRef.current = createVaultSyncIdempotencyController();
    }
    return syncIdempotencyRef.current;
  }, []);
  const [syncOutcomeUnknownState, setSyncOutcomeUnknownState] = useState<{
    message: string;
    jobIdSnapshot: string | null;
    updatedAtSnapshot: string | null;
  } | null>(null);

  const { data: syncStatus, dataUpdatedAt: syncStatusUpdatedAt } = useQuery({
    queryKey: ["vault-sync-status"],
    queryFn: myragApi.getVaultSyncStatus,
    refetchInterval: (query) => {
      const data = query.state.data;
      if (data?.status !== "running") return false;
      const stale = isSyncRunningStale(
        data,
        query.state.dataUpdatedAt > 0 ? query.state.dataUpdatedAt : undefined
      );
      return stale ? 10000 : 1500;
    },
  });

  const cancelPendingCitationRequests = useCallback(() => {
    resolveSeqRef.current += 1;
    resolveAbortRef.current?.abort();
    resolveAbortRef.current = null;
    void queryClient.cancelQueries({ queryKey: ["historical-citation-preview"] });
  }, [queryClient]);

  const previewPolicy = decideCitationPreviewPolicy({
    origin: inspectorState?.origin,
    messageId: inspectorState?.isLocalSearch ? null : inspectorState?.messageId,
    citationIndex: inspectorState?.isLocalSearch ? null : selectedSourceIndex,
  });

  const {
    data: historicalPreviewResult,
    isLoading: isHistoricalPreviewLoading,
    error: historicalPreviewError,
  } = useQuery({
    queryKey: [
      "historical-citation-preview",
      previewPolicy.historicalMessageId,
      previewPolicy.historicalCitationIndex,
    ],
    queryFn: async ({ signal }) => ({
      targetKey: previewPolicy.targetKey,
      payload: await myragApi.getHistoricalCitationPreview(
        previewPolicy.historicalMessageId!,
        previewPolicy.historicalCitationIndex!,
        { signal }
      ),
    }),
    enabled:
      Boolean(selectedCitation) &&
      !inspectorState?.isLocalSearch &&
      previewPolicy.mode === "verify_via_historical_endpoint" &&
      previewPolicy.historicalMessageId !== null &&
      previewPolicy.historicalCitationIndex !== null,
    retry: false,
  });

  const citationPreviewEvaluation = selectedCitation
    ? inspectorState?.isLocalSearch
      ? createLocalSearchPreviewEvaluation(selectedCitation)
      : evaluateCitationPreview({
          citation: selectedCitation,
          policy: previewPolicy,
          isLoading: isHistoricalPreviewLoading,
          responseTargetKey: historicalPreviewResult?.targetKey ?? null,
          data: historicalPreviewResult?.payload,
          error: historicalPreviewError,
        })
    : null;

  useEffect(() => {
    if (!syncStatus?.job_id) return;
    if (syncStatus.status === "running") {
      sawRunningJobRef.current = syncStatus.job_id;
      return;
    }
    if (
      sawRunningJobRef.current === syncStatus.job_id &&
      notifiedJobRef.current !== syncStatus.job_id &&
      (syncStatus.status === "completed" ||
        syncStatus.status === "completed_with_errors" ||
        syncStatus.status === "failed" ||
        syncStatus.status === "interrupted" ||
        syncStatus.status === "unknown")
    ) {
      notifiedJobRef.current = syncStatus.job_id;
      syncIdempotencyRef.current?.reset();
      queryClient.invalidateQueries({ queryKey: ["vault-tree"] });
      queryClient.invalidateQueries({ queryKey: ["doc-conflicts"] });
      triggerInspect(false);

      if (
        (syncStatus.status === "completed" || syncStatus.status === "completed_with_errors") &&
        syncStatus.result
      ) {
        const rep = syncStatus.result;
        const hasPartialOutcome =
          syncStatus.status === "completed_with_errors" ||
          rep.outcome === "completed_with_errors" ||
          rep.scan_complete === false;
        if (rep.errors.length > 0) {
          const preview = rep.errors
            .slice(0, 2)
            .map((e) => formatFriendlyError(e))
            .join(" • ");
          const suffix =
            rep.errors.length > 2 ? ` (+${rep.errors.length - 2} lỗi khác)` : "";
          toast.warning(`Đã cập nhật một phần (${rep.errors.length} tài liệu chưa đọc được)`, {
            description: `${preview}${suffix}`,
            duration: 10000,
          });
        } else if (hasPartialOutcome) {
          toast.warning("Đã cập nhật kho nhưng chưa quét hết toàn bộ thư mục", {
            description:
              syncStatus.detail || "Mở Chi tiết cập nhật để kiểm tra các mục bị bỏ qua.",
            duration: 10000,
          });
        } else {
          toast.success(
            `Cập nhật kho xong (+${rep.added} mới, ~${rep.updated} sửa, -${rep.deleted} xóa)`
          );
        }
      } else if (syncStatus.status === "completed_with_errors") {
        toast.warning("Đã cập nhật một phần kho tài liệu", {
          description:
            syncStatus.detail || "Một số tệp hoặc thư mục gặp lỗi trong quá trình cập nhật.",
          duration: 10000,
        });
      } else if (syncStatus.status === "unknown") {
        toast.warning("Chưa xác định được kết quả cập nhật kho", {
          description:
            "Hệ thống không tự chạy lại để tránh sai dữ liệu hoặc phát sinh chi phí lặp.",
          duration: 10000,
        });
      } else if (syncStatus.status === "failed" || syncStatus.status === "interrupted") {
        const label =
          syncStatus.status === "interrupted" || syncStatus.phase === "cancelled"
            ? "Cập nhật kho bị gián đoạn"
            : "Lỗi cập nhật kho";
        toast.error(`${label}: ${syncStatus.error || "Không xác định"}`);
      }
    }
  }, [syncStatus, queryClient, triggerInspect]);

  const handleSyncUnknownConflict = useCallback(
    (err: Error, actionLabel: string) => {
      setSyncOutcomeUnknownState({
        message: `${actionLabel} bị chặn (HTTP 409 sync_outcome_unknown): ${err.message}`,
        jobIdSnapshot: syncStatus?.job_id ?? null,
        updatedAtSnapshot: syncStatus?.updated_at ?? null,
      });
      void queryClient.invalidateQueries({ queryKey: ["vault-sync-status"] });
      triggerInspect(false);
      toast.warning("Chưa xác định được kết quả cập nhật trước", {
        description:
          "Có tiến trình khác đang chạy hoặc phiên trước dừng đột ngột. Hệ thống không tự chạy lại để tránh lặp chi phí.",
        duration: 10000,
      });
    },
    [queryClient, syncStatus?.job_id, syncStatus?.updated_at, triggerInspect]
  );

  const syncMutation = useMutation({
    mutationFn: () =>
      getSyncIdempotencyController().execute((opts) => myragApi.startVaultSync(opts)),
    retry: false,
    onSuccess: (job) => {
      setSyncOutcomeUnknownState(null);
      if (job.job_id) {
        sawRunningJobRef.current = job.job_id;
      }
      queryClient.setQueryData(["vault-sync-status"], job);
    },
    onError: (err: Error) => {
      if (isSyncOutcomeUnknownError(err)) {
        handleSyncUnknownConflict(err, "Cập nhật kho");
        return;
      }
      toast.error(`Lỗi đồng bộ kho: ${err.message}`);
    },
  });

  const gdriveMutation = useMutation({
    mutationFn: myragApi.syncGDrive,
    retry: false,
    onSuccess: (rep) => {
      setSyncOutcomeUnknownState(null);
      queryClient.invalidateQueries({ queryKey: ["vault-tree"] });
      triggerInspect(false);
      toast.success(
        `Google Drive: +${rep.downloaded} tải, +${rep.exported} export, -${rep.deleted} xóa`
      );
    },
    onError: (err: Error) => {
      if (isSyncOutcomeUnknownError(err)) {
        handleSyncUnknownConflict(err, "Đồng bộ Google Drive");
        return;
      }
      toast.error(`Lỗi Google Drive: ${err.message}`);
    },
  });

  const scanConflictsMutation = useMutation({
    mutationFn: myragApi.scanDocsUpdate,
    retry: false,
    onSuccess: (rep) => {
      setSyncOutcomeUnknownState(null);
      queryClient.invalidateQueries({ queryKey: ["vault-tree"] });
      queryClient.invalidateQueries({ queryKey: ["doc-conflicts"] });
      triggerInspect(false);
      toast.success(
        `Đã quét xong: ${rep.new_conflicts.length} mâu thuẫn mới (${rep.total_pending_conflicts} đang chờ xem xét).`
      );
    },
    onError: (err: Error) => {
      if (isSyncOutcomeUnknownError(err)) {
        handleSyncUnknownConflict(err, "Quét mâu thuẫn");
        return;
      }
      toast.error(err.message);
    },
  });

  const enterNewSessionDraft = useCallback(
    (nextMode: WorkspaceMode = "chat") => {
      cancelPendingCitationRequests();
      searchAbortRef.current?.abort();
      setIsDraftNewSession(true);
      setDraftMode(nextMode);
      setManualSessionId(null);
      setInspectorState(null);
      setLiveSearchState({ sessionId: null, query: "", result: null, error: null });
      setSelectedSearchTurnId(null);
      setPinnedItems([]);
      setPinnedScopeMode("pinned_plus_retrieve");
      setMobileSidebarOpen(false);
    },
    [cancelPendingCitationRequests]
  );

  const renameSessionMutation = useMutation({
    mutationFn: ({ id, title }: { id: string; title: string }) => myragApi.renameSession(id, title),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["chat-sessions"] });
      toast.success("Đã đổi tên phiên");
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const deleteSessionMutation = useMutation({
    mutationFn: myragApi.deleteSession,
    onSuccess: (_, deletedId) => {
      queryClient.invalidateQueries({ queryKey: ["chat-sessions"] });
      if (activeSessionId === deletedId) {
        cancelPendingCitationRequests();
        setManualSessionId(null);
        setInspectorState(null);
        setLiveSearchState({ sessionId: null, query: "", result: null, error: null });
        setSelectedSearchTurnId(null);
      }
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const handleToggleFile = useCallback((fileId: string) => {
    setSelectedFileIds((prev) =>
      prev.includes(fileId) ? prev.filter((item) => item !== fileId) : [...prev, fileId]
    );
  }, []);

  const handleToggleCollectionFiles = useCallback((fileIds: string[]) => {
    if (fileIds.length === 0) return;
    setSelectedFileIds((prev) => {
      const allIn = fileIds.every((id) => prev.includes(id));
      if (allIn) {
        const drop = new Set(fileIds);
        return prev.filter((id) => !drop.has(id));
      }
      const next = new Set(prev);
      for (const id of fileIds) next.add(id);
      return Array.from(next);
    });
  }, []);

  const handleSendMessage = useCallback(
    async (query: string) => {
      if (isStreaming) return;
      const currentActive = sessions.find((s) => s.id === activeSessionId);
      let sid =
        currentActive && resolveSessionMode(currentActive) === "chat"
          ? currentActive.id
          : null;
      if (!sid) {
        const created = await myragApi.createSession([], { mode: "chat" });
        sid = created.id;
        setIsDraftNewSession(false);
        setManualSessionId(sid);
        await queryClient.invalidateQueries({ queryKey: ["chat-sessions"] });
      }

      const activePinnedPayload =
        pinnedItems.length > 0 ? toPinnedEvidencePayload(pinnedItems) : null;
      const activePinnedScope = pinnedItems.length > 0 ? pinnedScopeMode : undefined;

      const controller = new AbortController();
      abortControllerRef.current = controller;
      let sawStreamErrorToast = false;
      let currentAttemptId: string | null = null;

      streamingTextRef.current = "";
      setIsStreaming(true);
      setPendingUserQuery(query);
      setStreamingText("");
      setStreamingStatus("Đang đọc hiểu câu hỏi…");
      setStreamingVerification(null);
      setPendingMemoryCard(null);
      setPendingConflictCard(null);
      setRecordedInterruptedTurn((prev) => (prev?.sessionId === sid ? null : prev));

      try {
        await streamChat(
          {
            session_id: sid,
            query,
            collections: null,
            file_ids: selectedFileIds.length > 0 ? selectedFileIds : null,
            ...(activePinnedPayload ? { pinned_evidence: activePinnedPayload } : {}),
            ...(activePinnedScope ? { pinned_scope_mode: activePinnedScope } : {}),
          },
          {
            onAttempt: ({ attempt_id }) => {
              if (attempt_id) currentAttemptId = attempt_id;
            },
            onStatus: (msg, phase) => {
              setStreamingStatus(msg);
              if (phase === "verifying") {
                setStreamingVerification({ status: "verifying" });
              }
            },
            onToken: (piece) => {
              streamingTextRef.current += piece;
              setStreamingText((prev) => prev + piece);
            },
            onVerification: (ver) => setStreamingVerification(ver),
            onMemoryEvent: (evt) => {
              setPendingMemoryCard(evt);
              queryClient.invalidateQueries({ queryKey: ["user-memories"] });
            },
            onConflictEvent: (evt) => {
              setPendingConflictCard(evt);
              queryClient.invalidateQueries({ queryKey: ["doc-conflicts"] });
              queryClient.invalidateQueries({ queryKey: ["vault-tree"] });
              queryClient.invalidateQueries({ queryKey: ["vault-inspection"] });
            },
            onDone: () => {
              setRecordedInterruptedTurn((prev) => (prev?.sessionId === sid ? null : prev));
              if (activePinnedPayload) {
                setPinnedItems([]);
              }
            },
            onError: (detail) => {
              sawStreamErrorToast = true;
              toast.error(formatFriendlyError(detail), { duration: 8000 });
            },
          },
          controller.signal
        );
      } catch (err) {
        interruptSeqRef.current += 1;
        const interrupted = classifyStreamFailure({
          err,
          query,
          sessionId: sid,
          partialText: streamingTextRef.current,
          sequence: interruptSeqRef.current,
          attemptId: currentAttemptId,
        });
        setRecordedInterruptedTurn(interrupted);

        if (interrupted.reasonKind === "aborted") {
          toast.info("Đã dừng tạo câu trả lời.");
        } else if (!sawStreamErrorToast) {
          toast.error(formatFriendlyError(interrupted.detail), { duration: 8000 });
        }
      } finally {
        abortControllerRef.current = null;
        streamingTextRef.current = "";
        setIsStreaming(false);
        setPendingUserQuery(null);
        setStreamingStatus("");
        setStreamingText("");
        setStreamingVerification(null);
        await queryClient.invalidateQueries({ queryKey: ["chat-messages", sid] });
        await queryClient.invalidateQueries(
          { queryKey: ["unresolved-attempts", sid] },
          { cancelRefetch: true }
        );
        await queryClient.invalidateQueries({ queryKey: ["chat-sessions"] });
      }
    },
    [
      activeSessionId,
      isStreaming,
      pinnedItems,
      pinnedScopeMode,
      queryClient,
      selectedFileIds,
      sessions,
    ]
  );

  const handleExecuteLocalSearch = useCallback(
    async (
      rawQuery: string,
      options?: {
        formatFilter?: string;
        selectedFileIdsOverride?: string[];
        forceNewSession?: boolean;
        saveToHistory?: boolean;
        bypassCache?: boolean;
      }
    ) => {
      const cleanQuery = rawQuery.trim();
      if (!cleanQuery) return;

      const saveToHistory = options?.saveToHistory ?? true;
      const bypassCache = options?.bypassCache ?? false;
      const formatToUse = options?.formatFilter ?? searchFormatFilter;
      setSearchFormatFilter(formatToUse);
      setSearchFormatOverride(null);
      if (saveToHistory) {
        recordRecentSearch(cleanQuery);
      }

      searchAbortRef.current?.abort();
      const controller = new AbortController();
      searchAbortRef.current = controller;

      setIsSearching(true);
      setInspectorState(null);

      try {
        const currentActive = sessions.find((s) => s.id === activeSessionId);
        let sid =
          !options?.forceNewSession &&
          currentActive &&
          resolveSessionMode(currentActive) === "search"
            ? currentActive.id
            : null;
        let createdNewSession = false;

        if (!sid) {
          const created = await myragApi.createSession([], {
            mode: "search",
            title: "Tra cứu mới",
          });
          sid = created.id;
          createdNewSession = true;
          queryClient.setQueryData<ChatSession[]>(["chat-sessions"], (prev) => [
            created,
            ...(prev ?? []).filter((s) => s.id !== created.id),
          ]);
        }

        setIsDraftNewSession(false);
        setManualSessionId(sid);
        if (saveToHistory) {
          setSelectedSearchTurnId(null);
        }
        setLiveSearchState((prev) => ({
          sessionId: sid,
          query: cleanQuery,
          result: saveToHistory ? null : prev.sessionId === sid ? prev.result : null,
          error: null,
        }));

        const baseSelectedFileIds =
          options?.selectedFileIdsOverride !== undefined
            ? options.selectedFileIdsOverride
            : selectedFileIds;
        const activeVaultFiles = (tree?.collections ?? []).flatMap((col) =>
          col.files.filter((f) => !f.lifecycle_status || f.lifecycle_status === "active")
        );
        const resolved = resolveSearchFormatQueryParams({
          formatId: formatToUse,
          vaultFiles: activeVaultFiles,
          selectedFileIds: baseSelectedFileIds,
        });

        const resp = await myragApi.searchVault(
          {
            query: cleanQuery,
            session_id: sid,
            collections: null,
            file_ids: resolved.fileIds,
            source_kind: resolved.sourceKind,
            limit: 40,
            offset: 0,
            save_to_history: saveToHistory,
            bypass_cache: bypassCache,
          },
          { signal: controller.signal }
        );

        if (controller.signal.aborted) return;
        const cacheKey = buildLocalSearchCacheKey({
          query: cleanQuery,
          selectedFileIds: baseSelectedFileIds,
          formatId: resolved.formatId,
          vaultStamp: vaultCacheStamp,
        });
        setSearchResultCache((prev) => putLocalSearchCacheEntry(prev, cacheKey, resp));
        setLiveSearchState({
          sessionId: sid,
          query: cleanQuery,
          result: resp,
          error: null,
        });
        if (saveToHistory || createdNewSession) {
          await queryClient.invalidateQueries({ queryKey: ["chat-sessions"] });
          await queryClient.invalidateQueries({ queryKey: ["chat-messages", sid] });
        }
      } catch (err) {
        if (extractApiErrorInfo(err).isAborted) return;
        const msg =
          err instanceof Error ? formatFriendlyError(err.message) : "Không thể thực hiện tra cứu.";
        toast.error(msg);
        setLiveSearchState((prev) => ({
          ...prev,
          query: cleanQuery,
          error: msg,
        }));
        if (saveToHistory) {
          void queryClient.invalidateQueries({ queryKey: ["chat-sessions"] });
        }
      } finally {
        if (searchAbortRef.current === controller) {
          searchAbortRef.current = null;
        }
        setIsSearching(false);
      }
    },
    [
      activeSessionId,
      queryClient,
      recordRecentSearch,
      searchFormatFilter,
      selectedFileIds,
      sessions,
      tree,
      vaultCacheStamp,
    ]
  );

  const handleBridgeItemsToAi = useCallback(
    async (incoming: PinnedEvidenceItem[], initialQuery?: string) => {
      if (incoming.length === 0) return;
      cancelPendingCitationRequests();
      const currentActive = sessions.find((s) => s.id === activeSessionId);
      const isCurrentEmptyChat =
        Boolean(currentActive) &&
        resolveSessionMode(currentActive) === "chat" &&
        messages.length === 0 &&
        !isDraftNewSession;

      const sourceSearchSessionId =
        currentActive && resolveSessionMode(currentActive) === "search"
          ? currentActive.id
          : null;

      let targetChatId = isCurrentEmptyChat ? currentActive!.id : null;
      if (!targetChatId) {
        const created = await myragApi.createSession([], {
          mode: "chat",
          title: "Cuộc trò chuyện mới",
          source_session_id: sourceSearchSessionId,
        });
        targetChatId = created.id;
        await queryClient.invalidateQueries({ queryKey: ["chat-sessions"] });
      }

      const base = isCurrentEmptyChat ? pinnedItems : [];
      const merged = addPinnedEvidence(base, incoming);
      if (merged.truncatedCount > 0) {
        toast.info("Đã đạt giới hạn 12 nguồn đính kèm; các nguồn vượt quá được bỏ qua.");
      }

      setPinnedItems(merged.items);
      setPinnedScopeMode("pinned_plus_retrieve");
      setIsDraftNewSession(false);
      setDraftMode("chat");
      setManualSessionId(targetChatId);
      setInspectorState(null);
      setLiveSearchState({ sessionId: null, query: "", result: null, error: null });

      if (initialQuery && initialQuery.trim()) {
        // Optional immediate ask if invoked with a query
        void handleSendMessage(initialQuery.trim());
      }
    },
    [
      activeSessionId,
      cancelPendingCitationRequests,
      handleSendMessage,
      isDraftNewSession,
      messages.length,
      pinnedItems,
      queryClient,
      sessions,
    ]
  );

  const handleFallbackSearchToAi = useCallback(
    async (query: string) => {
      const clean = query.trim();
      const currentActive = sessions.find((s) => s.id === activeSessionId);
      const sourceSearchSessionId =
        currentActive && resolveSessionMode(currentActive) === "search"
          ? currentActive.id
          : null;
      const created = await myragApi.createSession([], {
        mode: "chat",
        title: "Cuộc trò chuyện mới",
        source_session_id: sourceSearchSessionId,
      });
      await queryClient.invalidateQueries({ queryKey: ["chat-sessions"] });
      setPinnedItems([]);
      setIsDraftNewSession(false);
      setDraftMode("chat");
      setManualSessionId(created.id);
      setInspectorState(null);
      setLiveSearchState({ sessionId: null, query: "", result: null, error: null });
      if (clean) {
        void handleSendMessage(clean);
      }
    },
    [activeSessionId, handleSendMessage, queryClient, sessions]
  );

  const handleOpenSearchHitSource = useCallback(
    (hit: LocalSearchHit, allHits: LocalSearchHit[]) => {
      cancelPendingCitationRequests();
      const idx = allHits.findIndex((h) => h.hit_id === hit.hit_id);
      const safeHits = idx >= 0 ? allHits : [hit];
      const safeIdx = idx >= 0 ? idx : 0;
      setInspectorState({
        messageId: null,
        origin: "live",
        isLocalSearch: true,
        citations: safeHits.map(searchHitToCitation),
        sourceIndices: safeHits.map((_, i) => i),
        hitIds: safeHits.map((h) => h.hit_id),
        index: safeIdx,
        ambiguityNotice: null,
      });
    },
    [cancelPendingCitationRequests]
  );

  const handleStopStreaming = useCallback(() => {
    abortControllerRef.current?.abort();
  }, []);

  const handleResolveCitation = useCallback(
    async (citations: CitationItem[], label: string, messageId: string) => {
      cancelPendingCitationRequests();
      const seq = resolveSeqRef.current;
      const controller = new AbortController();
      resolveAbortRef.current = controller;
      try {
        const res = await myragApi.resolveCitation(label, citations, {
          signal: controller.signal,
        });
        if (seq !== resolveSeqRef.current) return;
        if (
          res.state === "resolved" &&
          res.primary_index !== null &&
          res.primary_index >= 0 &&
          res.primary_index < citations.length
        ) {
          setInspectorState({
            messageId,
            origin: "historical",
            citations,
            sourceIndices: citations.map((_, i) => i),
            index: res.primary_index,
            ambiguityNotice: null,
          });
          return;
        }
        if (res.state === "ambiguous" && res.evidence_refs.length > 0) {
          const mapped = mapResolvedIndicesForInspector(citations, res.indices, res.evidence_refs);
          toast.warning(res.reason || "Trích dẫn có thể khớp nhiều tài liệu trong lượt này.");
          setInspectorState({
            messageId,
            origin: "historical",
            citations: mapped.citations,
            sourceIndices: mapped.sourceIndices,
            index: 0,
            ambiguityNotice:
              res.reason ||
              "Trích dẫn thiếu tên tài liệu và có nhiều nguồn ứng viên; vui lòng tự kiểm tra từng nguồn.",
          });
          return;
        }
        toast.warning(res.reason || "Trích dẫn không khớp bằng chứng trong lượt hiện tại.");
      } catch (err) {
        if (seq !== resolveSeqRef.current || extractApiErrorInfo(err).isAborted) return;
        toast.error(err instanceof Error ? err.message : "Không thể kiểm tra trích dẫn.");
      } finally {
        if (resolveAbortRef.current === controller) {
          resolveAbortRef.current = null;
        }
      }
    },
    [cancelPendingCitationRequests]
  );

  const handleSaveSettings = async (payload: SettingsUpdatePayload) => {
    await myragApi.updateSettings(payload);
    await queryClient.invalidateQueries({ queryKey: ["app-settings"] });
    toast.success("Đã lưu cài đặt");
  };

  const pendingConflictsCount = conflicts.filter((c) => c.resolution_status === "pending").length;
  const activeSession = sessions.find((s) => s.id === activeSessionId);
  const activeSessionMode: WorkspaceMode = activeSession
    ? resolveSessionMode(activeSession)
    : draftMode;
  const savedSearchTurns =
    activeSessionMode === "search" ? extractSavedSearchTurns(messages) : [];
  const activeSavedTurn =
    savedSearchTurns.find((t) => t.id === selectedSearchTurnId) ??
    savedSearchTurns[savedSearchTurns.length - 1] ??
    null;
  const activeTurnId = activeSavedTurn?.id ?? null;
  const vaultFiles = (tree?.collections ?? []).flatMap((col) =>
    col.files.filter((f) => !f.lifecycle_status || f.lifecycle_status === "active")
  );
  const selectedFiles = vaultFiles
    .filter((f) => selectedFileIds.includes(f.id))
    .map((f) => ({ id: f.id, title: f.title }));
  const effectiveSearchFormatFilter =
    liveSearchState.sessionId === activeSessionId
      ? searchFormatFilter
      : searchFormatOverride &&
          searchFormatOverride.sessionId === activeSessionId &&
          searchFormatOverride.turnId === activeTurnId
        ? searchFormatOverride.formatId
        : activeSavedTurn
          ? inferFormatFilterFromSavedTurn(activeSavedTurn, vaultFiles, selectedFileIds)
          : searchFormatFilter;
  const activeSearchResult =
    liveSearchState.sessionId === activeSessionId && liveSearchState.result
      ? liveSearchState.result
      : activeSavedTurn
        ? {
            query: activeSavedTurn.query,
            session_id: activeSessionId,
            matched_terms: activeSavedTurn.matchedTerms,
            elapsed_ms: activeSavedTurn.elapsedMs,
            engine: "local_fts_duckdb",
            counts: activeSavedTurn.counts,
            results: activeSavedTurn.results,
          }
        : null;
  const activeSearchQuery =
    (liveSearchState.sessionId === activeSessionId && liveSearchState.query) ||
    activeSavedTurn?.query ||
    "";
  const activeSearchError =
    liveSearchState.sessionId === activeSessionId ? liveSearchState.error : null;
  const activeAllCacheKey = activeSearchQuery
    ? buildLocalSearchCacheKey({
        query: activeSearchQuery,
        selectedFileIds,
        formatId: "all",
        vaultStamp: vaultCacheStamp,
      })
    : null;
  const baseAllCounts =
    (activeAllCacheKey ? searchResultCache[activeAllCacheKey]?.counts : null) ??
    (effectiveSearchFormatFilter === "all" && activeSearchResult
      ? activeSearchResult.counts
      : activeSavedTurn && activeSavedTurn.sourceKind === "all" && selectedFileIds.length === 0
        ? activeSavedTurn.counts
        : null);

  const showCentralOmnibox =
    isDraftNewSession ||
    (!activeSession && !isSearching && !isStreaming && !pendingUserQuery && !activeSearchError) ||
    (Boolean(activeSession) &&
      !isLoadingMessages &&
      messages.length === 0 &&
      pinnedItems.length === 0 &&
      !pendingUserQuery &&
      !isStreaming &&
      !isSearching &&
      !activeSearchResult &&
      !activeSearchError);
  const unresolvedAttemptsQueryError = unresolvedAttemptsError
    ? unresolvedAttemptsQueryErrObj instanceof Error
      ? unresolvedAttemptsQueryErrObj.message
      : "Không thể tải danh sách lượt chưa hoàn tất."
    : null;
  const {
    interruptedTurn: activeInterruptedTurn,
    incompleteError: unresolvedAttemptsIncompleteError,
  } = resolveInterruptedWorkspaceState({
    sessionId: activeSessionId,
    isStreaming,
    recordedTurn: recordedInterruptedTurn,
    unresolvedAttemptsResult: unresolvedAttemptsError ? null : unresolvedAttemptsResult,
    unresolvedAttemptsQueryError,
    isUnresolvedAttemptsLoading: isLoadingUnresolvedAttempts,
    isMessagesLoading: isLoadingMessages,
    messages,
    dismissedKeys: dismissedInterruptKeys,
  });

  const isSyncRunning = syncMutation.isPending || syncStatus?.status === "running";
  const parsedCheckedAtMs = inspection?.checked_at ? Date.parse(inspection.checked_at) : Number.NaN;
  const effectiveCheckedAtMs = Number.isFinite(parsedCheckedAtMs) ? parsedCheckedAtMs : null;

  useEffect(() => {
    if (isLoadingInspection || isFetchingInspection || inspectionQueryError) {
      return;
    }
    if (lastInspectAttemptAtRef.current !== null) {
      return;
    }
    if (
      inspection === null ||
      shouldCheckDiffOnFocus({
        lastCheckedAtMs: effectiveCheckedAtMs,
        nowMs: Date.now(),
        isChecking: isCheckingDiff,
        isSyncing: isSyncRunning,
      })
    ) {
      triggerInspect(false);
    }
  }, [
    effectiveCheckedAtMs,
    inspection,
    inspectionQueryError,
    isCheckingDiff,
    isFetchingInspection,
    isLoadingInspection,
    isSyncRunning,
    triggerInspect,
  ]);

  useEffect(() => {
    const checkOnReturn = () => {
      if (document.visibilityState && document.visibilityState !== "visible") {
        return;
      }
      const attemptMs = lastInspectAttemptAtRef.current;
      const lastCheckedAtMs =
        effectiveCheckedAtMs !== null && attemptMs !== null
          ? Math.max(effectiveCheckedAtMs, attemptMs)
          : (effectiveCheckedAtMs ?? attemptMs);
      if (
        shouldCheckDiffOnFocus({
          lastCheckedAtMs,
          nowMs: Date.now(),
          isChecking: isCheckingDiff,
          isSyncing: isSyncRunning,
        })
      ) {
        triggerInspect(false);
      }
    };
    window.addEventListener("focus", checkOnReturn);
    document.addEventListener("visibilitychange", checkOnReturn);
    return () => {
      window.removeEventListener("focus", checkOnReturn);
      document.removeEventListener("visibilitychange", checkOnReturn);
    };
  }, [effectiveCheckedAtMs, isCheckingDiff, isSyncRunning, triggerInspect]);

  const isSyncOutcomeUnknownActive =
    syncOutcomeUnknownState !== null &&
    (syncStatus?.status === "running" ||
      syncStatus?.status === "unknown" ||
      ((syncStatus?.job_id ?? null) === syncOutcomeUnknownState.jobIdSnapshot &&
        (syncStatus?.updated_at ?? null) === syncOutcomeUnknownState.updatedAtSnapshot));

  const vaultStatus = deriveVaultStatusDisplay({
    tree,
    inspection,
    inspectionError: inspectionHasError,
    inspectionErrorMessage:
      inspectionErrObj instanceof Error ? inspectionErrObj.message : undefined,
    isCheckingDiff,
    lastCheckedAt: inspection?.checked_at ?? null,
    syncStatus,
    syncOutcomeUnknown: isSyncOutcomeUnknownActive,
    syncOutcomeUnknownMessage: isSyncOutcomeUnknownActive
      ? syncOutcomeUnknownState?.message
      : undefined,
    nowMs: syncStatusUpdatedAt > 0 ? syncStatusUpdatedAt : undefined,
    pendingConflictsCount,
  });

  const conflictPendingDiff =
    inspection && inspection.scan_complete && inspection.pending_changes !== null
      ? {
          added: inspection.added,
          modified: inspection.modified,
          deleted: inspection.deleted,
          version_pairs: [],
          total_changes: inspection.pending_changes,
        }
      : undefined;

  return (
    <div className="flex h-dvh w-screen overflow-hidden bg-background text-foreground">
      <div
        className={
          mobileSidebarOpen
            ? "fixed inset-y-0 left-0 z-40 flex w-72 shrink-0 overflow-hidden md:static md:transition-[width] md:duration-200 md:ease-[cubic-bezier(0.22,1,0.36,1)] motion-reduce:transition-none"
            : desktopSidebarOpen
              ? "hidden md:flex md:w-72 shrink-0 overflow-hidden md:transition-[width] md:duration-200 md:ease-[cubic-bezier(0.22,1,0.36,1)] motion-reduce:transition-none"
              : "hidden md:flex md:w-14 shrink-0 overflow-hidden md:transition-[width] md:duration-200 md:ease-[cubic-bezier(0.22,1,0.36,1)] motion-reduce:transition-none"
        }
      >
        <VaultSidebar
          tree={tree}
          selectedFileIds={selectedFileIds}
          onToggleFile={handleToggleFile}
          onToggleCollectionFiles={handleToggleCollectionFiles}
          onSelectAllScope={() => setSelectedFileIds([])}
          onInspectFile={(file) => {
            setInspectingFile(file);
            setMobileSidebarOpen(false);
          }}
          onSyncVault={() => syncMutation.mutate()}
          isSyncing={isSyncRunning}
          isSyncStarting={syncMutation.isPending}
          syncProgress={syncStatus?.status === "running" ? syncStatus : null}
          vaultStatus={vaultStatus}
          isCheckingDiff={isCheckingDiff}
          onCheckDiff={() => triggerInspect(true)}
          onOpenTroubleshoot={() => {
            setSettingsInitialTab("troubleshoot");
            setSettingsOpen(true);
            setMobileSidebarOpen(false);
          }}
          gdriveConfigured={Boolean(settings?.gdrive_configured)}
          onSyncGDrive={() => gdriveMutation.mutate()}
          isSyncingGDrive={gdriveMutation.isPending}
          memoryCount={memories.length}
          pendingConflictsCount={pendingConflictsCount}
          onOpenMemories={() => setMemoriesOpen(true)}
          onOpenConflicts={() => setConflictsOpen(true)}
          sessions={sessions}
          activeSessionId={activeSessionId}
          onSelectSession={(id) => {
            cancelPendingCitationRequests();
            searchAbortRef.current?.abort();
            if (activeSessionId && activeSessionId !== id) {
              void queryClient.cancelQueries({
                queryKey: ["unresolved-attempts", activeSessionId],
              });
            }
            const picked = sessions.find((s) => s.id === id);
            setIsDraftNewSession(false);
            setDraftMode(resolveSessionMode(picked));
            setManualSessionId(id);
            setInspectorState(null);
            setLiveSearchState({ sessionId: null, query: "", result: null, error: null });
            setSelectedSearchTurnId(null);
            setPinnedItems([]);
            setMobileSidebarOpen(false);
          }}
          onNewSession={() => enterNewSessionDraft(draftMode)}
          onRenameSession={async (id, title) => {
            await renameSessionMutation.mutateAsync({ id, title });
          }}
          onDeleteSession={(id) => deleteSessionMutation.mutate(id)}
          onOpenSettings={() => {
            setSettingsInitialTab("basic");
            setSettingsOpen(true);
          }}
          hasAppUpdate={Boolean(
            backgroundUpdateCheck?.update_available || systemVersion?.pending_update
          )}
          onOpenQuickSwitcher={() => setQuickSwitcherOpen(true)}
          onToggleDesktopSidebar={() => setDesktopSidebarOpen((prev) => !prev)}
          collapsed={!desktopSidebarOpen && !mobileSidebarOpen}
        />
      </div>

      {mobileSidebarOpen && (
        <div
          className="fixed inset-0 z-30 bg-black/40 md:hidden"
          onClick={() => setMobileSidebarOpen(false)}
        />
      )}

      {showCentralOmnibox ? (
        <CentralOmnibox
          mode={activeSession ? activeSessionMode : draftMode}
          onChangeMode={(next) => {
            setDraftMode(next);
            if (activeSession && resolveSessionMode(activeSession) !== next) {
              enterNewSessionDraft(next);
            }
          }}
          vaultFiles={vaultFiles}
          selectedFiles={selectedFiles}
          onClearScope={() => setSelectedFileIds([])}
          formatFilter={searchFormatFilter}
          onChangeFormatFilter={setSearchFormatFilter}
          recentSearches={recentSearches}
          onClearRecentSearches={clearRecentSearches}
          onSubmitChat={(q) => void handleSendMessage(q)}
          onSubmitSearch={(q, fmt) => void handleExecuteLocalSearch(q, { formatFilter: fmt })}
          isSearching={isSearching}
          isStreaming={isStreaming}
          searchError={activeSearchError}
          onToggleSidebar={() => setMobileSidebarOpen((v) => !v)}
          onOpenQuickSwitcher={() => setQuickSwitcherOpen(true)}
        />
      ) : activeSessionMode === "search" ? (
        <SearchWorkspace
          key={activeSessionId ?? "search"}
          session={activeSession}
          vaultFiles={vaultFiles}
          selectedFiles={selectedFiles}
          onClearFileScope={() => {
            setSelectedFileIds([]);
            if (activeSearchQuery) {
              void handleExecuteLocalSearch(activeSearchQuery, {
                formatFilter: effectiveSearchFormatFilter,
                selectedFileIdsOverride: [],
                saveToHistory: false,
              });
            }
          }}
          activeQuery={activeSearchQuery}
          formatFilter={effectiveSearchFormatFilter}
          baseAllCounts={baseAllCounts}
          onChangeFormatFilter={(nextFormat) => {
            setSearchFormatFilter(nextFormat);
            setSearchFormatOverride({
              sessionId: activeSessionId,
              turnId: activeTurnId,
              formatId: nextFormat,
            });
            setInspectorState(null);
            if (!activeSearchQuery) return;

            const allKey = buildLocalSearchCacheKey({
              query: activeSearchQuery,
              selectedFileIds,
              formatId: "all",
              vaultStamp: vaultCacheStamp,
            });
            const targetKey = buildLocalSearchCacheKey({
              query: activeSearchQuery,
              selectedFileIds,
              formatId: nextFormat,
              vaultStamp: vaultCacheStamp,
            });

            const cachedTarget = searchResultCache[targetKey];
            if (cachedTarget) {
              searchAbortRef.current?.abort();
              setLiveSearchState({
                sessionId: activeSessionId,
                query: activeSearchQuery,
                result: cachedTarget,
                error: null,
              });
              return;
            }

            const baseAllResult =
              searchResultCache[allKey] ??
              (effectiveSearchFormatFilter === "all" && activeSearchResult
                ? activeSearchResult
                : null);

            if (baseAllResult) {
              const derived = deriveLocalFilteredSearchResult({
                baseResult: baseAllResult,
                targetFormatId: nextFormat,
                vaultFiles,
                selectedFileIds,
                pageLimit: 40,
              });
              if (derived) {
                searchAbortRef.current?.abort();
                setSearchResultCache((prev) => {
                  let updated = prev;
                  if (!updated[allKey]) {
                    updated = putLocalSearchCacheEntry(updated, allKey, baseAllResult);
                  }
                  return putLocalSearchCacheEntry(updated, targetKey, derived);
                });
                setLiveSearchState({
                  sessionId: activeSessionId,
                  query: activeSearchQuery,
                  result: derived,
                  error: null,
                });
                return;
              }
              if (!searchResultCache[allKey]) {
                setSearchResultCache((prev) =>
                  putLocalSearchCacheEntry(prev, allKey, baseAllResult)
                );
              }
            }

            void handleExecuteLocalSearch(activeSearchQuery, {
              formatFilter: nextFormat,
              saveToHistory: false,
            });
          }}
          searchResult={activeSearchResult}
          savedTurns={savedSearchTurns}
          selectedTurnId={activeSavedTurn?.id ?? null}
          onSelectSavedTurn={(turnId) => {
            const pickedTurn = savedSearchTurns.find((t) => t.id === turnId);
            setSelectedSearchTurnId(turnId);
            setLiveSearchState({ sessionId: null, query: "", result: null, error: null });
            setSearchFormatOverride(null);
            if (pickedTurn) {
              setSearchFormatFilter(
                inferFormatFilterFromSavedTurn(pickedTurn, vaultFiles, selectedFileIds)
              );
            }
            setInspectorState(null);
          }}
          isSearching={isSearching}
          searchError={activeSearchError}
          onExecuteSearch={(q, fmt) => void handleExecuteLocalSearch(q, { formatFilter: fmt })}
          onRefreshSearch={() => {
            if (!activeSearchQuery) return;
            setSearchResultCache((prev) =>
              removeLocalSearchCacheEntriesForScope(prev, {
                query: activeSearchQuery,
                selectedFileIds,
                vaultStamp: vaultCacheStamp,
              })
            );
            void handleExecuteLocalSearch(activeSearchQuery, {
              formatFilter: effectiveSearchFormatFilter,
              saveToHistory: false,
              bypassCache: true,
            });
          }}
          onResetFiltersAndSearch={() => {
            setSelectedFileIds([]);
            setSearchFormatFilter("all");
            if (activeSearchQuery) {
              void handleExecuteLocalSearch(activeSearchQuery, {
                formatFilter: "all",
                selectedFileIdsOverride: [],
                saveToHistory: false,
              });
            }
          }}
          onFallbackAskAi={(q) => void handleFallbackSearchToAi(q)}
          onSwitchToChatMode={() => enterNewSessionDraft("chat")}
          activePreviewHitId={
            inspectorState?.isLocalSearch && inspectorState.hitIds
              ? (inspectorState.hitIds[inspectorState.index] ?? null)
              : null
          }
          onOpenSource={(hit) =>
            handleOpenSearchHitSource(hit, activeSearchResult?.results ?? [hit])
          }
          onAskAiSingle={(hit) => void handleBridgeItemsToAi([searchHitToPinnedEvidence(hit)])}
          onAskAiMultiple={(items) => void handleBridgeItemsToAi(items)}
          onToggleSidebar={() => setMobileSidebarOpen((v) => !v)}
          onOpenQuickSwitcher={() => setQuickSwitcherOpen(true)}
        />
      ) : (
        <ChatWorkspace
          session={activeSession}
          messages={messages}
          vaultFiles={vaultFiles}
          selectedFiles={selectedFiles}
          onClearScope={() => setSelectedFileIds([])}
          pinnedItems={pinnedItems}
          pinnedScopeMode={pinnedScopeMode}
          onChangePinnedScopeMode={setPinnedScopeMode}
          onRemovePinnedItem={(key) => setPinnedItems((prev) => removePinnedEvidence(prev, key))}
          onClearPinnedItems={() => setPinnedItems([])}
          onPreviewPinnedCitation={(cits, idx) => {
            cancelPendingCitationRequests();
            setInspectorState({
              messageId: null,
              origin: "live",
              isLocalSearch: true,
              citations: cits,
              sourceIndices: cits.map((_, i) => i),
              index: idx,
              ambiguityNotice: null,
            });
          }}
          onSwitchToSearchMode={() => enterNewSessionDraft("search")}
          pendingUserQuery={pendingUserQuery}
          streamingText={streamingText}
          streamingStatus={streamingStatus}
          streamingVerification={streamingVerification}
          pendingMemoryCard={pendingMemoryCard}
          pendingConflictCard={pendingConflictCard}
          onApproveMemory={async (content) => {
            await myragApi.createMemory(content);
            await queryClient.invalidateQueries({ queryKey: ["user-memories"] });
            setPendingMemoryCard(null);
            toast.success("Đã lưu vào ghi nhớ");
          }}
          onDismissMemoryCard={() => setPendingMemoryCard(null)}
          onUndoAutoMemory={async (id) => {
            await myragApi.deleteMemory(id);
            await queryClient.invalidateQueries({ queryKey: ["user-memories"] });
            setPendingMemoryCard(null);
            toast.success("Đã hoàn tác ghi nhớ vừa lưu");
          }}
          onOpenConflicts={() => setConflictsOpen(true)}
          isStreaming={isStreaming}
          onSendMessage={handleSendMessage}
          onStopStreaming={handleStopStreaming}
          interruptedTurn={activeInterruptedTurn}
          onRetryInterrupted={(retryQuery) => void handleSendMessage(retryQuery)}
          onDismissInterrupted={(key) => {
            const matchingAttemptId =
              activeInterruptedTurn?.dismissKey === key ? activeInterruptedTurn.attemptId : null;
            setDismissedInterruptKeys((prev) => ({
              ...prev,
              [key]: true,
              ...(matchingAttemptId ? { [`attempt:${matchingAttemptId}`]: true } : {}),
            }));
            setRecordedInterruptedTurn((prev) => (prev?.dismissKey === key ? null : prev));
          }}
          unresolvedAttemptsIncompleteError={unresolvedAttemptsIncompleteError}
          isReloadingUnresolvedAttempts={isFetchingUnresolvedAttempts}
          onReloadUnresolvedAttempts={() => {
            void refetchUnresolvedAttempts();
          }}
          onSelectCitation={(cits, idx, messageId) => {
            cancelPendingCitationRequests();
            setInspectorState({
              messageId,
              origin: "historical",
              citations: cits,
              sourceIndices: cits.map((_, i) => i),
              index: idx,
              ambiguityNotice: null,
            });
          }}
          onResolveCitation={handleResolveCitation}
          selectedChunkId={selectedCitation?.chunk_id ?? null}
          selectedCitationRef={
            inspectorState
              ? { messageId: inspectorState.messageId, sourceIndex: selectedSourceIndex }
              : null
          }
          onToggleSidebar={() => setMobileSidebarOpen((v) => !v)}
          onOpenQuickSwitcher={() => setQuickSwitcherOpen(true)}
        />
      )}

      <CitationInspector
        citations={inspectorState?.citations ?? []}
        activeIndex={inspectorState?.index ?? 0}
        onNavigate={(idx) => {
          cancelPendingCitationRequests();
          setInspectorState((prev) => (prev ? { ...prev, index: idx } : null));
        }}
        fullContent={citationPreviewEvaluation?.resolvedContent ?? undefined}
        pageImageUrl={citationPreviewEvaluation?.resolvedPageImageUrl}
        tabularPreview={citationPreviewEvaluation?.resolvedTabularPreview}
        previewEvaluation={citationPreviewEvaluation}
        ambiguityNotice={inspectorState?.ambiguityNotice}
        isLocalSearchPreview={Boolean(inspectorState?.isLocalSearch)}
        onAskAiAboutCurrent={
          inspectorState?.isLocalSearch &&
          selectedCitation &&
          citationToPinnedEvidence(selectedCitation)
            ? (cit) => {
                const pinned = citationToPinnedEvidence(cit);
                if (pinned) {
                  void handleBridgeItemsToAi([pinned]);
                }
              }
            : undefined
        }
        onClose={() => {
          cancelPendingCitationRequests();
          setInspectorState(null);
        }}
      />

      <MemoryDialog
        open={memoriesOpen}
        onOpenChange={setMemoriesOpen}
        memories={memories}
        onCreate={async (content) => {
          await myragApi.createMemory(content);
          await queryClient.invalidateQueries({ queryKey: ["user-memories"] });
          toast.success("Đã thêm ghi nhớ mới");
        }}
        onUpdate={async (id, content) => {
          await myragApi.updateMemory(id, content);
          await queryClient.invalidateQueries({ queryKey: ["user-memories"] });
          toast.success("Đã cập nhật ghi nhớ");
        }}
        onDelete={async (id) => {
          await myragApi.deleteMemory(id);
          await queryClient.invalidateQueries({ queryKey: ["user-memories"] });
          toast.success("Đã xóa ghi nhớ");
        }}
      />

      <ConflictDialog
        open={conflictsOpen}
        onOpenChange={setConflictsOpen}
        conflicts={conflicts}
        pendingDiff={conflictPendingDiff}
        isScanning={scanConflictsMutation.isPending}
        onScanUpdates={async () => {
          await scanConflictsMutation.mutateAsync();
        }}
        onResolve={async (cid, action, note) => {
          await myragApi.resolveConflict(cid, action, note);
          await queryClient.invalidateQueries({ queryKey: ["doc-conflicts"] });
          await queryClient.invalidateQueries({ queryKey: ["vault-tree"] });
          toast.success("Đã lưu lựa chọn xử lý tài liệu");
        }}
      />

      <SettingsDialog
        open={settingsOpen}
        onOpenChange={setSettingsOpen}
        initialTab={settingsInitialTab}
        totalVaultFiles={tree?.total_files ?? 0}
        lastSyncedTimeText={vaultStatus.syncedTimeText}
        settings={settings}
        securityPosture={securityPosture}
        telemetrySummary={telemetrySummary}
        onSave={handleSaveSettings}
        onApplyCalibration={async (thresholds) => {
          const res = await myragApi.applyCalibration(thresholds);
          await queryClient.invalidateQueries({ queryKey: ["app-settings"] });
          await queryClient.invalidateQueries({ queryKey: ["telemetry-summary"] });
          toast.success(res.message);
        }}
        onTokenSaved={() => {
          toast.success("Đã lưu mật khẩu phiên truy cập");
          queryClient.invalidateQueries();
        }}
        systemVersion={systemVersion}
        initialUpdateCheck={backgroundUpdateCheck}
        onUpdateStateChanged={() => {
          void queryClient.invalidateQueries({ queryKey: ["system-version"] });
          void queryClient.invalidateQueries({ queryKey: ["system-update-check"] });
        }}
      />

      <FileOutlineDialog
        file={inspectingFile}
        open={Boolean(inspectingFile)}
        onOpenChange={(open) => {
          if (!open) setInspectingFile(null);
        }}
        onSelectOnlyFile={(fileId) => setSelectedFileIds([fileId])}
      />

      <QuickSwitcherDialog
        open={quickSwitcherOpen}
        onOpenChange={setQuickSwitcherOpen}
        sessions={sessions}
        files={vaultFiles}
        onSelectSession={(id) => {
          cancelPendingCitationRequests();
          searchAbortRef.current?.abort();
          const picked = sessions.find((s) => s.id === id);
          setIsDraftNewSession(false);
          setDraftMode(resolveSessionMode(picked));
          setManualSessionId(id);
          setInspectorState(null);
          setLiveSearchState({ sessionId: null, query: "", result: null, error: null });
          setSelectedSearchTurnId(null);
          setPinnedItems([]);
          setMobileSidebarOpen(false);
        }}
        onNewSession={() => enterNewSessionDraft(draftMode)}
        onSearchVault={(q) => {
          setDraftMode("search");
          void handleExecuteLocalSearch(q, {
            forceNewSession: activeSessionMode !== "search",
          });
        }}
        onSelectFileScope={(fileId) => setSelectedFileIds([fileId])}
        onInspectFile={(file) => setInspectingFile(file)}
        onOpenMemories={() => setMemoriesOpen(true)}
        onOpenConflicts={() => setConflictsOpen(true)}
        onOpenSettings={() => {
          setSettingsInitialTab("basic");
          setSettingsOpen(true);
        }}
      />
    </div>
  );
}
