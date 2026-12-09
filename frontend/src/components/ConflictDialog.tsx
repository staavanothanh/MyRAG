"use client";

import { useState } from "react";
import { AlertTriangle, CheckCircle2, RefreshCw } from "@/components/icons/Icons8";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Separator } from "@/components/ui/separator";
import type { ConflictItem, PendingDiffResponse } from "@/lib/api";

interface ConflictDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  conflicts: ConflictItem[];
  pendingDiff: PendingDiffResponse | undefined;
  isScanning: boolean;
  onScanUpdates: () => Promise<void>;
  onResolve: (
    conflictId: string,
    action: "keep_new_archive_old" | "keep_both_parallel" | "keep_old_ignore_new",
    note: string
  ) => Promise<void>;
}

function formatResolutionLabel(action: string): string {
  if (action === "keep_new_archive_old") return "Đã giữ bản mới";
  if (action === "keep_both_parallel") return "Giữ song song cả 2";
  if (action === "keep_old_ignore_new") return "Đã giữ bản cũ";
  return action;
}

export function ConflictDialog({
  open,
  onOpenChange,
  conflicts,
  pendingDiff,
  isScanning,
  onScanUpdates,
  onResolve,
}: ConflictDialogProps) {
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [busyId, setBusyId] = useState<string | null>(null);

  const pending = conflicts.filter((c) => c.resolution_status === "pending");
  const resolved = conflicts.filter((c) => c.resolution_status === "resolved");

  const handleAction = async (
    id: string,
    action: "keep_new_archive_old" | "keep_both_parallel" | "keep_old_ignore_new"
  ) => {
    setBusyId(id);
    try {
      await onResolve(id, action, notes[id] ?? "");
    } finally {
      setBusyId(null);
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-3xl">
        <DialogHeader>
          <div className="flex items-center justify-between gap-3 pr-6">
            <div>
              <DialogTitle className="flex items-center gap-2">
                <AlertTriangle className="h-4 w-4 text-warn" />
                Cập nhật &amp; Mâu thuẫn tài liệu ({pending.length} đang chờ)
              </DialogTitle>
              <DialogDescription>
                Đối chiếu sự thay đổi nội dung giữa các phiên bản tài liệu khi bạn cập nhật file
                mới trong kho.
              </DialogDescription>
            </div>
            <Button size="sm" onClick={onScanUpdates} disabled={isScanning} className="gap-1.5">
              <RefreshCw className={isScanning ? "h-3.5 w-3.5 animate-spin" : "h-3.5 w-3.5"} />
              {isScanning ? "Đang quét..." : "Quét cập nhật tài liệu"}
            </Button>
          </div>
        </DialogHeader>

        <div className="max-h-[68vh] overflow-y-auto space-y-4 text-xs pr-1">
          {pendingDiff && pendingDiff.total_changes > 0 && (
            <div className="rounded-md border border-warn/40 bg-warn-tint p-3 space-y-1">
              <div className="font-semibold text-warn-deep">
                Có {pendingDiff.total_changes} thay đổi trong thư mục kho chưa đồng bộ:
              </div>
              <div className="text-xs text-muted-foreground">
                +{pendingDiff.added.length} mới · ~{pendingDiff.modified.length} sửa · -
                {pendingDiff.deleted.length} xóa
              </div>
            </div>
          )}

          {pending.length === 0 ? (
            <div className="rounded-md border border-dashed border-border p-5 text-center text-muted-foreground">
              <CheckCircle2 className="mx-auto mb-1.5 h-5 w-5 text-primary" />
              Không có mâu thuẫn tài liệu nào đang chờ xử lý.
            </div>
          ) : (
            pending.map((c) => (
              <div key={c.id} className="rounded-md border border-border bg-card p-3 space-y-3">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-medium text-foreground">{c.description}</span>
                  <div className="flex gap-1.5 shrink-0 text-[11px]">
                    {(c.s1_scores?.contradicts_claim ?? 0) >= 0.5 && (
                      <Badge variant="outline" className="border-warn/40 text-warn-deep">
                        Mâu thuẫn nội dung
                      </Badge>
                    )}
                    {(c.s1_scores?.supersedes_by_date_or_authority ?? 0) >= 0.5 && (
                      <Badge variant="outline">Có thể thay thế bản cũ</Badge>
                    )}
                  </div>
                </div>

                {/* Side-by-side Diff */}
                <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
                  <div className="rounded border border-fern/35 bg-background p-2.5 space-y-1">
                    <div className="font-mono text-[11px] font-semibold text-fern-deep break-all">
                      Bản mới / thay đổi: {c.rel_path_a}
                    </div>
                    <p className="whitespace-pre-wrap text-xs text-foreground leading-relaxed max-h-36 overflow-y-auto">
                      {c.excerpt_a}
                    </p>
                  </div>
                  <div className="rounded border border-warn/35 bg-background p-2.5 space-y-1">
                    <div className="font-mono text-[11px] font-semibold text-warn-deep break-all">
                      Bản hiện có: {c.rel_path_b}
                    </div>
                    <p className="whitespace-pre-wrap text-xs text-foreground leading-relaxed max-h-36 overflow-y-auto">
                      {c.excerpt_b}
                    </p>
                  </div>
                </div>

                <Input
                  value={notes[c.id] ?? ""}
                  onChange={(e) => setNotes((prev) => ({ ...prev, [c.id]: e.target.value }))}
                  placeholder="Ghi chú phạm vi / mốc hiệu lực (tùy chọn khi giữ song song)..."
                  className="h-8 text-xs"
                />

                <div className="flex flex-wrap gap-2">
                  <Button
                    size="sm"
                    onClick={() => handleAction(c.id, "keep_new_archive_old")}
                    disabled={busyId === c.id}
                  >
                    Giữ bản mới &amp; lưu trữ bản cũ
                  </Button>
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() => handleAction(c.id, "keep_both_parallel")}
                    disabled={busyId === c.id}
                  >
                    Giữ song song cả 2
                  </Button>
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => handleAction(c.id, "keep_old_ignore_new")}
                    disabled={busyId === c.id}
                  >
                    Giữ bản cũ &amp; bỏ qua bản mới
                  </Button>
                </div>
              </div>
            ))
          )}

          {resolved.length > 0 && (
            <>
              <Separator />
              <div className="space-y-1.5">
                <div className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
                  Đã xử lý gần đây ({resolved.length})
                </div>
                {resolved.slice(0, 5).map((r) => (
                  <div
                    key={r.id}
                    className="flex items-center justify-between rounded border border-border/60 px-2.5 py-1.5 text-[11px] text-muted-foreground"
                  >
                    <span className="truncate pr-2">
                      {r.rel_path_a} ↔ {r.rel_path_b}
                    </span>
                    <Badge variant="outline" className="text-[11px]">
                      {formatResolutionLabel(r.resolution_action)}
                    </Badge>
                  </div>
                ))}
              </div>
            </>
          )}
        </div>
      </DialogContent>
    </Dialog>
  );
}
