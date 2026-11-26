"use client";

import { useState } from "react";
import { Settings as SettingsIcon, ShieldCheck, SlidersHorizontal } from "lucide-react";
import { toast } from "sonner";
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
import {
  getStoredAuthToken,
  setStoredAuthToken,
  type S1Thresholds,
  type SecurityPostureResponse,
  type SettingsResponse,
  type SettingsUpdatePayload,
  type TelemetrySummaryResponse,
} from "@/lib/api";
import { cn } from "@/lib/utils";

interface SettingsDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  settings: SettingsResponse | undefined;
  securityPosture?: SecurityPostureResponse;
  telemetrySummary?: TelemetrySummaryResponse;
  onSave: (payload: SettingsUpdatePayload) => Promise<void>;
  onApplyCalibration: (thresholds: S1Thresholds) => Promise<void>;
  onTokenSaved?: () => void;
}

type SettingsTab = "general" | "calibration" | "security";

const THRESHOLD_LABELS: { key: keyof S1Thresholds; label: string }[] = [
  { key: "injection", label: "Prompt Injection (>=)" },
  { key: "relevance", label: "Relevance Chốt 2 (>=)" },
  { key: "evidence", label: "Answer Evidence Chốt 2 (>=)" },
  { key: "contradiction", label: "Contradiction (>=)" },
  { key: "image_visual", label: "Image Screen (>=)" },
  { key: "needs_retrieval", label: "Needs Retrieval Chốt 1 (>=)" },
  { key: "query_ambiguous", label: "Ambiguity Clarify Chốt 1 (>=)" },
  { key: "verification_risk_max", label: "Chốt 3 Max Risk (<=)" },
  { key: "tree_node", label: "Tree Node Selection (>=)" },
];

const DEFAULT_THRESHOLDS: S1Thresholds = {
  injection: 0.65,
  relevance: 0.3,
  evidence: 0.3,
  contradiction: 0.5,
  image_visual: 0.5,
  needs_retrieval: 0.3,
  query_ambiguous: 0.7,
  verification_risk_max: 0.35,
  tree_node: 0.3,
};

