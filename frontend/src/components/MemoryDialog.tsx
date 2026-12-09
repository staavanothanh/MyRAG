"use client";

import { useState } from "react";
import { Brain, Check, Pencil, Plus, Trash2 } from "@/components/icons/Icons8";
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
import type { MemoryItem } from "@/lib/api";

interface MemoryDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  memories: MemoryItem[];
  onCreate: (content: string) => Promise<void>;
  onUpdate: (id: string, content: string) => Promise<void>;
  onDelete: (id: string) => Promise<void>;
}

export function MemoryDialog({
  open,
  onOpenChange,
  memories,
  onCreate,
  onUpdate,
  onDelete,
}: MemoryDialogProps) {
  const [newText, setNewText] = useState("");
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editDraft, setEditDraft] = useState("");
  const [busy, setBusy] = useState(false);

  const handleAdd = async () => {
    const clean = newText.trim();
    if (!clean || busy) return;
    setBusy(true);
    try {
      await onCreate(clean);
      setNewText("");
    } finally {
      setBusy(false);
    }
  };

  const handleSaveEdit = async (id: string) => {
    const clean = editDraft.trim();
    if (!clean || busy) return;
    setBusy(true);
    try {
      await onUpdate(id, clean);
      setEditingId(null);
      setEditDraft("");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-xl">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <Brain className="h-4 w-4 text-primary" />
            Ghi nhớ cá nhân ({memories.length})
          </DialogTitle>
          <DialogDescription>
            Lưu các thói quen hoặc yêu cầu trình bày riêng của bạn. Nội dung này không thay đổi số
            liệu trong tài liệu gốc.
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-3 text-xs">
          <div className="flex gap-2">
            <Input
              value={newText}
              onChange={(e) => setNewText(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") handleAdd();
              }}
              placeholder="Thêm ghi nhớ mới (VD: Luôn trích dẫn kèm số trang và bảng biểu)..."
              className="text-xs"
            />
            <Button size="sm" onClick={handleAdd} disabled={busy || !newText.trim()} className="gap-1">
              <Plus className="h-3.5 w-3.5" /> Thêm
            </Button>
          </div>

          <div className="max-h-72 overflow-y-auto space-y-2 pr-1">
            {memories.length === 0 ? (
              <p className="rounded-md border border-dashed border-border p-4 text-center text-muted-foreground">
                Chưa có ghi nhớ nào. Hãy gõ <code className="font-mono">/</code> và chọn Lưu ghi
                nhớ trong khung chat, hoặc thêm trực tiếp ở trên.
              </p>
            ) : (
              memories.map((m) => (
                <div
                  key={m.id}
                  className="rounded-md border border-border bg-background p-2.5 space-y-1.5"
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-1.5">
                      <Badge variant="secondary" className="text-[11px]">
                        {m.category === "general" ? "Chung" : m.category}
                      </Badge>
                    </div>
                    <div className="flex items-center gap-1">
                      <Button
                        variant="ghost"
                        size="icon"
                        className="h-7 w-7"
                        onClick={() => {
                          setEditingId(m.id);
                          setEditDraft(m.content);
                        }}
                        title="Sửa ghi nhớ"
                        aria-label="Sửa ghi nhớ"
                      >
                        <Pencil className="h-3.5 w-3.5" />
                      </Button>
                      <Button
                        variant="ghost"
                        size="icon"
                        className="h-7 w-7 text-muted-foreground hover:text-destructive"
                        onClick={() => onDelete(m.id)}
                        title="Xóa ghi nhớ"
                        aria-label="Xóa ghi nhớ"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </Button>
                    </div>
                  </div>

                  {editingId === m.id ? (
                    <div className="flex gap-1.5">
                      <Input
                        value={editDraft}
                        onChange={(e) => setEditDraft(e.target.value)}
                        className="h-8 text-xs"
                      />
                      <Button
                        size="sm"
                        className="h-8 px-2"
                        onClick={() => handleSaveEdit(m.id)}
                        disabled={busy}
                      >
                        <Check className="h-3.5 w-3.5" />
                      </Button>
                    </div>
                  ) : (
                    <p className="text-foreground leading-relaxed">{m.content}</p>
                  )}
                </div>
              ))
            )}
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
}
