"use client";

import { useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Separator } from "@/components/ui/separator";
import type { SettingsResponse, SettingsUpdatePayload } from "@/lib/api";

interface SettingsDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  settings: SettingsResponse | undefined;
  onSave: (payload: SettingsUpdatePayload) => Promise<void>;
}

export function SettingsDialog({ open, onOpenChange, settings, onSave }: SettingsDialogProps) {
  const [memoryMode, setMemoryMode] = useState<"command_only" | "suggest" | "auto">(
    settings?.memory_mode ?? "command_only"
  );
  const [docsUpdateMode, setDocsUpdateMode] = useState<"command_only" | "auto_detect">(
    settings?.docs_update_mode ?? "command_only"
  );
  const [budget, setBudget] = useState<string>(String(settings?.daily_budget_usd ?? 2.0));
  const [reasoning, setReasoning] = useState<boolean>(settings?.llm_reasoning_enabled ?? false);
  const [saving, setSaving] = useState(false);

  const syncFromProps = () => {
    if (!settings) return;
    setMemoryMode(settings.memory_mode);
    setDocsUpdateMode(settings.docs_update_mode);
    setBudget(String(settings.daily_budget_usd));
    setReasoning(settings.llm_reasoning_enabled);
  };

  const handleSave = async () => {
    setSaving(true);
    try {
      const parsedBudget = Number.parseFloat(budget);
      await onSave({
        memory_mode: memoryMode,
        docs_update_mode: docsUpdateMode,
        daily_budget_usd: Number.isFinite(parsedBudget) ? parsedBudget : 2.0,
        llm_reasoning_enabled: reasoning,
      });
      onOpenChange(false);
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog
      open={open}
      onOpenChange={(nextOpen) => {
        if (nextOpen) syncFromProps();
        onOpenChange(nextOpen);
      }}
    >
      <DialogContent className="max-w-lg">
        <DialogHeader>
          <DialogTitle>Cài đặt MyRAG (3-Role Architecture)</DialogTitle>
          <DialogDescription>
            Khóa API và OAuth credentials được đọc an toàn trong `.env` phía backend và không bao
            giờ truyền ra trình duyệt.
          </DialogDescription>
        </DialogHeader>

        {settings && (
          <div className="space-y-4 text-xs">
            <div className="space-y-2 rounded-md border border-border p-3 bg-muted/30">
              <div className="flex items-center justify-between">
                <span className="font-medium">Role 1 — LLM:</span>
                <div className="flex items-center gap-1.5">
                  <span className="font-mono">{settings.llm_model}</span>
                  <Badge variant={settings.llm_key_configured ? "default" : "destructive"}>
                    {settings.llm_key_configured ? "Key OK" : "Thiếu Key"}
                  </Badge>
                </div>
              </div>
              <div className="flex items-center justify-between">
                <span className="font-medium">Role 2 — System One:</span>
                <div className="flex items-center gap-1.5">
                  <span className="font-mono">{settings.system_one_model}</span>
                  <Badge variant={settings.decision_key_configured ? "default" : "destructive"}>
                    {settings.decision_key_configured ? "Key OK" : "Thiếu Key"}
                  </Badge>
                </div>
              </div>
              <div className="flex items-center justify-between">
                <span className="font-medium">Role 3 — Embedding:</span>
                <div className="flex items-center gap-1.5">
                  <span className="font-mono">{settings.embedding_model}</span>
                  <Badge variant={settings.embedding_key_configured ? "default" : "destructive"}>
                    {settings.embedding_key_configured ? "Key OK" : "Thiếu Key"}
                  </Badge>
                </div>
              </div>
              <div className="flex items-center justify-between">
                <span className="font-medium">Google Drive Mirror (1-chiều):</span>
                <Badge variant={settings.gdrive_configured ? "default" : "secondary"}>
                  {settings.gdrive_configured
                    ? `${settings.gdrive_folder_ids.length} folder`
                    : "Chưa cấu hình"}
                </Badge>
              </div>
              <div className="text-[11px] text-muted-foreground pt-1">
                Vault: <code className="font-mono">{settings.vault_dir}</code>
              </div>
            </div>

            <Separator />

            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1.5">
                <Label htmlFor="memory-mode" className="text-xs">
                  Chế độ /memory
                </Label>
                <select
                  id="memory-mode"
                  value={memoryMode}
                  onChange={(e) =>
                    setMemoryMode(e.target.value as "command_only" | "suggest" | "auto")
                  }
                  className="h-9 w-full rounded-md border border-input bg-background px-2.5 text-xs"
                >
                  <option value="command_only">command_only (chỉ khi gọi lệnh)</option>
                  <option value="suggest">suggest (gợi ý sau lượt chat)</option>
                  <option value="auto">auto (tự động lưu + hoàn tác)</option>
                </select>
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="docs-update-mode" className="text-xs">
                  Chế độ /docs-update
                </Label>
                <select
                  id="docs-update-mode"
                  value={docsUpdateMode}
                  onChange={(e) =>
                    setDocsUpdateMode(e.target.value as "command_only" | "auto_detect")
                  }
                  className="h-9 w-full rounded-md border border-input bg-background px-2.5 text-xs"
                >
                  <option value="command_only">command_only (an toàn)</option>
                  <option value="auto_detect">auto_detect (tự quét khi sync)</option>
                </select>
              </div>
            </div>

            <div className="grid grid-cols-2 gap-3 items-end">
              <div className="space-y-1.5">
                <Label htmlFor="daily-budget" className="text-xs">
                  Ngân sách ngày (USD)
                </Label>
                <Input
                  id="daily-budget"
                  type="number"
                  step="0.5"
                  min="0"
                  value={budget}
                  onChange={(e) => setBudget(e.target.value)}
                  className="h-9 text-xs font-mono"
                />
              </div>

              <label className="flex items-center gap-2 h-9 cursor-pointer">
                <Checkbox
                  checked={reasoning}
                  onCheckedChange={(v) => setReasoning(Boolean(v))}
                />
                <span>Bật DeepSeek reasoning (chậm hơn)</span>
              </label>
            </div>

            <div className="flex justify-end gap-2 pt-2">
              <Button variant="outline" size="sm" onClick={() => onOpenChange(false)}>
                Đóng
              </Button>
              <Button size="sm" onClick={handleSave} disabled={saving}>
                {saving ? "Đang lưu..." : "Lưu cài đặt"}
              </Button>
            </div>
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}
