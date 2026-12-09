"use client";

import { useState } from "react";
import {
  AlertTriangle,
  Bookmark,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Clock,
  CloudDownload,
  FolderOpen,
  ListFilter,
  ListTree,
  MessageSquare,
  MessageSquarePlus,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  Pencil,
  RefreshCw,
  Scale,
  Search,
  Settings,
  Sun,
  Trash2,
  Wrench,
  X,
  XCircle,
} from "@/components/icons/Icons8";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import type {
  ChatSession,
  SyncJobStatusResponse,
  VaultFileItem,
  VaultTreeResponse,
} from "@/lib/api";
import {
  formatSyncProgressLabel,
  type VaultStatusDisplay,
} from "@/lib/knowledgeMaintenance";
import {
  filterAndCountSessions,
  resolveSessionMode,
  type SessionFilterKind,
} from "@/lib/localSearch";
import { useTheme } from "@/lib/stores/theme-store";
import { cn } from "@/lib/utils";

const SESSION_PREVIEW_COUNT = 5;

interface VaultSidebarProps {
  tree: VaultTreeResponse | undefined;
  selectedFileIds: string[];
  onToggleFile: (fileId: string) => void;
  onToggleCollectionFiles: (fileIds: string[]) => void;
  onSelectAllScope: () => void;
  onInspectFile: (file: VaultFileItem) => void;
  onSyncVault: () => void;
  isSyncing: boolean;
  isSyncStarting?: boolean;
  syncProgress?: SyncJobStatusResponse | null;
  vaultStatus: VaultStatusDisplay;
  isCheckingDiff: boolean;
  onCheckDiff: () => void;
  onOpenTroubleshoot: () => void;
  gdriveConfigured: boolean;
  onSyncGDrive: () => void;
  isSyncingGDrive: boolean;
  memoryCount: number;
  pendingConflictsCount: number;
  onOpenMemories: () => void;
  onOpenConflicts: () => void;
  sessions: ChatSession[];
  activeSessionId: string | null;
  onSelectSession: (id: string) => void;
  onNewSession: () => void;
  onRenameSession: (id: string, title: string) => Promise<void>;
  onDeleteSession: (id: string) => void;
  onOpenSettings: () => void;
  hasAppUpdate?: boolean;
  onOpenQuickSwitcher?: () => void;
  onToggleDesktopSidebar?: () => void;
  collapsed?: boolean;
}

function formatVaultFileStatus(f: { lifecycle_status?: string; status: string }): string {
  if (f.lifecycle_status && f.lifecycle_status !== "active") {
    if (f.lifecycle_status === "archived" || f.lifecycle_status === "superseded") {
      return "Bản cũ";
    }
    return f.lifecycle_status;
  }
  if (f.status === "indexed") return "Sẵn sàng";
  if (f.status === "processing" || f.status === "indexing") return "Đang xử lý";
  if (f.status === "error" || f.status === "failed") return "Lỗi đọc";
  return f.status;
}

