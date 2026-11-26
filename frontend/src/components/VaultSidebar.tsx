"use client";

import { useState } from "react";
import {
  AlertTriangle,
  Brain,
  ChevronDown,
  ChevronRight,
  CloudDownload,
  FolderOpen,
  MessageSquarePlus,
  Moon,
  RefreshCw,
  Settings,
  Sun,
  Trash2,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Separator } from "@/components/ui/separator";
import type { ChatSession, SyncJobStatusResponse, VaultTreeResponse } from "@/lib/api";
import { useTheme } from "@/lib/stores/theme-store";
import { cn } from "@/lib/utils";

interface VaultSidebarProps {
  tree: VaultTreeResponse | undefined;
  selectedCollections: string[];
  onToggleCollection: (name: string) => void;
  onSelectAllCollections: () => void;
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
  onDeleteSession: (id: string) => void;
  onOpenSettings: () => void;
}

export function VaultSidebar({
  tree,
  selectedCollections,
  onToggleCollection,
  onSelectAllCollections,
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
  onDeleteSession,
  onOpenSettings,
}: VaultSidebarProps) {
  const { isDark, setTheme } = useTheme();
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});
  const allSelected = selectedCollections.length === 0;

  return (
    <aside className="flex h-full w-72 shrink-0 flex-col border-r border-border bg-sidebar text-sidebar-foreground">
      <div className="flex items-center justify-between px-4 py-3 border-b border-sidebar-border">
        <div className="flex items-center gap-2">
          <div className="h-2.5 w-2.5 rounded-full bg-primary" />
          <span className="font-display text-base font-semibold tracking-tight">MyRAG</span>
          <Badge variant="outline" className="text-[10px] font-mono">
            local
          </Badge>
        </div>
        <div className="flex items-center gap-1">
          <Button
            variant="ghost"
            size="icon"
            className="h-8 w-8"
            onClick={() => setTheme(isDark ? "light" : "dark")}
            title={isDark ? "Chuyển nền sáng" : "Chuyển nền tối"}
          >
            {isDark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
          </Button>
          <Button
            variant="ghost"
            size="icon"
            className="h-8 w-8"
            onClick={onOpenSettings}
            title="Cài đặt hệ thống"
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
            className="h-7 px-2 text-xs justify-between"
            onClick={onOpenMemories}
          >
            <span className="flex items-center gap-1">
              <Brain className="h-3.5 w-3.5 text-primary" />
              Memory
            </span>
            <Badge variant="secondary" className="text-[10px] font-mono px-1">
              {memoryCount}
            </Badge>
          </Button>

          <Button
            variant="outline"
            size="sm"
            className={cn(
              "h-7 px-2 text-xs justify-between",
              (pendingConflictsCount > 0 || pendingChangesCount > 0) && "border-amber-500/60"
            )}
            onClick={onOpenConflicts}
          >
            <span className="flex items-center gap-1">
              <AlertTriangle
                className={cn(
                  "h-3.5 w-3.5",
                  pendingConflictsCount > 0 ? "text-amber-600" : "text-muted-foreground"
                )}
              />
              Xung đột
            </span>
            <Badge
              variant={pendingConflictsCount > 0 ? "destructive" : "secondary"}
              className="text-[10px] font-mono px-1"
            >
              {pendingConflictsCount > 0 ? pendingConflictsCount : pendingChangesCount}
            </Badge>
          </Button>
        </div>
      </div>

      <div className="px-3 pb-2">
        <div className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground mb-1.5">
          Phiên chat ({sessions.length})
        </div>
        <div className="max-h-40 overflow-y-auto space-y-1 pr-1">
          {sessions.length === 0 ? (
            <p className="text-xs text-muted-foreground py-2 px-1">Chưa có cuộc trò chuyện nào.</p>
          ) : (
            sessions.map((s) => (
              <div
                key={s.id}
                className={cn(
                  "group flex items-center justify-between rounded-md px-2.5 py-1.5 text-xs cursor-pointer transition-colors",
                  s.id === activeSessionId
                    ? "bg-accent text-accent-foreground font-medium"
                    : "hover:bg-accent/50 text-foreground"
                )}
                onClick={() => onSelectSession(s.id)}
              >
                <span className="truncate pr-2">{s.title}</span>
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    onDeleteSession(s.id);
                  }}
                  className="opacity-0 group-hover:opacity-100 text-muted-foreground hover:text-destructive transition-opacity"
                  title="Xóa cuộc trò chuyện"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            ))
          )}
        </div>
      </div>

      <Separator />

      <div className="flex items-center justify-between px-3 pt-3 pb-2 gap-1">
        <div className="flex items-center gap-1.5 text-[11px] font-medium uppercase tracking-wider text-muted-foreground truncate">
          <FolderOpen className="h-3.5 w-3.5 shrink-0" />
          <span>Kho ({tree?.total_files ?? 0})</span>
        </div>
        <div className="flex items-center gap-1">
          {gdriveConfigured && (
            <Button
              variant="outline"
              size="icon"
              className="h-7 w-7"
              onClick={onSyncGDrive}
              disabled={isSyncingGDrive}
              title="Đồng bộ 1 chiều từ Google Drive"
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

      {syncProgress && syncProgress.status === "running" && (
        <div className="mx-3 mb-2 rounded-md border border-border bg-muted/40 px-2.5 py-2 space-y-1">
          <div className="flex items-center justify-between text-[11px] font-medium text-foreground">
            <span className="truncate pr-2">{syncProgress.detail || "Đang đồng bộ kho…"}</span>
            {syncProgress.total_files > 0 && (
              <span className="font-mono text-[10px] text-muted-foreground shrink-0">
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
          <Checkbox checked={allSelected} onCheckedChange={onSelectAllCollections} />
          <span className="font-medium">Tất cả thư mục</span>
          <span className="ml-auto text-[11px] font-mono text-muted-foreground">
            {tree?.total_chunks ?? 0} ch
          </span>
        </label>

        {tree?.collections.map((col) => {
          const isOpen = !!expanded[col.name];
          const isChecked = !allSelected && selectedCollections.includes(col.name);
          return (
            <div key={col.name} className="space-y-0.5">
              <div className="flex items-center gap-1.5 rounded-md px-2 py-1 text-xs hover:bg-accent/50">
                <Checkbox
                  checked={isChecked}
                  onCheckedChange={() => onToggleCollection(col.name)}
                />
                <button
                  type="button"
                  onClick={() => setExpanded((prev) => ({ ...prev, [col.name]: !prev[col.name] }))}
                  className="flex flex-1 items-center gap-1 text-left truncate"
                >
                  {isOpen ? (
                    <ChevronDown className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
                  ) : (
                    <ChevronRight className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
                  )}
                  <span className="truncate font-medium">{col.name}</span>
                  <span className="ml-auto text-[11px] font-mono text-muted-foreground">
                    {col.file_count}
                  </span>
                </button>
              </div>
              {isOpen && (
                <div className="pl-7 space-y-0.5">
                  {col.files.map((f) => (
                    <div
                      key={f.id}
                      className={cn(
                        "flex items-center justify-between text-[11px] py-0.5",
                        f.lifecycle_status && f.lifecycle_status !== "active"
                          ? "text-muted-foreground/50 line-through"
                          : "text-muted-foreground"
                      )}
                      title={f.effective_note || f.status_message || f.rel_path}
                    >
                      <span className="truncate pr-2">{f.title}</span>
                      <span className="font-mono shrink-0">
                        {f.lifecycle_status && f.lifecycle_status !== "active"
                          ? f.lifecycle_status
                          : f.status === "indexed"
                            ? `${f.chunk_count}c`
                            : f.status}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          );
        })}

        {tree && tree.collections.length === 0 && (
          <div className="rounded-md border border-dashed border-border p-3 text-xs text-muted-foreground">
            Kho đang trống. Đặt file `.md`, `.txt`, `.pdf`, `.docx`, `.xlsx`, `.csv` vào thư mục
            Vault rồi bấm <strong>Đồng bộ kho</strong>.
          </div>
        )}
      </div>
    </aside>
  );
}
