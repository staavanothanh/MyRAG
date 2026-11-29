"use client";

import { useState } from "react";
import {
  AlertTriangle,
  Brain,
  Check,
  ChevronDown,
  ChevronRight,
  CloudDownload,
  FolderOpen,
  ListTree,
  MessageSquarePlus,
  Moon,
  Pencil,
  RefreshCw,
  Search,
  Settings,
  Sun,
  Trash2,
  X,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Separator } from "@/components/ui/separator";
import type {
  ChatSession,
  SyncJobStatusResponse,
  VaultFileItem,
  VaultTreeResponse,
} from "@/lib/api";
import { useTheme } from "@/lib/stores/theme-store";
import { cn } from "@/lib/utils";

interface VaultSidebarProps {
  tree: VaultTreeResponse | undefined;
  selectedFileIds: string[];
  onToggleFile: (fileId: string) => void;
  onToggleCollectionFiles: (fileIds: string[]) => void;
  onSelectAllScope: () => void;
  onInspectFile: (file: VaultFileItem) => void;
  onSyncVault: () => void;
  isSyncing: boolean;
  syncProgress?: SyncJobStatusResponse | null;
  gdriveConfigured: boolean;
  onSyncGDrive: () => void;
  isSyncingGDrive: boolean;
  memoryCount: number;
  pendingConflictsCount: number;
  pendingChangesCount: number;
  onOpenMemories: () => void;
  onOpenConflicts: () => void;
  sessions: ChatSession[];
  activeSessionId: string | null;
  onSelectSession: (id: string) => void;
  onNewSession: () => void;
  onRenameSession: (id: string, title: string) => Promise<void>;
  onDeleteSession: (id: string) => void;
  onOpenSettings: () => void;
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
  syncProgress,
  gdriveConfigured,
  onSyncGDrive,
  isSyncingGDrive,
  memoryCount,
  pendingConflictsCount,
  pendingChangesCount,
  onOpenMemories,
  onOpenConflicts,
  sessions,
  activeSessionId,
  onSelectSession,
  onNewSession,
  onRenameSession,
  onDeleteSession,
  onOpenSettings,
}: VaultSidebarProps) {
  const { isDark, setTheme } = useTheme();
  const [collapsed, setCollapsed] = useState<Record<string, boolean>>({});
  const [sidebarFilter, setSidebarFilter] = useState("");
  const [editingSessionId, setEditingSessionId] = useState<string | null>(null);
  const [editTitleDraft, setEditTitleDraft] = useState("");
  const [renamingBusy, setRenamingBusy] = useState(false);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);

  const allSelected = selectedFileIds.length === 0;
  const normalizedFilter = sidebarFilter.trim().toLowerCase();
  const visibleSessions = normalizedFilter
    ? sessions.filter((s) => s.title.toLowerCase().includes(normalizedFilter))
    : sessions;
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
    <aside className="flex h-full w-72 shrink-0 flex-col border-r border-border bg-sidebar text-sidebar-foreground">
      <div className="flex items-center justify-between px-4 py-3 border-b border-sidebar-border">
        <div className="flex items-center gap-2">
          <div className="h-2.5 w-2.5 rounded-full bg-primary" />
          <span className="font-display text-base font-semibold tracking-tight">MyRAG</span>
          <Badge variant="outline" className="text-[11px] font-normal text-muted-foreground">
            Trên máy
          </Badge>
        </div>
        <div className="flex items-center gap-1">
          <Button
            variant="ghost"
            size="icon"
            className="h-11 w-11 md:h-8 md:w-8"
            onClick={() => setTheme(isDark ? "light" : "dark")}
            title={isDark ? "Chuyển nền sáng" : "Chuyển nền tối"}
            aria-label={isDark ? "Chuyển sang giao diện sáng" : "Chuyển sang giao diện tối"}
          >
            {isDark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
          </Button>
          <Button
            variant="ghost"
            size="icon"
            className="h-11 w-11 md:h-8 md:w-8"
            onClick={onOpenSettings}
            title="Cài đặt"
            aria-label="Mở cài đặt"
          >
            <Settings className="h-4 w-4" />
          </Button>
        </div>
      </div>

      <div className="p-3 space-y-2">
        <Button onClick={onNewSession} className="w-full justify-start gap-2" size="sm">
          <MessageSquarePlus className="h-4 w-4" />
          Cuộc trò chuyện mới
        </Button>

        <div className="grid grid-cols-2 gap-1.5">
          <Button
            variant="outline"
            size="sm"
            className="h-8 px-2.5 text-xs justify-between"
            onClick={onOpenMemories}
          >
            <span className="flex items-center gap-1.5">
              <Brain className="h-3.5 w-3.5 text-primary" />
              Ghi nhớ
            </span>
            <Badge variant="secondary" className="text-[11px] font-mono px-1.5">
              {memoryCount}
            </Badge>
          </Button>

          <Button
            variant="outline"
            size="sm"
            className={cn(
              "h-8 px-2.5 text-xs justify-between",
              pendingConflictsCount > 0 && "border-warn/60"
            )}
            onClick={onOpenConflicts}
          >
            <span className="flex items-center gap-1.5">
              <AlertTriangle
                className={cn(
                  "h-3.5 w-3.5",
                  pendingConflictsCount > 0 ? "text-warn" : "text-muted-foreground"
                )}
              />
              Xung đột
            </span>
            <Badge
              variant={pendingConflictsCount > 0 ? "destructive" : "secondary"}
              className="text-[11px] font-mono px-1.5"
            >
              {pendingConflictsCount}
            </Badge>
          </Button>
        </div>
      </div>

      <div className="px-3 pb-2 space-y-2">
        <div className="relative">
          <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
          <Input
            value={sidebarFilter}
            onChange={(e) => setSidebarFilter(e.target.value)}
            placeholder="Tìm phiên chat hoặc tệp…"
            aria-label="Lọc phiên trò chuyện và tài liệu"
            className="h-8 pl-8 pr-7 text-xs bg-background"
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
        <div className="text-xs font-medium text-muted-foreground">
          Phiên trò chuyện ({visibleSessions.length})
        </div>
        <div className="max-h-[30vh] overflow-y-auto space-y-1 pr-1">
          {visibleSessions.length === 0 ? (
            <p className="text-xs text-muted-foreground py-2 px-1">
              {normalizedFilter ? "Không có phiên chat nào khớp." : "Chưa có cuộc trò chuyện nào."}
            </p>
          ) : (
            visibleSessions.map((s) => {
              const isEditing = editingSessionId === s.id;
              const isConfirmingDelete = confirmDeleteId === s.id;
              return (
                <div
                  key={s.id}
                  className={cn(
                    "group flex items-center justify-between gap-1 rounded-md px-2.5 py-1.5 text-xs transition-colors",
                    s.id === activeSessionId
                      ? "bg-accent text-accent-foreground font-medium"
                      : "hover:bg-accent/50 text-foreground"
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
                        className="flex-1 truncate text-left pr-1 cursor-pointer"
                        title={s.title}
                      >
                        {s.title}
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
        </div>
      </div>

      <Separator />

      <div className="flex items-center justify-between px-3 pt-3 pb-2 gap-1">
        <div className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground truncate">
          <FolderOpen className="h-3.5 w-3.5 shrink-0" />
          <span>Kho tài liệu ({tree?.total_files ?? 0})</span>
        </div>
        <div className="flex items-center gap-1">
          {gdriveConfigured && (
            <Button
              variant="outline"
              size="icon"
              className="h-7 w-7"
              onClick={onSyncGDrive}
              disabled={isSyncingGDrive}
              title="Đồng bộ từ Google Drive"
              aria-label="Đồng bộ từ Google Drive"
            >
              <CloudDownload className={cn("h-3.5 w-3.5", isSyncingGDrive && "animate-pulse")} />
            </Button>
          )}
          <Button
            variant="outline"
            size="sm"
            className="h-7 px-2 text-xs gap-1"
            onClick={onSyncVault}
            disabled={isSyncing}
          >
            <RefreshCw className={cn("h-3 w-3", isSyncing && "animate-spin")} />
            {isSyncing ? "Đang đồng bộ" : "Đồng bộ kho"}
          </Button>
        </div>
      </div>

      {pendingChangesCount > 0 && !isSyncing && (
        <div className="mx-3 mb-2 rounded-md border border-warn/40 bg-warn-tint px-2.5 py-1.5 text-xs text-warn-deep">
          Có <strong>{pendingChangesCount}</strong> thay đổi chưa đồng bộ — bấm{" "}
          <strong>Đồng bộ kho</strong> để cập nhật.
        </div>
      )}

      {syncProgress && syncProgress.status === "running" && (
        <div className="mx-3 mb-2 rounded-md border border-border bg-muted/40 px-2.5 py-2 space-y-1">
          <div className="flex items-center justify-between text-xs font-medium text-foreground">
            <span className="truncate pr-2">{syncProgress.detail || "Đang đồng bộ kho…"}</span>
            {syncProgress.total_files > 0 && (
              <span className="font-mono text-[11px] text-muted-foreground shrink-0">
                {syncProgress.processed_files}/{syncProgress.total_files}
              </span>
            )}
          </div>
          {syncProgress.total_files > 0 && (
            <div className="h-1 w-full overflow-hidden rounded-full bg-muted">
              <div
                className="h-full bg-primary transition-all duration-300"
                style={{
                  width: `${Math.min(100, Math.round((syncProgress.processed_files / syncProgress.total_files) * 100))}%`,
                }}
              />
            </div>
          )}
        </div>
      )}

      <div className="flex-1 overflow-y-auto px-3 pb-3 space-y-1.5">
        <label className="flex items-center gap-2 rounded-md px-2 py-1 text-xs cursor-pointer hover:bg-accent/50">
          <Checkbox checked={allSelected} onCheckedChange={onSelectAllScope} />
          <span className="font-medium">Tất cả tài liệu</span>
          <span className="ml-auto text-xs text-muted-foreground">
            {tree?.total_files ?? 0} tệp
          </span>
        </label>

        {visibleCollections.map((col) => {
          const isOpen = !collapsed[col.name];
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
              <div className="flex items-center gap-1.5 rounded-md px-2 py-1 text-xs hover:bg-accent/50">
                <Checkbox
                  checked={folderChecked}
                  disabled={activeIds.length === 0}
                  onCheckedChange={() => onToggleCollectionFiles(activeIds)}
                  aria-label={`Chọn thư mục ${colLabel}`}
                />
                <button
                  type="button"
                  onClick={() =>
                    setCollapsed((prev) => ({ ...prev, [col.name]: !prev[col.name] }))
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
                    return (
                      <div
                        key={f.id}
                        className={cn(
                          "group flex items-center gap-1.5 rounded-md px-2 py-1 text-xs hover:bg-accent/40",
                          !isActive ? "text-muted-foreground/50 line-through" : "text-foreground/90"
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
                        <span className="shrink-0 text-[11px] text-muted-foreground">
                          {formatVaultFileStatus(f)}
                        </span>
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
            bấm <strong>Đồng bộ kho</strong>.
          </div>
        )}
      </div>
    </aside>
  );
}