export function VaultSidebar({
  tree,
  selectedFileIds,
  onToggleFile,
  onToggleCollectionFiles,
  onSelectAllScope,
  onInspectFile,
  onSyncVault,
  isSyncing,
  isSyncStarting = false,
  syncProgress,
  vaultStatus,
  isCheckingDiff,
  onCheckDiff,
  onOpenTroubleshoot,
  gdriveConfigured,
  onSyncGDrive,
  isSyncingGDrive,
  memoryCount,
  pendingConflictsCount,
  onOpenMemories,
  onOpenConflicts,
  sessions,
  activeSessionId,
  onSelectSession,
  onNewSession,
  onRenameSession,
  onDeleteSession,
  onOpenSettings,
  hasAppUpdate = false,
  onOpenQuickSwitcher,
  onToggleDesktopSidebar,
  collapsed = false,
}: VaultSidebarProps) {
  const { isDark, setTheme } = useTheme();
  const [collapsedFolders, setCollapsedFolders] = useState<Record<string, boolean>>({});
  const [sidebarFilter, setSidebarFilter] = useState("");
  const [sessionModeFilter, setSessionModeFilter] = useState<SessionFilterKind>("all");
  const [showFilter, setShowFilter] = useState(false);
  const [showAllSessions, setShowAllSessions] = useState(false);
  const [showVaultDetails, setShowVaultDetails] = useState(false);
  const [showVaultPanel, setShowVaultPanel] = useState(false);
  const [showTechnicalDetails, setShowTechnicalDetails] = useState(false);
  const [editingSessionId, setEditingSessionId] = useState<string | null>(null);
  const [editTitleDraft, setEditTitleDraft] = useState("");
  const [renamingBusy, setRenamingBusy] = useState(false);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);

  const allSelected = selectedFileIds.length === 0;
  const normalizedFilter = sidebarFilter.trim().toLowerCase();
  const { counts: sessionCounts, filtered: visibleSessions } = filterAndCountSessions(
    sessions,
    sessionModeFilter,
    sidebarFilter
  );
  const hasHiddenActiveSession = visibleSessions
    .slice(SESSION_PREVIEW_COUNT)
    .some((s) => s.id === activeSessionId);
  const shouldShowAllSessions =
    showAllSessions || Boolean(normalizedFilter) || hasHiddenActiveSession;
  const displayedSessions = shouldShowAllSessions
    ? visibleSessions
    : visibleSessions.slice(0, SESSION_PREVIEW_COUNT);
  const hiddenSessionCount = visibleSessions.length - displayedSessions.length;

  const visibleCollections = (tree?.collections ?? [])
    .map((col) => {
      if (!normalizedFilter) return col;
      const colMatch =
        col.name.toLowerCase().includes(normalizedFilter) ||
        (col.name === "root" && "thư mục gốc".includes(normalizedFilter));
      const matchedFiles = colMatch
        ? col.files
        : col.files.filter((f) => f.title.toLowerCase().includes(normalizedFilter));
      return { ...col, files: matchedFiles };
    })
    .filter((col) => col.files.length > 0 || !normalizedFilter);

  const isRunningSyncActive = Boolean(
    syncProgress &&
      syncProgress.status === "running" &&
      !vaultStatus.isRunningStale &&
      !vaultStatus.syncOutcomeUnknown
  );
  const isHealthyCompact =
    vaultStatus.tone === "ok" && !isRunningSyncActive && vaultStatus.conflictsCount === 0;

  const commitRename = async (id: string) => {
    const clean = editTitleDraft.trim();
    if (!clean || renamingBusy) {
      setEditingSessionId(null);
      return;
    }
    setRenamingBusy(true);
    try {
      await onRenameSession(id, clean);
      setEditingSessionId(null);
    } finally {
      setRenamingBusy(false);
    }
  };

  return (
    <aside className="flex h-full w-72 md:w-full min-w-0 shrink-0 flex-col overflow-hidden border-r border-border bg-sidebar text-sidebar-foreground">
      {/* Header: brand + quick search + collapse */}
      <div className="flex h-12 shrink-0 items-center justify-between px-2 overflow-hidden">
        <div
          aria-hidden={collapsed}
          className={cn(
            "flex items-center gap-2 overflow-hidden whitespace-nowrap transition-all duration-200 motion-reduce:transition-none",
            collapsed ? "w-0 opacity-0 pl-0 pointer-events-none" : "flex-1 opacity-100 pl-2"
          )}
        >
          <div className="h-2.5 w-2.5 rounded-full bg-primary shrink-0" />
          <span className="font-display text-base font-semibold tracking-tight">MyRAG</span>
        </div>
        <div className="flex items-center gap-0.5 shrink-0">
          {onOpenQuickSwitcher && (
            <Button
              variant="ghost"
              size="icon"
              tabIndex={collapsed ? -1 : undefined}
              aria-hidden={collapsed}
              className={cn(
                "text-muted-foreground hover:text-foreground overflow-hidden transition-all duration-150 motion-reduce:transition-none",
                collapsed
                  ? "w-0 h-8 p-0 opacity-0 pointer-events-none"
                  : "h-11 w-11 md:h-8 md:w-8 opacity-100"
              )}
              onClick={onOpenQuickSwitcher}
              title="Tìm nhanh (Ctrl+K)"
              aria-label="Tìm nhanh (Ctrl+K)"
            >
              <Search className="h-4 w-4 shrink-0" />
            </Button>
          )}
          {onToggleDesktopSidebar && (
            <Button
              variant="ghost"
              size="icon"
              className={cn(
                "hidden md:inline-flex h-8 text-muted-foreground hover:text-foreground transition-all duration-200 motion-reduce:transition-none",
                collapsed ? "w-10" : "w-8"
              )}
              onClick={onToggleDesktopSidebar}
              title={collapsed ? "Mở rộng thanh bên" : "Thu gọn thanh bên"}
              aria-label={collapsed ? "Mở rộng thanh bên" : "Thu gọn thanh bên"}
              aria-expanded={!collapsed}
            >
              {collapsed ? (
                <PanelLeftOpen className="h-4 w-4" />
              ) : (
                <PanelLeftClose className="h-4 w-4" />
              )}
            </Button>
          )}
        </div>
      </div>

      {/* Primary action + flat utility nav rows */}
      <div className="px-2 pb-2 space-y-1 shrink-0">
        <Button
          onClick={onNewSession}
          data-testid="sidebar-new-session"
          className="w-full h-9 justify-start gap-2.5 pl-3 pr-3 overflow-hidden mb-1.5"
          size="sm"
          title={collapsed ? "Phiên mới" : undefined}
          aria-label="Phiên mới"
        >
          <MessageSquarePlus className="h-4 w-4 shrink-0" />
          <span
            className={cn(
              "whitespace-nowrap transition-opacity duration-150 motion-reduce:transition-none",
              collapsed ? "opacity-0" : "opacity-100"
            )}
          >
            Phiên mới
          </span>
        </Button>

        <button
          type="button"
          onClick={onOpenMemories}
          title={collapsed ? `Ghi nhớ (${memoryCount})` : undefined}
          aria-label={`Ghi nhớ (${memoryCount})`}
          className="relative flex h-9 w-full items-center justify-between overflow-hidden rounded-md pl-3 pr-2.5 text-xs text-foreground/90 transition-colors hover:bg-sidebar-accent/70 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <span className="flex items-center gap-2.5 min-w-0">
            <Bookmark className="h-4 w-4 text-primary shrink-0" />
            <span
              className={cn(
                "whitespace-nowrap transition-opacity duration-150 motion-reduce:transition-none",
                collapsed ? "opacity-0" : "opacity-100"
              )}
            >
              Ghi nhớ
            </span>
          </span>
          <span
            className={cn(
              "font-mono text-[11px] tabular-nums text-muted-foreground transition-opacity duration-150 motion-reduce:transition-none",
              collapsed ? "opacity-0" : "opacity-100"
            )}
          >
            {memoryCount}
          </span>
        </button>

        <button
          type="button"
          onClick={onOpenConflicts}
          title={collapsed ? `Mâu thuẫn (${pendingConflictsCount})` : undefined}
          aria-label={`Mâu thuẫn (${pendingConflictsCount})`}
          className="relative flex h-9 w-full items-center justify-between overflow-hidden rounded-md pl-3 pr-2.5 text-xs text-foreground/90 transition-colors hover:bg-sidebar-accent/70 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <span className="flex items-center gap-2.5 min-w-0">
            <Scale
              className={cn(
                "h-4 w-4 shrink-0",
                pendingConflictsCount > 0 ? "text-warn" : "text-muted-foreground"
              )}
            />
            <span
              className={cn(
                "whitespace-nowrap transition-opacity duration-150 motion-reduce:transition-none",
                collapsed ? "opacity-0" : "opacity-100"
              )}
            >
              Mâu thuẫn
            </span>
          </span>
          {collapsed && pendingConflictsCount > 0 && (
            <span className="absolute right-2 top-2 h-2 w-2 rounded-full bg-warn ring-2 ring-sidebar" />
          )}
          {pendingConflictsCount > 0 ? (
            <span
              className={cn(
                "rounded-sm bg-warn-tint px-1.5 py-0.5 font-mono text-[11px] font-medium tabular-nums text-warn-deep transition-opacity duration-150 motion-reduce:transition-none",
                collapsed ? "opacity-0" : "opacity-100"
              )}
            >
              {pendingConflictsCount}
            </span>
          ) : (
            <span
              className={cn(
                "font-mono text-[11px] tabular-nums text-muted-foreground transition-opacity duration-150 motion-reduce:transition-none",
                collapsed ? "opacity-0" : "opacity-100"
              )}
            >
              0
            </span>
          )}
        </button>

        <button
          type="button"
          onClick={() => {
            if (collapsed && onToggleDesktopSidebar) {
              onToggleDesktopSidebar();
              setShowVaultPanel(true);
            } else {
              setShowVaultPanel((prev) => !prev);
            }
          }}
          aria-expanded={showVaultPanel}
          title={collapsed ? `Kho tài liệu (${tree?.total_files ?? 0})` : undefined}
          aria-label={`Kho tài liệu (${tree?.total_files ?? 0})`}
          className={cn(
            "relative flex h-9 w-full items-center justify-between overflow-hidden rounded-md pl-3 pr-2.5 text-xs text-foreground/90 transition-colors hover:bg-sidebar-accent/70 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
            showVaultPanel && !collapsed && "bg-sidebar-accent/70 text-foreground font-medium"
          )}
        >
          <span className="flex items-center gap-2.5 min-w-0">
            <FolderOpen className="h-4 w-4 text-primary shrink-0" />
            <span
              className={cn(
                "whitespace-nowrap transition-opacity duration-150 motion-reduce:transition-none",
                collapsed ? "opacity-0" : "opacity-100"
              )}
            >
              Kho tài liệu
            </span>
          </span>
          <span className="flex items-center gap-1.5 shrink-0">
            {vaultStatus.tone !== "ok" && vaultStatus.tone !== "neutral" && (
              <span
                className={cn(
                  "h-2 w-2 rounded-full shrink-0",
                  vaultStatus.tone === "destructive" ? "bg-destructive" : "bg-warn"
                )}
              />
            )}
            <span
              className={cn(
                "font-mono text-[11px] tabular-nums text-muted-foreground transition-opacity duration-150 motion-reduce:transition-none",
                collapsed ? "opacity-0" : "opacity-100"
              )}
            >
              {tree?.total_files ?? 0}
            </span>
          </span>
        </button>
      </div>

      {/* Unified scrollable workspace: sessions + vault */}
      <div
        className={cn(
          "flex-1 min-h-0 overflow-x-hidden",
          collapsed ? "overflow-y-hidden" : "overflow-y-auto"
        )}
      >
        <div
          aria-hidden={collapsed}
          inert={collapsed || undefined}
          className={cn(
            "w-72 px-3 py-2 space-y-4 transition-opacity duration-150 motion-reduce:transition-none",
            collapsed ? "opacity-0 pointer-events-none select-none" : "opacity-100"
          )}
        >
        {/* Vault section */}
        {showVaultPanel && (
        <section aria-label="Kho tài liệu" className="rounded-md border border-border/70 bg-background/40 p-2 space-y-2">
          <div className="flex items-center justify-between gap-2 px-1">
            <div className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground min-w-0">
              <FolderOpen className="h-3.5 w-3.5 shrink-0" />
              <span className="truncate">Kho tài liệu ({tree?.total_files ?? 0})</span>
            </div>
            <div className="flex items-center gap-1 shrink-0">
              {gdriveConfigured && (
                <Button
                  variant="ghost"
                  size="icon"
                  className="h-7 w-7 text-muted-foreground hover:text-foreground"
                  onClick={onSyncGDrive}
                  disabled={isSyncingGDrive}
                  title="Đồng bộ từ Google Drive"
                  aria-label="Đồng bộ từ Google Drive"
                >
                  <CloudDownload
                    className={cn(
                      "h-3.5 w-3.5",
                      isSyncingGDrive && "animate-pulse motion-reduce:animate-none"
                    )}
                  />
                </Button>
              )}
              <Button
                variant="outline"
                size="sm"
                className="h-7 px-2 text-xs gap-1 bg-sidebar-accent/50"
                onClick={onSyncVault}
                title="Cập nhật kho tài liệu"
                disabled={
                  isSyncing ||
                  vaultStatus.syncOutcomeUnknown ||
                  vaultStatus.syncOutcome === "unknown"
                }
              >
                <RefreshCw
                  className={cn(
                    "h-3 w-3",
                    isSyncing &&
                      !vaultStatus.isRunningStale &&
                      !vaultStatus.syncOutcomeUnknown &&
                      "animate-spin motion-reduce:animate-none"
                  )}
                />
                {vaultStatus.syncOutcomeUnknown ||
                vaultStatus.isRunningStale ||
                vaultStatus.syncOutcome === "unknown"
                  ? "Đang khóa"
                  : isSyncing
                    ? "Đang cập nhật"
                    : "Cập nhật"}
              </Button>
            </div>
          </div>

          {/* KM03 P0 Vault freshness: compact 1-line when healthy, full card when warn/error/syncing */}
          {isHealthyCompact ? (
            <div
              aria-live="polite"
              className="px-1 text-[11px] text-muted-foreground space-y-1"
            >
              <div
                className="flex items-center gap-1.5 min-w-0"
                title={`${vaultStatus.headline} — ${vaultStatus.detail}`}
              >
                <CheckCircle2 className="h-3 w-3 shrink-0 text-primary" />
                <span className="truncate tabular-nums">
                  {vaultStatus.syncedTimeText
                    ? `Đồng bộ ${vaultStatus.syncedTimeText}`
                    : vaultStatus.headline}
                </span>
              </div>
              <div className="flex items-center justify-between gap-2 pl-4">
                <button
                  type="button"
                  onClick={onCheckDiff}
                  disabled={isCheckingDiff || isSyncStarting}
                  className="rounded px-1.5 py-0.5 whitespace-nowrap hover:bg-sidebar-accent/70 hover:text-foreground disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  {isCheckingDiff ? "Đang kiểm tra..." : "Kiểm tra thay đổi"}
                </button>
                <button
                  type="button"
                  onClick={() => setShowVaultDetails((prev) => !prev)}
                  aria-expanded={showVaultDetails}
                  className="rounded px-1.5 py-0.5 whitespace-nowrap hover:bg-sidebar-accent/70 hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  {showVaultDetails ? "Thu gọn" : "Chi tiết"}
                </button>
              </div>
            </div>
          ) : (
            <div className="space-y-1.5">
              <div
                aria-live="polite"
                className={cn(
                  "rounded-md border px-2.5 py-2 text-xs space-y-1",
                  vaultStatus.tone === "warn" && "border-warn/45 bg-warn-tint text-warn-deep",
                  vaultStatus.tone === "destructive" &&
                    "border-destructive/45 bg-destructive-tint text-danger-deep",
                  vaultStatus.tone === "neutral" && "border-border bg-muted/35 text-foreground",
                  vaultStatus.tone === "ok" &&
                    "border-primary/35 bg-fern-tint/40 text-foreground"
                )}
              >
                <div className="flex items-start gap-1.5">
                  {vaultStatus.tone === "ok" ? (
                    <CheckCircle2 className="h-3.5 w-3.5 shrink-0 mt-0.5 text-primary" />
                  ) : vaultStatus.tone === "destructive" ? (
                    <XCircle className="h-3.5 w-3.5 shrink-0 mt-0.5 text-destructive" />
                  ) : vaultStatus.tone === "warn" ? (
                    <AlertTriangle className="h-3.5 w-3.5 shrink-0 mt-0.5 text-warn" />
                  ) : (
                    <Clock className="h-3.5 w-3.5 shrink-0 mt-0.5 text-muted-foreground" />
                  )}
                  <div className="min-w-0 flex-1 space-y-0.5">
                    <div className="font-medium leading-snug break-words">
                      {vaultStatus.headline}
                    </div>
                    <p className="text-[11px] leading-snug opacity-90 break-words">
                      {vaultStatus.detail}
                    </p>
                  </div>
                </div>

                {isRunningSyncActive &&
                  syncProgress &&
                  (() => {
                    const prog = formatSyncProgressLabel(syncProgress);
                    return (
                      <div className="pt-1 space-y-1">
                        <div className="flex items-center justify-between text-[11px] text-foreground">
                          <span className="truncate pr-2">{prog.label}</span>
                          {prog.countLabel && (
                            <span className="font-mono text-[11px] text-muted-foreground shrink-0">
                              {prog.countLabel}
                            </span>
                          )}
                        </div>
                        {prog.percent !== null && (
                          <div className="h-1 w-full overflow-hidden rounded-full bg-muted">
                            <div
                              className="h-full bg-primary transition-all duration-300 motion-reduce:transition-none"
                              style={{ width: `${prog.percent}%` }}
                            />
                          </div>
                        )}
                      </div>
                    );
                  })()}

                {vaultStatus.conflictsCount > 0 && (
                  <button
                    type="button"
                    onClick={onOpenConflicts}
                    className="mt-1 flex w-full items-center justify-between rounded border border-warn/40 bg-background/80 px-2 py-1 text-[11px] font-medium text-warn-deep hover:bg-background focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  >
                    <span>Mâu thuẫn cần xem: {vaultStatus.conflictsCount}</span>
                    <span>Xem →</span>
                  </button>
                )}
              </div>

              <div
                role="group"
                aria-label="Thao tác phụ kho tài liệu"
                className="flex items-center justify-between gap-1 text-[11px] text-muted-foreground px-0.5"
              >
                <button
                  type="button"
                  onClick={onCheckDiff}
                  disabled={isCheckingDiff || isSyncStarting}
                  className="rounded px-1.5 py-0.5 whitespace-nowrap hover:bg-sidebar-accent/70 hover:text-foreground disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  {isCheckingDiff ? "Đang kiểm tra..." : "Kiểm tra thay đổi"}
                </button>

                <button
                  type="button"
                  onClick={() => setShowVaultDetails((prev) => !prev)}
                  aria-expanded={showVaultDetails}
                  className="inline-flex items-center gap-0.5 rounded px-1.5 py-0.5 hover:bg-sidebar-accent/70 hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  <span>{showVaultDetails ? "Thu gọn" : "Chi tiết"}</span>
                </button>
              </div>
            </div>
          )}

          {showVaultDetails && (
            <div className="rounded-md border border-border bg-background p-2.5 text-[11px] space-y-2">
              <div className="space-y-1">
                <div className="font-medium text-foreground">Chi tiết thay đổi &amp; xử lý</div>
                {vaultStatus.scanComplete === false ||
                (vaultStatus.inspectionKind === "partial" &&
                  vaultStatus.pendingChangesCount === null) ? (
                  <div className="text-warn-deep space-y-0.5">
                    <div>Chưa quét hết toàn bộ thư mục; chưa xác định đủ số thay đổi.</div>
                    {vaultStatus.scanSkippedCount > 0 && (
                      <div className="text-muted-foreground break-words">
                        Mục bỏ qua: {vaultStatus.scanSkippedPaths.slice(0, 3).join(", ")}
                        {vaultStatus.scanSkippedPaths.length > 3
                          ? ` (+${vaultStatus.scanSkippedPaths.length - 3} mục)`
                          : ""}
                      </div>
                    )}
                  </div>
                ) : vaultStatus.diffCounts ? (
                  <div className="text-muted-foreground">
                    +{vaultStatus.diffCounts.added} mới · ~{vaultStatus.diffCounts.modified} sửa · -
                    {vaultStatus.diffCounts.deleted} xóa
                  </div>
                ) : (
                  <div className="text-muted-foreground">Chưa có dữ liệu đối chiếu thay đổi.</div>
                )}
                {vaultStatus.checkedTimeText && (
                  <div className="text-muted-foreground">
                    Kiểm tra lần cuối lúc {vaultStatus.checkedTimeText}
                  </div>
                )}
                {vaultStatus.syncedTimeText && (
                  <div className="text-muted-foreground">
                    Cập nhật xong lúc {vaultStatus.syncedTimeText}
                  </div>
                )}
                {vaultStatus.failedFileCount > 0 && (
                  <div className="text-destructive space-y-0.5">
                    <div>Tài liệu lỗi chưa đọc được: {vaultStatus.failedFileCount}</div>
                    {vaultStatus.fileErrorItems.length > 0 && (
                      <div className="text-[10px] text-muted-foreground break-words">
                        {vaultStatus.fileErrorItems
                          .slice(0, 3)
                          .map((item) => item.rel_path)
                          .join(", ")}
                        {vaultStatus.fileErrorItems.length > 3
                          ? ` (+${vaultStatus.fileErrorItems.length - 3} tệp)`
                          : ""}
                      </div>
                    )}
                  </div>
                )}
                {vaultStatus.unsupportedFileCount > 0 && (
                  <div className="text-warn-deep space-y-0.5">
                    <div>Tài liệu chưa hỗ trợ / cần OCR: {vaultStatus.unsupportedFileCount}</div>
                    {vaultStatus.unsupportedPaths.length > 0 && (
                      <div className="text-[10px] text-muted-foreground break-words">
                        {vaultStatus.unsupportedPaths.slice(0, 3).join(", ")}
                        {vaultStatus.unsupportedPaths.length > 3
                          ? ` (+${vaultStatus.unsupportedPaths.length - 3} tệp)`
                          : ""}
                      </div>
                    )}
                  </div>
                )}
              </div>

              {(vaultStatus.technicalErrors.length > 0 ||
                vaultStatus.technicalJobId ||
                vaultStatus.unknownDimensions.length > 0) && (
                <div className="border-t border-border/60 pt-1.5 space-y-1">
                  <button
                    type="button"
                    onClick={() => setShowTechnicalDetails((prev) => !prev)}
                    aria-expanded={showTechnicalDetails}
                    className="font-medium text-muted-foreground hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring rounded"
                  >
                    {showTechnicalDetails ? "Ẩn chi tiết kỹ thuật" : "Chi tiết kỹ thuật"}
                  </button>
                  {showTechnicalDetails && (
                    <div className="space-y-1 font-mono text-[10px] text-muted-foreground break-all">
                      {vaultStatus.technicalJobId && (
                        <div>Job: {vaultStatus.technicalJobId}</div>
                      )}
                      {vaultStatus.unknownDimensions.length > 0 && (
                        <div>
                          Chưa xác minh phía máy chủ: {vaultStatus.unknownDimensions.join(", ")} =
                          unknown
                        </div>
                      )}
                      {vaultStatus.technicalErrors.map((errMsg, idx) => (
                        <div key={idx} className="text-destructive">
                          • {errMsg}
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>
          )}

          {/* Vault scope tree */}
          <div className="space-y-1">
            <label className="flex items-center gap-2 rounded-md px-2 py-1 text-xs cursor-pointer hover:bg-sidebar-accent/60">
              <Checkbox checked={allSelected} onCheckedChange={onSelectAllScope} />
              <span className="font-medium">Tất cả tài liệu</span>
              <span className="ml-auto text-xs font-mono text-muted-foreground">
                {tree?.total_files ?? 0}
              </span>
            </label>

            {visibleCollections.map((col) => {
              const isOpen = !collapsedFolders[col.name];
              const colLabel = col.name === "root" ? "Thư mục gốc" : col.name;
              const activeFiles = col.files.filter(
                (f) => !f.lifecycle_status || f.lifecycle_status === "active"
              );
              const activeIds = activeFiles.map((f) => f.id);
              const checkedCount = activeIds.filter((fid) => selectedFileIds.includes(fid)).length;
              const folderChecked: boolean | "indeterminate" =
                activeIds.length > 0 && checkedCount === activeIds.length
                  ? true
                  : checkedCount > 0
                    ? "indeterminate"
                    : false;

              return (
                <div key={col.name} className="space-y-0.5">
                  <div className="flex items-center gap-1.5 rounded-md px-2 py-1 text-xs hover:bg-sidebar-accent/60">
                    <Checkbox
                      checked={folderChecked}
                      disabled={activeIds.length === 0}
                      onCheckedChange={() => onToggleCollectionFiles(activeIds)}
                      aria-label={`Chọn thư mục ${colLabel}`}
                    />
                    <button
                      type="button"
                      onClick={() =>
                        setCollapsedFolders((prev) => ({ ...prev, [col.name]: !prev[col.name] }))
                      }
                      className="flex flex-1 items-center gap-1 text-left truncate"
                    >
                      {isOpen ? (
                        <ChevronDown className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
                      ) : (
                        <ChevronRight className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
                      )}
                      <span className="truncate font-medium">{colLabel}</span>
                      <span className="ml-auto text-xs font-mono text-muted-foreground">
                        {col.file_count}
                      </span>
                    </button>
                  </div>
                  {isOpen && (
                    <div className="pl-5 space-y-0.5">
                      {col.files.map((f) => {
                        const isActive = !f.lifecycle_status || f.lifecycle_status === "active";
                        const isFileChecked = selectedFileIds.includes(f.id);
                        const showFileStatus = !(isActive && f.status === "indexed");
                        return (
                          <div
                            key={f.id}
                            className={cn(
                              "group flex items-center gap-1.5 rounded-md px-2 py-1 text-xs hover:bg-sidebar-accent/60",
                              !isActive
                                ? "text-muted-foreground/50 line-through"
                                : "text-foreground/90"
                            )}
                            title={f.effective_note || f.status_message || f.rel_path}
                          >
                            <label className="flex flex-1 items-center gap-2 min-w-0 cursor-pointer">
                              <Checkbox
                                checked={isFileChecked}
                                disabled={!isActive}
                                onCheckedChange={() => onToggleFile(f.id)}
                                aria-label={`Chọn tệp ${f.title}`}
                              />
                              <span className="truncate flex-1">{f.title}</span>
                            </label>
                            {isActive && (
                              <button
                                type="button"
                                onClick={() => onInspectFile(f)}
                                className="p-1 rounded text-muted-foreground hover:text-foreground hover:bg-background/70 opacity-100 md:opacity-0 md:group-hover:opacity-100 md:focus-within:opacity-100 shrink-0 transition-opacity"
                                title="Xem mục lục và thông tin tệp"
                                aria-label={`Xem thông tin và mục lục ${f.title}`}
                              >
                                <ListTree className="h-3.5 w-3.5" />
                              </button>
                            )}
                            {showFileStatus && (
                              <span className="shrink-0 text-[11px] text-muted-foreground">
                                {formatVaultFileStatus(f)}
                              </span>
                            )}
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>
              );
            })}

            {tree && tree.collections.length === 0 && (
              <div className="rounded-md border border-dashed border-border p-3 text-xs text-muted-foreground">
                Kho đang trống. Đặt tài liệu Word, PDF, Excel, CSV hoặc văn bản vào thư mục kho rồi
                bấm <strong>Cập nhật</strong>.
              </div>
            )}
          </div>
        </section>
        )}

        {/* Sessions section */}
        <section aria-label="Phiên làm việc" className="space-y-1.5">
          <div className="flex items-center justify-between px-1">
            <span className="text-xs font-medium text-muted-foreground">
              Phiên làm việc ({sessionCounts.all})
            </span>
            <button
              type="button"
              onClick={() => {
                if (showFilter && sidebarFilter) setSidebarFilter("");
                setShowFilter((prev) => !prev);
              }}
              aria-expanded={showFilter || Boolean(sidebarFilter)}
              aria-label="Lọc phiên làm việc và tài liệu"
              title="Lọc nhanh phiên hoặc tệp"
              className={cn(
                "rounded p-1 transition-colors hover:bg-sidebar-accent/70 hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                showFilter || sidebarFilter
                  ? "text-primary bg-sidebar-accent/80"
                  : "text-muted-foreground"
              )}
            >
              <ListFilter className="h-3.5 w-3.5" />
            </button>
          </div>

          {/* 3 compact segmented tabs on one clean row: Tất cả · Trò chuyện · Tra cứu */}
          <div
            role="tablist"
            aria-label="Lọc loại phiên"
            className="flex w-full items-center gap-0.5 rounded-[5px] border border-border bg-muted/45 p-0.5"
          >
            {(
              [
                { value: "all", label: "Tất cả", count: sessionCounts.all },
                { value: "chat", label: "Trò chuyện", count: sessionCounts.chat },
                { value: "search", label: "Tra cứu", count: sessionCounts.search },
              ] as const
            ).map((pill) => {
              const active = sessionModeFilter === pill.value;
              return (
                <button
                  key={pill.value}
                  type="button"
                  role="tab"
                  aria-selected={active}
                  data-testid={`sidebar-filter-${pill.value}`}
                  onClick={() => setSessionModeFilter(pill.value)}
                  className={cn(
                    "flex-1 inline-flex items-center justify-center gap-1 whitespace-nowrap rounded-[4px] px-1.5 py-1 text-[11px] leading-none transition-colors duration-[120ms] cursor-pointer",
                    active && pill.value === "search"
                      ? "bg-fern-tint text-fern-deep font-medium"
                      : active && pill.value === "chat"
                        ? "bg-teal-tint text-teal-deep font-medium"
                        : active
                          ? "bg-background text-foreground font-medium shadow-soft"
                          : "text-muted-foreground hover:text-foreground"
                  )}
                  title={`${pill.label} (${pill.count})`}
                >
                  <span>{pill.label}</span>
                  <span className="font-mono text-[10px] tabular-nums opacity-75">
                    {pill.count}
                  </span>
                </button>
              );
            })}
          </div>

          {(showFilter || sidebarFilter) && (
            <div className="relative">
              <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
              <Input
                value={sidebarFilter}
                onChange={(e) => setSidebarFilter(e.target.value)}
                placeholder="Lọc phiên hoặc tệp…"
                aria-label="Lọc phiên làm việc và tài liệu"
                className="h-7 pl-8 pr-7 text-xs bg-background"
                autoFocus={showFilter && !sidebarFilter}
              />
              {sidebarFilter && (
                <button
                  type="button"
                  onClick={() => setSidebarFilter("")}
                  className="absolute right-2 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
                  aria-label="Xóa từ khóa tìm kiếm"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              )}
            </div>
          )}

          <div className="space-y-0.5">
            {displayedSessions.length === 0 ? (
              <p className="text-xs text-muted-foreground py-1.5 px-2">
                {normalizedFilter
                  ? "Không có phiên nào khớp."
                  : sessionModeFilter === "search"
                    ? "Chưa có phiên tra cứu nào."
                    : sessionModeFilter === "chat"
                      ? "Chưa có phiên trò chuyện nào."
                      : "Chưa có phiên làm việc nào."}
              </p>
            ) : (
              displayedSessions.map((s) => {
                const isEditing = editingSessionId === s.id;
                const isConfirmingDelete = confirmDeleteId === s.id;
                const mode = resolveSessionMode(s);
                return (
                  <div
                    key={s.id}
                    className={cn(
                      "group flex items-center justify-between gap-1 rounded-md px-2.5 py-1.5 text-xs transition-colors",
                      s.id === activeSessionId
                        ? "bg-sidebar-accent text-sidebar-accent-foreground font-medium"
                        : "hover:bg-sidebar-accent/60 text-foreground/90"
                    )}
                  >
                    {isEditing ? (
                      <div className="flex flex-1 items-center gap-1 min-w-0">
                        <Input
                          value={editTitleDraft}
                          onChange={(e) => setEditTitleDraft(e.target.value)}
                          onKeyDown={(e) => {
                            if (e.key === "Enter") {
                              e.preventDefault();
                              void commitRename(s.id);
                            } else if (e.key === "Escape") {
                              setEditingSessionId(null);
                            }
                          }}
                          className="h-6 text-xs px-1.5 bg-background"
                          autoFocus
                        />
                        <button
                          type="button"
                          onClick={() => void commitRename(s.id)}
                          disabled={renamingBusy}
                          className="p-1 text-primary hover:text-primary/80 shrink-0"
                          aria-label="Lưu tên cuộc trò chuyện"
                        >
                          <Check className="h-3.5 w-3.5" />
                        </button>
                        <button
                          type="button"
                          onClick={() => setEditingSessionId(null)}
                          className="p-1 text-muted-foreground hover:text-foreground shrink-0"
                          aria-label="Hủy đổi tên"
                        >
                          <X className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    ) : isConfirmingDelete ? (
                      <div className="flex flex-1 items-center justify-between gap-1.5 min-w-0">
                        <span className="text-xs text-destructive truncate">Xóa phiên này?</span>
                        <div className="flex items-center gap-1 shrink-0">
                          <button
                            type="button"
                            onClick={() => {
                              setConfirmDeleteId(null);
                              onDeleteSession(s.id);
                            }}
                            className="rounded bg-destructive px-2 py-0.5 text-[11px] font-medium text-white hover:opacity-90"
                          >
                            Xóa
                          </button>
                          <button
                            type="button"
                            onClick={() => setConfirmDeleteId(null)}
                            className="rounded border border-border bg-background px-2 py-0.5 text-[11px] hover:bg-accent"
                          >
                            Hủy
                          </button>
                        </div>
                      </div>
                    ) : (
                      <>
                        <button
                          type="button"
                          onClick={() => onSelectSession(s.id)}
                          data-testid={`sidebar-session-${mode}`}
                          className="flex flex-1 items-center gap-1.5 min-w-0 text-left pr-1 cursor-pointer"
                          title={s.title}
                        >
                          {mode === "search" ? (
                            <Search className="h-3.5 w-3.5 text-primary shrink-0" />
                          ) : (
                            <MessageSquare className="h-3.5 w-3.5 text-teal shrink-0" />
                          )}
                          <span className="truncate flex-1">{s.title}</span>
                          {mode === "search" && (
                            <span className="rounded-[4px] border border-primary/30 bg-fern-tint px-1.5 py-0.5 text-[10px] font-medium text-fern-deep shrink-0">
                              Tra cứu
                            </span>
                          )}
                        </button>
                        <div className="flex items-center gap-0.5 shrink-0 opacity-100 md:opacity-0 md:group-hover:opacity-100 md:focus-within:opacity-100 transition-opacity">
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              setConfirmDeleteId(null);
                              setEditingSessionId(s.id);
                              setEditTitleDraft(s.title);
                            }}
                            className="p-1 rounded text-muted-foreground hover:text-foreground hover:bg-background/60"
                            title="Đổi tên cuộc trò chuyện"
                            aria-label="Đổi tên cuộc trò chuyện"
                          >
                            <Pencil className="h-3 w-3" />
                          </button>
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              setEditingSessionId(null);
                              setConfirmDeleteId(s.id);
                            }}
                            className="p-1 rounded text-muted-foreground hover:text-destructive hover:bg-background/60"
                            title="Xóa cuộc trò chuyện"
                            aria-label="Xóa cuộc trò chuyện"
                          >
                            <Trash2 className="h-3 w-3" />
                          </button>
                        </div>
                      </>
                    )}
                  </div>
                );
              })
            )}

            {hiddenSessionCount > 0 && (
              <button
                type="button"
                onClick={() => setShowAllSessions(true)}
                className="w-full rounded-md px-2.5 py-1 text-left text-xs text-muted-foreground transition-colors hover:bg-sidebar-accent/60 hover:text-foreground"
              >
                Hiện thêm ({hiddenSessionCount})
              </button>
            )}
            {showAllSessions &&
              !normalizedFilter &&
              !hasHiddenActiveSession &&
              visibleSessions.length > SESSION_PREVIEW_COUNT && (
                <button
                  type="button"
                  onClick={() => setShowAllSessions(false)}
                  className="w-full rounded-md px-2.5 py-1 text-left text-xs text-muted-foreground transition-colors hover:bg-sidebar-accent/60 hover:text-foreground"
                >
                  Thu gọn
                </button>
              )}
          </div>
        </section>

        </div>
      </div>

      {/* Pinned footer: local mode indicator + troubleshoot / theme / settings */}
      <div className="relative h-12 shrink-0 overflow-hidden border-t border-sidebar-border/70">
        <div
          aria-hidden={collapsed}
          inert={collapsed || undefined}
          className={cn(
            "absolute inset-y-0 left-0 flex w-72 items-center justify-between gap-2 px-3.5 py-2 transition-opacity duration-150 motion-reduce:transition-none",
            collapsed ? "opacity-0 pointer-events-none" : "opacity-100"
          )}
        >
          <div className="flex items-center gap-2 min-w-0 text-xs text-muted-foreground">
            <span className="h-2 w-2 rounded-full bg-primary shrink-0" />
            <span className="truncate">Trên máy</span>
          </div>
          <div className="flex items-center gap-0.5 shrink-0">
            <Button
              variant="ghost"
              size="icon"
              className="h-11 w-11 md:h-8 md:w-8 text-muted-foreground hover:text-foreground"
              onClick={onOpenTroubleshoot}
              title="Khắc phục sự cố"
              aria-label="Khắc phục sự cố"
            >
              <Wrench className="h-4 w-4" />
            </Button>
            <Button
              variant="ghost"
              size="icon"
              className="h-11 w-11 md:h-8 md:w-8 text-muted-foreground hover:text-foreground"
              onClick={() => setTheme(isDark ? "light" : "dark")}
              title={isDark ? "Chuyển nền sáng" : "Chuyển nền tối"}
              aria-label={isDark ? "Chuyển sang giao diện sáng" : "Chuyển sang giao diện tối"}
            >
              {isDark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </Button>
            <Button
              variant="ghost"
              size="icon"
              className="relative h-11 w-11 md:h-8 md:w-8 text-muted-foreground hover:text-foreground"
              onClick={onOpenSettings}
              title={hasAppUpdate ? "Cài đặt (Có bản cập nhật mới)" : "Cài đặt"}
              aria-label={hasAppUpdate ? "Mở cài đặt, có bản cập nhật mới" : "Mở cài đặt"}
            >
              <Settings className="h-4 w-4" />
              {hasAppUpdate && (
                <span className="absolute right-1.5 top-1.5 h-2 w-2 rounded-full bg-primary ring-2 ring-sidebar" />
              )}
            </Button>
          </div>
        </div>

        <div
          aria-hidden={!collapsed}
          inert={!collapsed || undefined}
          className={cn(
            "absolute inset-y-0 left-0 flex w-14 items-center justify-center transition-opacity duration-150 motion-reduce:transition-none",
            collapsed ? "opacity-100" : "opacity-0 pointer-events-none"
          )}
        >
          <Button
            variant="ghost"
            size="icon"
            className="relative h-8 w-8 text-muted-foreground hover:text-foreground"
            onClick={onOpenSettings}
            title={hasAppUpdate ? "Cài đặt (Có bản cập nhật mới)" : "Cài đặt"}
            aria-label={hasAppUpdate ? "Mở cài đặt, có bản cập nhật mới" : "Mở cài đặt"}
          >
            <Settings className="h-4 w-4" />
            {hasAppUpdate && (
              <span className="absolute right-1.5 top-1.5 h-2 w-2 rounded-full bg-primary ring-2 ring-sidebar" />
            )}
          </Button>
        </div>
      </div>
    </aside>
  );
}
