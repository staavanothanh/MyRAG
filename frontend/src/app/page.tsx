"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { ChatWorkspace } from "@/components/ChatWorkspace";
import { CitationInspector } from "@/components/CitationInspector";
import { ConflictDialog } from "@/components/ConflictDialog";
import { FileOutlineDialog } from "@/components/FileOutlineDialog";
import { MemoryDialog } from "@/components/MemoryDialog";
import { QuickSwitcherDialog } from "@/components/QuickSwitcherDialog";
import { SettingsDialog, type SettingsTab } from "@/components/SettingsDialog";
import { VaultSidebar } from "@/components/VaultSidebar";
import {
  type CitationItem,
  type ConflictEventPayload,
  formatFriendlyError,
  type MemoryEventPayload,
  myragApi,
  type SettingsUpdatePayload,
  streamChat,
  type VaultFileItem,
  type VerificationResult,
} from "@/lib/api";
import {
  deriveVaultStatusDisplay,
  shouldCheckDiffOnFocus,
} from "@/lib/knowledgeMaintenance";

export default function HomePage() {
  const queryClient = useQueryClient();
  const [manualSessionId, setManualSessionId] = useState<string | null>(null);
  const [selectedFileIds, setSelectedFileIds] = useState<string[]>([]);
  const [inspectorState, setInspectorState] = useState<{
    citations: CitationItem[];
    index: number;
    ambiguityNotice?: string | null;
  } | null>(null);
  const resolveSeqRef = useRef(0);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [settingsInitialTab, setSettingsInitialTab] = useState<SettingsTab>("basic");
  const [memoriesOpen, setMemoriesOpen] = useState(false);
  const [conflictsOpen, setConflictsOpen] = useState(false);
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);
  const [desktopSidebarOpen, setDesktopSidebarOpen] = useState(true);
  const [quickSwitcherOpen, setQuickSwitcherOpen] = useState(false);
  const [inspectingFile, setInspectingFile] = useState<VaultFileItem | null>(null);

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
  const abortControllerRef = useRef<AbortController | null>(null);

  const { data: tree } = useQuery({
    queryKey: ["vault-tree"],
    queryFn: myragApi.getVaultTree,
  });

  const { data: sessions = [] } = useQuery({
    queryKey: ["chat-sessions"],
    queryFn: myragApi.listSessions,
  });

  const activeSessionId = manualSessionId ?? sessions[0]?.id ?? null;

  const { data: settings } = useQuery({
    queryKey: ["app-settings"],
    queryFn: myragApi.getSettings,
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
    data: pendingDiff,
    isFetching: isCheckingDiff,
    isError: pendingDiffError,
    error: pendingDiffErrObj,
    dataUpdatedAt: pendingDiffUpdatedAt,
    refetch: refetchPendingDiff,
  } = useQuery({
    queryKey: ["pending-diff"],
    queryFn: myragApi.getPendingDiff,
  });

  const { data: messages = [] } = useQuery({
    queryKey: ["chat-messages", activeSessionId],
    queryFn: () => myragApi.listMessages(activeSessionId!),
    enabled: Boolean(activeSessionId),
  });

  const selectedCitation =
    inspectorState !== null ? (inspectorState.citations[inspectorState.index] ?? null) : null;

  const isChunkCitation =
    Boolean(selectedCitation) &&
    selectedCitation?.source_type !== "tabular" &&
    (selectedCitation?.chunk_id ?? 0) > 0;

  const { data: chunkDetail } = useQuery({
    queryKey: ["chunk-detail", selectedCitation?.chunk_id],
    queryFn: () => myragApi.getChunkDetail(selectedCitation!.chunk_id),
    enabled: isChunkCitation,
  });

  const isTabularCitation =
    selectedCitation?.source_type === "tabular" &&
    Boolean(selectedCitation.file_id) &&
    Boolean(selectedCitation.sheet_name);

  const { data: tabularPreview } = useQuery({
    queryKey: [
      "tabular-preview",
      selectedCitation?.file_id,
      selectedCitation?.sheet_name,
      selectedCitation?.row_index,
    ],
    queryFn: () =>
      myragApi.getTabularPreview(
        selectedCitation!.file_id,
        selectedCitation!.sheet_name!,
        selectedCitation!.row_index ?? 1
      ),
    enabled: isTabularCitation,
  });

  const sawRunningJobRef = useRef<string | null>(null);
  const notifiedJobRef = useRef<string | null>(null);

  const { data: syncStatus } = useQuery({
    queryKey: ["vault-sync-status"],
    queryFn: myragApi.getVaultSyncStatus,
    refetchInterval: (query) => (query.state.data?.status === "running" ? 1500 : false),
  });

  useEffect(() => {
    if (!syncStatus?.job_id) return;
    if (syncStatus.status === "running") {
      sawRunningJobRef.current = syncStatus.job_id;
      return;
    }
    if (
      sawRunningJobRef.current === syncStatus.job_id &&
      notifiedJobRef.current !== syncStatus.job_id &&
      (syncStatus.status === "completed" || syncStatus.status === "failed")
    ) {
      notifiedJobRef.current = syncStatus.job_id;
      queryClient.invalidateQueries({ queryKey: ["vault-tree"] });
      queryClient.invalidateQueries({ queryKey: ["pending-diff"] });
      queryClient.invalidateQueries({ queryKey: ["doc-conflicts"] });
      if (syncStatus.status === "completed" && syncStatus.result) {
        const rep = syncStatus.result;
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
        } else {
          toast.success(
            `Cập nhật kho xong (+${rep.added} mới, ~${rep.updated} sửa, -${rep.deleted} xóa)`
          );
        }
      } else if (syncStatus.status === "failed") {
        toast.error(`Lỗi cập nhật kho: ${syncStatus.error || "Không xác định"}`);
      }
    }
  }, [syncStatus, queryClient]);

  const syncMutation = useMutation({
    mutationFn: myragApi.startVaultSync,
    onSuccess: (job) => {
      if (job.job_id) {
        sawRunningJobRef.current = job.job_id;
      }
      queryClient.setQueryData(["vault-sync-status"], job);
    },
    onError: (err: Error) => {
      toast.error(`Lỗi đồng bộ kho: ${err.message}`);
    },
  });

  const gdriveMutation = useMutation({
    mutationFn: myragApi.syncGDrive,
    onSuccess: (rep) => {
      queryClient.invalidateQueries({ queryKey: ["vault-tree"] });
      queryClient.invalidateQueries({ queryKey: ["pending-diff"] });
      toast.success(
        `Google Drive: +${rep.downloaded} tải, +${rep.exported} export, -${rep.deleted} xóa`
      );
    },
    onError: (err: Error) => {
      toast.error(`Lỗi Google Drive: ${err.message}`);
    },
  });

  const scanConflictsMutation = useMutation({
    mutationFn: myragApi.scanDocsUpdate,
    onSuccess: (rep) => {
      queryClient.invalidateQueries({ queryKey: ["vault-tree"] });
      queryClient.invalidateQueries({ queryKey: ["pending-diff"] });
      queryClient.invalidateQueries({ queryKey: ["doc-conflicts"] });
      toast.success(
        `Đã quét xong: ${rep.new_conflicts.length} mâu thuẫn mới (${rep.total_pending_conflicts} đang chờ xem xét).`
      );
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const createSessionMutation = useMutation({
    mutationFn: () => myragApi.createSession([]),
    onSuccess: (session) => {
      queryClient.invalidateQueries({ queryKey: ["chat-sessions"] });
      setManualSessionId(session.id);
      setInspectorState(null);
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const renameSessionMutation = useMutation({
    mutationFn: ({ id, title }: { id: string; title: string }) => myragApi.renameSession(id, title),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["chat-sessions"] });
      toast.success("Đã đổi tên cuộc trò chuyện");
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const deleteSessionMutation = useMutation({
    mutationFn: myragApi.deleteSession,
    onSuccess: (_, deletedId) => {
      queryClient.invalidateQueries({ queryKey: ["chat-sessions"] });
      if (activeSessionId === deletedId) {
        setManualSessionId(null);
        setInspectorState(null);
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
      let sid = activeSessionId;
      if (!sid) {
        const created = await myragApi.createSession([]);
        sid = created.id;
        setManualSessionId(sid);
        await queryClient.invalidateQueries({ queryKey: ["chat-sessions"] });
      }

      const controller = new AbortController();
      abortControllerRef.current = controller;

      setIsStreaming(true);
      setPendingUserQuery(query);
      setStreamingText("");
      setStreamingStatus("Đang đọc hiểu câu hỏi…");
      setStreamingVerification(null);
      setPendingMemoryCard(null);
      setPendingConflictCard(null);

      try {
        await streamChat(
          {
            session_id: sid,
            query,
            collections: null,
            file_ids: selectedFileIds.length > 0 ? selectedFileIds : null,
          },
          {
            onStatus: (msg, phase) => {
              setStreamingStatus(msg);
              if (phase === "verifying") {
                setStreamingVerification({ status: "verifying" });
              }
            },
            onToken: (piece) => setStreamingText((prev) => prev + piece),
            onVerification: (ver) => setStreamingVerification(ver),
            onMemoryEvent: (evt) => {
              setPendingMemoryCard(evt);
              queryClient.invalidateQueries({ queryKey: ["user-memories"] });
            },
            onConflictEvent: (evt) => {
              setPendingConflictCard(evt);
              queryClient.invalidateQueries({ queryKey: ["doc-conflicts"] });
              queryClient.invalidateQueries({ queryKey: ["vault-tree"] });
              queryClient.invalidateQueries({ queryKey: ["pending-diff"] });
            },
            onError: (detail) => {
              toast.error(formatFriendlyError(detail), { duration: 8000 });
            },
          },
          controller.signal
        );
      } catch (err) {
        const isAborted =
          (err instanceof DOMException && err.name === "AbortError") ||
          (err instanceof Error && err.name === "AbortError");
        if (isAborted) {
          toast.info("Đã dừng tạo câu trả lời.");
        } else {
          toast.error(err instanceof Error ? err.message : "Lỗi kết nối phản hồi");
        }
      } finally {
        abortControllerRef.current = null;
        setIsStreaming(false);
        setPendingUserQuery(null);
        setStreamingStatus("");
        setStreamingText("");
        setStreamingVerification(null);
        await queryClient.invalidateQueries({ queryKey: ["chat-messages", sid] });
        await queryClient.invalidateQueries({ queryKey: ["chat-sessions"] });
      }
    },
    [activeSessionId, isStreaming, queryClient, selectedFileIds]
  );

  const handleStopStreaming = useCallback(() => {
    abortControllerRef.current?.abort();
  }, []);

  const handleResolveCitation = useCallback(
    async (citations: CitationItem[], label: string) => {
      const seq = ++resolveSeqRef.current;
      try {
        const res = await myragApi.resolveCitation(label, citations);
        if (seq !== resolveSeqRef.current) return;
        if (
          res.state === "resolved" &&
          res.primary_index !== null &&
          res.primary_index >= 0 &&
          res.primary_index < citations.length
        ) {
          setInspectorState({
            citations,
            index: res.primary_index,
            ambiguityNotice: null,
          });
          return;
        }
        if (res.state === "ambiguous" && res.evidence_refs.length > 0) {
          toast.warning(res.reason || "Trích dẫn có thể khớp nhiều tài liệu trong lượt này.");
          setInspectorState({
            citations: res.evidence_refs,
            index: 0,
            ambiguityNotice:
              res.reason ||
              "Trích dẫn thiếu tên tài liệu và có nhiều nguồn ứng viên; vui lòng tự kiểm tra từng nguồn.",
          });
          return;
        }
        toast.warning(res.reason || "Trích dẫn không khớp bằng chứng trong lượt hiện tại.");
      } catch (err) {
        if (seq !== resolveSeqRef.current) return;
        toast.error(err instanceof Error ? err.message : "Không thể kiểm tra trích dẫn.");
      }
    },
    []
  );

  const handleSaveSettings = async (payload: SettingsUpdatePayload) => {
    await myragApi.updateSettings(payload);
    await queryClient.invalidateQueries({ queryKey: ["app-settings"] });
    toast.success("Đã lưu cài đặt");
  };

  const pendingConflictsCount = conflicts.filter((c) => c.resolution_status === "pending").length;
  const activeSession = sessions.find((s) => s.id === activeSessionId);
  const vaultFiles = (tree?.collections ?? []).flatMap((col) =>
    col.files.filter((f) => !f.lifecycle_status || f.lifecycle_status === "active")
  );
  const selectedFiles = vaultFiles
    .filter((f) => selectedFileIds.includes(f.id))
    .map((f) => ({ id: f.id, title: f.title }));

  const isSyncRunning = syncMutation.isPending || syncStatus?.status === "running";
  const lastCheckedAtIso =
    pendingDiff !== undefined && pendingDiffUpdatedAt > 0 && !pendingDiffError
      ? new Date(pendingDiffUpdatedAt).toISOString()
      : null;

  useEffect(() => {
    const checkOnReturn = () => {
      if (document.visibilityState && document.visibilityState !== "visible") {
        return;
      }
      if (
        shouldCheckDiffOnFocus({
          lastCheckedAtMs: pendingDiffUpdatedAt > 0 ? pendingDiffUpdatedAt : null,
          nowMs: Date.now(),
          isChecking: isCheckingDiff,
          isSyncing: isSyncRunning,
        })
      ) {
        void refetchPendingDiff();
      }
    };
    window.addEventListener("focus", checkOnReturn);
    document.addEventListener("visibilitychange", checkOnReturn);
    return () => {
      window.removeEventListener("focus", checkOnReturn);
      document.removeEventListener("visibilitychange", checkOnReturn);
    };
  }, [isCheckingDiff, isSyncRunning, pendingDiffUpdatedAt, refetchPendingDiff]);

  const vaultStatus = deriveVaultStatusDisplay({
    tree,
    pendingDiff,
    pendingDiffError,
    pendingDiffErrorMessage:
      pendingDiffErrObj instanceof Error ? pendingDiffErrObj.message : undefined,
    isCheckingDiff,
    lastCheckedAt: lastCheckedAtIso,
    syncStatus,
    pendingConflictsCount,
  });

  return (
    <div className="flex h-dvh w-screen overflow-hidden bg-background text-foreground">
      <div
        className={
          mobileSidebarOpen
            ? "fixed inset-y-0 left-0 z-40 flex md:static"
            : desktopSidebarOpen
              ? "hidden md:flex"
              : "hidden"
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
          syncProgress={syncStatus?.status === "running" ? syncStatus : null}
          vaultStatus={vaultStatus}
          pendingDiff={pendingDiff}
          isCheckingDiff={isCheckingDiff}
          onCheckDiff={() => void refetchPendingDiff()}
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
            setManualSessionId(id);
            setMobileSidebarOpen(false);
          }}
          onNewSession={() => {
            createSessionMutation.mutate();
            setMobileSidebarOpen(false);
          }}
          onRenameSession={async (id, title) => {
            await renameSessionMutation.mutateAsync({ id, title });
          }}
          onDeleteSession={(id) => deleteSessionMutation.mutate(id)}
          onOpenSettings={() => {
            setSettingsInitialTab("basic");
            setSettingsOpen(true);
          }}
        />
      </div>

      {mobileSidebarOpen && (
        <div
          className="fixed inset-0 z-30 bg-black/40 md:hidden"
          onClick={() => setMobileSidebarOpen(false)}
        />
      )}

      <ChatWorkspace
        session={activeSession}
        messages={messages}
        vaultFiles={vaultFiles}
        selectedFiles={selectedFiles}
        onClearScope={() => setSelectedFileIds([])}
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
        onSelectCitation={(cits, idx) =>
          setInspectorState({ citations: cits, index: idx, ambiguityNotice: null })
        }
        onResolveCitation={handleResolveCitation}
        selectedChunkId={selectedCitation?.chunk_id ?? null}
        onToggleSidebar={() => setMobileSidebarOpen((v) => !v)}
        desktopSidebarOpen={desktopSidebarOpen}
        onToggleDesktopSidebar={() => setDesktopSidebarOpen((v) => !v)}
        onOpenQuickSwitcher={() => setQuickSwitcherOpen(true)}
      />

      <CitationInspector
        citations={inspectorState?.citations ?? []}
        activeIndex={inspectorState?.index ?? 0}
        onNavigate={(idx) =>
          setInspectorState((prev) => (prev ? { ...prev, index: idx } : null))
        }
        fullContent={chunkDetail?.content}
        pageImageUrl={chunkDetail?.page_image_url}
        tabularPreview={tabularPreview}
        ambiguityNotice={inspectorState?.ambiguityNotice}
        onClose={() => setInspectorState(null)}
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
        pendingDiff={pendingDiff}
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
          setManualSessionId(id);
          setMobileSidebarOpen(false);
        }}
        onNewSession={() => {
          createSessionMutation.mutate();
          setMobileSidebarOpen(false);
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
