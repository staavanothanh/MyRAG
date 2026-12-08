"use client";

import { useState } from "react";
import {
  AlertTriangle,
  Brain,
  FileText,
  ListTree,
  MessageSquare,
  MessageSquarePlus,
  Search,
  Settings,
} from "lucide-react";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import type { ChatSession, VaultFileItem } from "@/lib/api";
import { resolveSessionMode } from "@/lib/localSearch";
import { cn } from "@/lib/utils";

interface QuickSwitcherDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  sessions: ChatSession[];
  files: VaultFileItem[];
  onSelectSession: (sessionId: string) => void;
  onNewSession: () => void;
  onSearchVault: (query: string) => void;
  onSelectFileScope: (fileId: string) => void;
  onInspectFile: (file: VaultFileItem) => void;
  onOpenMemories: () => void;
  onOpenConflicts: () => void;
  onOpenSettings: () => void;
}

interface SwitcherItem {
  id: string;
  group: string;
  label: string;
  sublabel?: string;
  keywords: string;
  kind:
    | "local_search"
    | "new"
    | "memory"
    | "conflict"
    | "settings"
    | "session_chat"
    | "session_search"
    | "file";
  file?: VaultFileItem;
  onSelect: () => void;
}

function SwitcherIcon({ kind }: { kind: SwitcherItem["kind"] }) {
  if (kind === "local_search") return <Search className="h-4 w-4 text-primary shrink-0" />;
  if (kind === "new") return <MessageSquarePlus className="h-4 w-4 text-primary shrink-0" />;
  if (kind === "memory") return <Brain className="h-4 w-4 text-primary shrink-0" />;
  if (kind === "conflict") return <AlertTriangle className="h-4 w-4 text-warn shrink-0" />;
  if (kind === "settings") return <Settings className="h-4 w-4 text-muted-foreground shrink-0" />;
  if (kind === "session_search") return <Search className="h-4 w-4 text-primary shrink-0" />;
  if (kind === "session_chat") return <MessageSquare className="h-4 w-4 text-teal shrink-0" />;
  return <FileText className="h-4 w-4 text-primary shrink-0" />;
}

