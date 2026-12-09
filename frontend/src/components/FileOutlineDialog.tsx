"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ChevronDown, ChevronRight, FileText, Filter, ListTree } from "@/components/icons/Icons8";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { type DocumentTreeNodeItem, myragApi, type VaultFileItem } from "@/lib/api";

interface FileOutlineDialogProps {
  file: VaultFileItem | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onSelectOnlyFile: (fileId: string) => void;
}

function formatFileSize(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return "0 KB";
  if (bytes < 1024 * 1024) {
    return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  }
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function TreeNodeItem({ node, depth = 0 }: { node: DocumentTreeNodeItem; depth?: number }) {
  const [open, setOpen] = useState(depth < 1);
  const hasChildren = Array.isArray(node.children) && node.children.length > 0;
  const pageSpan =
    node.page_start !== null
      ? node.page_end && node.page_end !== node.page_start
        ? `Trang ${node.page_start}–${node.page_end}`
        : `Trang ${node.page_start}`
      : null;

  return (
    <div className="space-y-1">
      <div
        className="flex items-start gap-1.5 rounded-md px-2 py-1.5 hover:bg-accent/50"
        style={{ paddingLeft: `${8 + depth * 14}px` }}
      >
        {hasChildren ? (
          <button
            type="button"
            onClick={() => setOpen((v) => !v)}
            className="mt-0.5 text-muted-foreground hover:text-foreground shrink-0"
            aria-label={open ? "Thu gọn mục" : "Mở rộng mục"}
          >
            {open ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
          </button>
        ) : (
          <span className="w-3.5 shrink-0" />
        )}
        <div className="min-w-0 flex-1 space-y-0.5">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-medium text-foreground break-words">{node.title}</span>
            {pageSpan && (
              <Badge variant="outline" className="text-[11px] font-normal shrink-0">
                {pageSpan}
              </Badge>
            )}
          </div>
          {node.summary && (
            <p className="text-xs text-muted-foreground leading-snug line-clamp-2">
              {node.summary}
            </p>
          )}
        </div>
      </div>
      {hasChildren && open && (
        <div className="space-y-1">
          {node.children.map((child) => (
            <TreeNodeItem key={child.node_id} node={child} depth={depth + 1} />
          ))}
        </div>
      )}
    </div>
  );
}

export function FileOutlineDialog({
  file,
  open,
  onOpenChange,
  onSelectOnlyFile,
}: FileOutlineDialogProps) {
  const { data: docTree, isLoading } = useQuery({
    queryKey: ["doc-tree", file?.id],
    queryFn: () => myragApi.getDocumentTree(file!.id),
    enabled: open && Boolean(file?.id),
    retry: false,
  });

  if (!file) return null;

  const nodes = docTree?.tree?.nodes ?? [];
  const folderLabel = file.collection === "root" ? "Thư mục gốc" : file.collection;

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-2xl max-h-[85dvh] flex flex-col">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2 text-base pr-6">
            <FileText className="h-4 w-4 text-primary shrink-0" />
            <span className="truncate">{file.title}</span>
          </DialogTitle>
          <DialogDescription>
            Thông tin tệp và cấu trúc mục lục để bạn kiểm tra nhanh nội dung trước khi hỏi.
          </DialogDescription>
        </DialogHeader>

        <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-border bg-muted/30 px-3 py-2.5 text-xs">
          <div className="flex flex-wrap items-center gap-1.5">
            <Badge variant="secondary">{folderLabel}</Badge>
            <Badge variant="outline">{file.file_ext.replace(".", "").toUpperCase()}</Badge>
            <Badge variant="outline">{formatFileSize(file.size_bytes)}</Badge>
          </div>
          <Button
            type="button"
            size="sm"
            className="h-8 gap-1.5 text-xs"
            onClick={() => {
              onSelectOnlyFile(file.id);
              onOpenChange(false);
            }}
          >
            <Filter className="h-3.5 w-3.5" /> Chỉ hỏi trong tệp này
          </Button>
        </div>

        <div className="flex-1 min-h-0 overflow-y-auto rounded-md border border-border bg-background p-2">
          {isLoading ? (
            <p className="p-4 text-center text-xs text-muted-foreground">Đang tải mục lục tài liệu…</p>
          ) : nodes.length > 0 ? (
            <div className="space-y-1">
              <div className="flex items-center gap-1.5 px-2 py-1 text-xs font-medium text-muted-foreground">
                <ListTree className="h-3.5 w-3.5" />
                Mục lục ({docTree?.node_count ?? nodes.length} mục)
              </div>
              {nodes.map((node) => (
                <TreeNodeItem key={node.node_id} node={node} />
              ))}
            </div>
          ) : (
            <p className="p-4 text-center text-xs text-muted-foreground leading-relaxed">
              Tệp này không có cây mục lục phân cấp (ví dụ bảng tính Excel/CSV hoặc văn bản ngắn).
              Bạn vẫn có thể chọn tick tệp này và đặt câu hỏi trực tiếp như bình thường.
            </p>
          )}
        </div>
      </DialogContent>
    </Dialog>
  );
}