function SettingsDialogInner({
  onOpenChange,
  settings,
  securityPosture,
  telemetrySummary,
  onSave,
  onApplyCalibration,
  onTokenSaved,
}: Omit<SettingsDialogProps, "open">) {
  const [activeTab, setActiveTab] = useState<SettingsTab>("general");
  const [memoryMode, setMemoryMode] = useState<"command_only" | "suggest" | "auto">(
    settings?.memory_mode ?? "command_only"
  );
  const [docsUpdateMode, setDocsUpdateMode] = useState<"command_only" | "auto_detect">(
    settings?.docs_update_mode ?? "command_only"
  );
  const [budget, setBudget] = useState<string>(String(settings?.daily_budget_usd ?? 2.0));
  const [reasoning, setReasoning] = useState<boolean>(settings?.llm_reasoning_enabled ?? false);
  const [thresholds, setThresholds] = useState<S1Thresholds>(
    settings?.s1_thresholds ?? DEFAULT_THRESHOLDS
  );
  const [bearerToken, setBearerToken] = useState<string>(() => getStoredAuthToken());
  const [saving, setSaving] = useState(false);
  const [calibrating, setCalibrating] = useState(false);

  const handleSave = async () => {
    setSaving(true);
    try {
      const parsedBudget = Number.parseFloat(budget);
      await onSave({
        memory_mode: memoryMode,
        docs_update_mode: docsUpdateMode,
        daily_budget_usd: Number.isFinite(parsedBudget) ? parsedBudget : 2.0,
        llm_reasoning_enabled: reasoning,
        s1_thresholds: thresholds,
      });
      onOpenChange(false);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Không thể lưu cài đặt");
    } finally {
      setSaving(false);
    }
  };

  const handleUseRecommended = async () => {
    if (!telemetrySummary) return;
    setCalibrating(true);
    try {
      await onApplyCalibration(telemetrySummary.recommended_thresholds);
      setThresholds(telemetrySummary.recommended_thresholds);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Không thể áp dụng ngưỡng gợi ý");
    } finally {
      setCalibrating(false);
    }
  };

  const handleSaveBearerToken = () => {
    setStoredAuthToken(bearerToken);
    onTokenSaved?.();
  };

  return (
    <>
      <div className="flex flex-wrap gap-1.5 border-b border-border pb-2">
        <Button
          type="button"
          variant={activeTab === "general" ? "default" : "ghost"}
          size="sm"
          className="h-7 gap-1.5 text-xs"
          onClick={() => setActiveTab("general")}
        >
          <SettingsIcon className="h-3.5 w-3.5" /> Cấu hình chung
        </Button>
        <Button
          type="button"
          variant={activeTab === "calibration" ? "default" : "ghost"}
          size="sm"
          className="h-7 gap-1.5 text-xs"
          onClick={() => setActiveTab("calibration")}
        >
          <SlidersHorizontal className="h-3.5 w-3.5" /> Hiệu chỉnh System One
        </Button>
        <Button
          type="button"
          variant={activeTab === "security" ? "default" : "ghost"}
          size="sm"
          className="h-7 gap-1.5 text-xs"
          onClick={() => setActiveTab("security")}
        >
          <ShieldCheck className="h-3.5 w-3.5" /> Bảo mật & Di động (PWA)
        </Button>
      </div>

      {activeTab === "general" && settings && (
        <div className="space-y-4 text-xs">
          <div className="space-y-2 rounded-md border border-border p-3 bg-muted/30">
            <div className="flex items-center justify-between gap-2">
              <span className="font-medium">Role 1 — LLM:</span>
              <div className="flex items-center gap-1.5 min-w-0">
                <span className="font-mono truncate">{settings.llm_model}</span>
                <Badge variant={settings.llm_key_configured ? "default" : "destructive"}>
                  {settings.llm_key_configured ? "Key OK" : "Thiếu Key"}
                </Badge>
              </div>
            </div>
            <div className="flex items-center justify-between gap-2">
              <span className="font-medium">Role 2 — System One:</span>
              <div className="flex items-center gap-1.5 min-w-0">
                <span className="font-mono truncate">{settings.system_one_model}</span>
                <Badge variant={settings.decision_key_configured ? "default" : "destructive"}>
                  {settings.decision_key_configured ? "Key OK" : "Thiếu Key"}
                </Badge>
              </div>
            </div>
            <div className="flex items-center justify-between gap-2">
              <span className="font-medium">Role 3 — Embedding:</span>
              <div className="flex items-center gap-1.5 min-w-0">
                <span className="font-mono truncate">{settings.embedding_model}</span>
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
            <div className="text-[11px] text-muted-foreground pt-1 break-all">
              Vault: <code className="font-mono">{settings.vault_dir}</code>
            </div>
          </div>

          <Separator />

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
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

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 items-end">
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
              <Checkbox checked={reasoning} onCheckedChange={(v) => setReasoning(Boolean(v))} />
              <span>Bật DeepSeek reasoning (chậm hơn)</span>
            </label>
          </div>
        </div>
      )}

      {activeTab === "calibration" && (
        <div className="space-y-3 text-xs">
          <div className="flex items-center justify-between">
            <span className="text-muted-foreground">
              Tổng lượt gọi 30 ngày:{" "}
              <strong className="text-foreground">{telemetrySummary?.total_calls ?? 0}</strong>
            </span>
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="h-7 text-xs"
              disabled={!telemetrySummary || calibrating}
              onClick={handleUseRecommended}
            >
              {calibrating ? "Đang áp dụng..." : "Áp dụng ngưỡng gợi ý"}
            </Button>
          </div>

          {telemetrySummary && telemetrySummary.diagnostics.length > 0 && (
            <div className="rounded-md border border-border bg-muted/30 p-2.5 space-y-1">
              {telemetrySummary.diagnostics.map((diag, idx) => (
                <p key={idx} className="text-[11px] leading-snug text-foreground">
                  • {diag}
                </p>
              ))}
            </div>
          )}

          {telemetrySummary && telemetrySummary.gates.length > 0 && (
            <div className="overflow-x-auto rounded-md border border-border">
              <table className="w-full text-[11px]">
                <thead className="bg-muted/60">
                  <tr>
                    <th className="px-2 py-1 text-left">Gate</th>
                    <th className="px-2 py-1 text-right">Calls</th>
                    <th className="px-2 py-1 text-right">p50 ms</th>
                    <th className="px-2 py-1 text-right">p95 ms</th>
                    <th className="px-2 py-1 text-right">Accept</th>
                  </tr>
                </thead>
                <tbody>
                  {telemetrySummary.gates.map((g) => (
                    <tr key={g.gate} className="border-t border-border/60">
                      <td className="px-2 py-1 font-mono">{g.gate}</td>
                      <td className="px-2 py-1 text-right font-mono">{g.count}</td>
                      <td className="px-2 py-1 text-right font-mono">{g.p50_latency_ms}</td>
                      <td className="px-2 py-1 text-right font-mono">{g.p95_latency_ms}</td>
                      <td className="px-2 py-1 text-right font-mono">
                        {(g.accept_rate * 100).toFixed(0)}%
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          <Separator />

          <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5">
            {THRESHOLD_LABELS.map(({ key, label }) => (
              <div key={key} className="space-y-1">
                <Label htmlFor={`th-${key}`} className="text-[11px]">
                  {label}
                </Label>
                <Input
                  id={`th-${key}`}
                  type="number"
                  step="0.05"
                  min="0"
                  max="1"
                  value={thresholds[key]}
                  onChange={(e) => {
                    const val = Number.parseFloat(e.target.value);
                    setThresholds((prev) => ({
                      ...prev,
                      [key]: Number.isFinite(val) ? val : prev[key],
                    }));
                  }}
                  className="h-8 text-xs font-mono"
                />
              </div>
            ))}
          </div>
        </div>
      )}

      {activeTab === "security" && (
        <div className="space-y-3 text-xs">
          {securityPosture && (
            <div className="rounded-md border border-border bg-muted/30 p-3 space-y-2">
              <div className="flex items-center justify-between">
                <span className="font-medium">Chế độ truy cập:</span>
                <Badge variant="outline" className="font-mono">
                  {securityPosture.remote_access_mode}
                </Badge>
              </div>
              <div className="flex items-center justify-between">
                <span className="font-medium">Mật khẩu ứng dụng (&gt;= 16 ký tự):</span>
                <Badge variant={securityPosture.app_password_strong ? "default" : "secondary"}>
                  {securityPosture.app_password_strong
                    ? "Đạt chuẩn"
                    : securityPosture.app_password_configured
                      ? "Còn ngắn"
                      : "Chưa đặt"}
                </Badge>
              </div>
              <div className="flex items-center justify-between">
                <span className="font-medium">Cloudflare Access Zero Trust:</span>
                <Badge
                  variant={
                    securityPosture.cf_access_configured
                      ? "default"
                      : securityPosture.cf_access_enabled
                        ? "destructive"
                        : "secondary"
                  }
                >
                  {securityPosture.cf_access_configured
                    ? "Đã kích hoạt"
                    : securityPosture.cf_access_enabled
                      ? "Thiếu cấu hình AUD/Domain"
                      : "Đang tắt"}
                </Badge>
              </div>
              <div className="flex items-center justify-between">
                <span className="font-medium">Rate limit (API / Chat SSE):</span>
                <span className="font-mono">
                  {securityPosture.rate_limit_rpm} / {securityPosture.chat_rate_limit_rpm} RPM
                </span>
              </div>
              {securityPosture.warnings.length > 0 && (
                <div className="pt-1 space-y-1 text-amber-600 dark:text-amber-400">
                  {securityPosture.warnings.map((w, idx) => (
                    <p key={idx} className="text-[11px] leading-snug">
                      • {w}
                    </p>
                  ))}
                </div>
              )}
            </div>
          )}

          <div className="space-y-1.5 rounded-md border border-border p-3">
            <Label htmlFor="remote-bearer-token" className="text-xs">
              Bearer Token trên trình duyệt / PWA (chỉ lưu trong sessionStorage)
            </Label>
            <div className="flex gap-2">
              <Input
                id="remote-bearer-token"
                type="password"
                placeholder="Nhập MYRAG_APP_PASSWORD nếu truy cập qua Tailscale / Tunnel"
                value={bearerToken}
                onChange={(e) => setBearerToken(e.target.value)}
                className="h-8 text-xs font-mono"
              />
              <Button
                type="button"
                size="sm"
                variant="outline"
                className={cn("h-8 shrink-0 text-xs")}
                onClick={handleSaveBearerToken}
              >
                Lưu Token
              </Button>
            </div>
            <p className="text-[11px] text-muted-foreground">
              Khuyến nghị mặc định: cài Tailscale trên PC + điện thoại (WireGuard nội bộ). Nếu
              mở qua Cloudflare Tunnel, bật Zero Trust OTP/OAuth trong Cloudflare dashboard và điền{" "}
              <code className="font-mono">MYRAG_CF_ACCESS_*</code> vào{" "}
              <code className="font-mono">.env</code>.
            </p>
          </div>
        </div>
      )}

      <div className="flex justify-end gap-2 pt-2">
        <Button variant="outline" size="sm" onClick={() => onOpenChange(false)}>
          Đóng
        </Button>
        <Button size="sm" onClick={handleSave} disabled={saving}>
          {saving ? "Đang lưu..." : "Lưu cài đặt"}
        </Button>
      </div>
    </>
  );
}

export function SettingsDialog({ open, onOpenChange, settings, ...rest }: SettingsDialogProps) {
  const formKey = `${open}-${settings?.memory_mode ?? ""}-${settings?.docs_update_mode ?? ""}-${settings?.daily_budget_usd ?? ""}-${settings?.llm_reasoning_enabled ?? ""}-${JSON.stringify(settings?.s1_thresholds ?? {})}`;

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-2xl max-h-[88dvh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>Cài đặt MyRAG (Phase 4 Control Center)</DialogTitle>
          <DialogDescription>
            Khóa API và OAuth credentials luôn lưu an toàn trong `.env` backend, không bao giờ gửi
            ra trình duyệt.
          </DialogDescription>
        </DialogHeader>

        {open && (
          <SettingsDialogInner
            key={formKey}
            onOpenChange={onOpenChange}
            settings={settings}
            {...rest}
          />
        )}
      </DialogContent>
    </Dialog>
  );
}