function QuickSwitcherInner({
  onOpenChange,
  sessions,
  files,
  onSelectSession,
  onNewSession,
  onSearchVault,
  onSelectFileScope,
  onInspectFile,
  onOpenMemories,
  onOpenConflicts,
  onOpenSettings,
}: Omit<QuickSwitcherDialogProps, "open">) {
  const [query, setQuery] = useState("");
  const [selectedIdx, setSelectedIdx] = useState(0);

  const closeAnd = (fn: () => void) => {
    onOpenChange(false);
    fn();
  };

  const rawTrimmed = query.trim();

  const allItems: SwitcherItem[] = [
    {
      id: "act-new",
      group: "Thao tác nhanh",
      label: "Phiên mới (Trò chuyện / Tra cứu)",
      keywords: "phien moi cuoc tro chuyen tra cuu new chat search",
      kind: "new",
      onSelect: () => closeAnd(onNewSession),
    },
    {
      id: "act-memory",
      group: "Thao tác nhanh",
      label: "Mở Ghi nhớ cá nhân",
      keywords: "ghi nho memory",
      kind: "memory",
      onSelect: () => closeAnd(onOpenMemories),
    },
    {
      id: "act-conflict",
      group: "Thao tác nhanh",
      label: "Mở Cập nhật & Mâu thuẫn tài liệu",
      keywords: "cap nhat mau thuan xung dot",
      kind: "conflict",
      onSelect: () => closeAnd(onOpenConflicts),
    },
    {
      id: "act-settings",
      group: "Thao tác nhanh",
      label: "Mở Cài đặt",
      keywords: "cai dat settings",
      kind: "settings",
      onSelect: () => closeAnd(onOpenSettings),
    },
    ...sessions.map((s) => {
      const mode = resolveSessionMode(s);
      return {
        id: `sess-${s.id}`,
        group: "Phiên làm việc",
        label: s.title,
        sublabel: mode === "search" ? "Tra cứu" : "Trò chuyện",
        keywords: `${s.title} ${mode === "search" ? "tra cuu" : "tro chuyen"}`.toLowerCase(),
        kind: (mode === "search" ? "session_search" : "session_chat") as SwitcherItem["kind"],
        onSelect: () => closeAnd(() => onSelectSession(s.id)),
      };
    }),
    ...files
      .filter((f) => !f.lifecycle_status || f.lifecycle_status === "active")
      .map((f) => ({
        id: `file-${f.id}`,
        group: "Tài liệu trong kho",
        label: f.title,
        sublabel: f.collection === "root" ? "Thư mục gốc" : f.collection,
        keywords: `${f.title} ${f.collection}`.toLowerCase(),
        kind: "file" as const,
        file: f,
        onSelect: () => closeAnd(() => onSelectFileScope(f.id)),
      })),
  ];

  const q = rawTrimmed.toLowerCase();
  const baseFiltered = q
    ? allItems.filter(
        (item) =>
          item.label.toLowerCase().includes(q) ||
          item.keywords.includes(q) ||
          (item.sublabel?.toLowerCase().includes(q) ?? false)
      )
    : allItems;

  const filtered: SwitcherItem[] = rawTrimmed
    ? [
        {
          id: "act-local-search",
          group: "Tra cứu cục bộ · 0% AI",
          label: `Tra cứu «${rawTrimmed}» trong nội dung tài liệu (0% AI)`,
          keywords: rawTrimmed.toLowerCase(),
          kind: "local_search",
          onSelect: () => closeAnd(() => onSearchVault(rawTrimmed)),
        },
        ...baseFiltered,
      ]
    : baseFiltered;

  const clampedIdx = filtered.length > 0 ? Math.min(selectedIdx, filtered.length - 1) : 0;

  return (
    <div className="space-y-2.5">
      <div className="relative">
        <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
        <Input
          value={query}
          onChange={(e) => {
            setQuery(e.target.value);
            setSelectedIdx(0);
          }}
          onKeyDown={(e) => {
            if (filtered.length === 0) return;
            if (e.key === "ArrowDown") {
              e.preventDefault();
              setSelectedIdx((prev) => (prev + 1) % filtered.length);
            } else if (e.key === "ArrowUp") {
              e.preventDefault();
              setSelectedIdx((prev) => (prev - 1 + filtered.length) % filtered.length);
            } else if (e.key === "Enter") {
              e.preventDefault();
              filtered[clampedIdx]?.onSelect();
            }
          }}
          placeholder="Nhập từ khóa để tra cứu hoặc tìm phiên, tệp…"
          className="pl-9 h-10 text-sm"
          autoFocus
        />
      </div>

      <div className="max-h-80 overflow-y-auto space-y-1 pr-1">
        {filtered.length === 0 ? (
          <p className="py-6 text-center text-xs text-muted-foreground">
            Không tìm thấy kết quả phù hợp.
          </p>
        ) : (
          filtered.map((item, idx) => {
            const isSelected = idx === clampedIdx;
            return (
              <div
                key={item.id}
                onMouseEnter={() => setSelectedIdx(idx)}
                className={cn(
                  "flex items-center justify-between gap-2 rounded-md px-3 py-2 text-xs transition-colors",
                  isSelected ? "bg-fern-tint text-foreground" : "hover:bg-accent/60 text-foreground"
                )}
              >
                <button
                  type="button"
                  onClick={item.onSelect}
                  className="flex flex-1 items-center gap-2.5 text-left min-w-0 cursor-pointer"
                >
                  <SwitcherIcon kind={item.kind} />
                  <div className="min-w-0 flex-1">
                    <div className="truncate font-medium">{item.label}</div>
                    <div className="text-[11px] text-muted-foreground">
                      {item.sublabel ? `${item.group} · ${item.sublabel}` : item.group}
                    </div>
                  </div>
                </button>
                {item.file && (
                  <button
                    type="button"
                    onClick={() => {
                      const target = item.file!;
                      closeAnd(() => onInspectFile(target));
                    }}
                    className="inline-flex items-center gap-1 rounded border border-border bg-background px-2 py-1 text-[11px] text-muted-foreground hover:text-foreground shrink-0"
                    title="Xem mục lục và thông tin tệp"
                  >
                    <ListTree className="h-3 w-3" /> Mục lục
                  </button>
                )}
              </div>
            );
          })
        )}
      </div>
    </div>
  );
}

export function QuickSwitcherDialog({ open, onOpenChange, ...rest }: QuickSwitcherDialogProps) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-lg p-4">
        <DialogHeader>
          <DialogTitle className="text-base">Tìm nhanh</DialogTitle>
          <DialogDescription>
            Chuyển nhanh giữa các cuộc trò chuyện, chọn tệp cần hỏi hoặc mở chức năng. (Phím tắt:
            Ctrl+K / Cmd+K)
          </DialogDescription>
        </DialogHeader>
        {open && <QuickSwitcherInner key={String(open)} onOpenChange={onOpenChange} {...rest} />}
      </DialogContent>
    </Dialog>
  );
}
