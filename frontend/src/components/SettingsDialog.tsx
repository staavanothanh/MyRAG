"use client";

import { useRef, useState } from "react";
import {
  Copy,
  Download,
  RefreshCw,
  Settings as SettingsIcon,
  ShieldCheck,
  SlidersHorizontal,
  Upload,
  Wrench,
} from "@/components/icons/Icons8";
import { toast } from "sonner";
import { TroubleshootPanel } from "@/components/TroubleshootPanel";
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
  myragApi,
  setStoredAuthToken,
  type S1Thresholds,
  type SecurityPostureResponse,
  type SettingsResponse,
  type SettingsUpdatePayload,
  type SystemUpdateCheckResponse,
  type SystemVersionResponse,
  type TelemetrySummaryResponse,
} from "@/lib/api";
import { cn } from "@/lib/utils";

export type SettingsTab = "basic" | "advanced" | "troubleshoot";

interface SettingsDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  initialTab?: SettingsTab;
  totalVaultFiles?: number;
  lastSyncedTimeText?: string | null;
  settings: SettingsResponse | undefined;
  securityPosture?: SecurityPostureResponse;
  telemetrySummary?: TelemetrySummaryResponse;
  onSave: (payload: SettingsUpdatePayload) => Promise<void>;
  onApplyCalibration: (thresholds: S1Thresholds) => Promise<void>;
  onTokenSaved?: () => void;
  systemVersion?: SystemVersionResponse;
  initialUpdateCheck?: SystemUpdateCheckResponse;
  onUpdateStateChanged?: () => void;
}

const THRESHOLD_LABELS: { key: keyof S1Thresholds; label: string }[] = [
  { key: "injection", label: "Lọc nội dung bất thường (>=)" },
  { key: "relevance", label: "Độ liên quan nguồn (>=)" },
  { key: "evidence", label: "Đủ bằng chứng trả lời (>=)" },
  { key: "contradiction", label: "Phát hiện mâu thuẫn (>=)" },
  { key: "image_visual", label: "Lọc trang PDF có hình/bảng (>=)" },
  { key: "needs_retrieval", label: "Cần tra cứu kho (>=)" },
  { key: "query_ambiguous", label: "Ngưỡng hỏi làm rõ (>=)" },
  { key: "verification_risk_max", label: "Giới hạn rủi ro tối đa (<=)" },
  { key: "tree_node", label: "Chọn mục lục tài liệu (>=)" },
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
  initialTab = "basic",
  totalVaultFiles = 0,
  lastSyncedTimeText = null,
  settings,
  securityPosture,
  telemetrySummary,
  onSave,
  onApplyCalibration,
  onTokenSaved,
  systemVersion,
  initialUpdateCheck,
  onUpdateStateChanged,
}: Omit<SettingsDialogProps, "open">) {
  const [activeTab, setActiveTab] = useState<SettingsTab>(initialTab);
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
  const [checkingUpdate, setCheckingUpdate] = useState(false);
  const [applyingUpdate, setApplyingUpdate] = useState(false);
  const [restartingApp, setRestartingApp] = useState(false);
  const [updateCheck, setUpdateCheck] = useState<SystemUpdateCheckResponse | undefined>(
    initialUpdateCheck
  );
  const patchFileInputRef = useRef<HTMLInputElement | null>(null);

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

  const handleCopyVaultDir = async () => {
    if (!settings?.vault_dir) return;
    try {
      await navigator.clipboard.writeText(settings.vault_dir);
      toast.success("Đã sao chép đường dẫn thư mục kho");
    } catch {
      toast.error("Không thể sao chép tự động, vui lòng bôi đen để chép");
    }
  };

  const triggerRestartAndReload = async () => {
    setRestartingApp(true);
    try {
      const res = await myragApi.restartForUpdate();
      toast.success(res.message);
      if (!res.restarting) {
        setRestartingApp(false);
        onUpdateStateChanged?.();
        return;
      }
      for (let attempt = 0; attempt < 45; attempt += 1) {
        await new Promise((r) => setTimeout(r, 1000));
        try {
          const health = await myragApi.getHealth();
          if (health.status === "ok") {
            window.location.reload();
            return;
          }
        } catch {
          // Server is restarting; keep polling
        }
      }
      setRestartingApp(false);
      toast.info("Ứng dụng đang khởi động lại, bạn có thể tải lại trang sau vài giây.");
    } catch (err) {
      setRestartingApp(false);
      toast.error(err instanceof Error ? err.message : "Không thể khởi động lại ứng dụng");
    }
  };

  const handleCheckUpdate = async () => {
    setCheckingUpdate(true);
    try {
      const res = await myragApi.checkSystemUpdate();
      setUpdateCheck(res);
      onUpdateStateChanged?.();
      if (!res.manifest_configured) {
        toast.info("Chưa cấu hình máy chủ cập nhật trực tuyến; bạn vẫn có thể chọn tệp .zip.");
      } else if (res.update_available) {
        toast.success(`Đã có phiên bản mới v${res.latest_version}`);
      } else {
        toast.success(`Bạn đang dùng phiên bản mới nhất (v${res.current_version})`);
      }
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Không thể kiểm tra cập nhật");
    } finally {
      setCheckingUpdate(false);
    }
  };

  const handleDownloadAndApplyUpdate = async () => {
    setApplyingUpdate(true);
    try {
      await myragApi.stageSystemUpdate(updateCheck?.latest_version);
      onUpdateStateChanged?.();
      await triggerRestartAndReload();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Không thể tải gói cập nhật");
    } finally {
      setApplyingUpdate(false);
    }
  };

  const handleUploadPatchFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setApplyingUpdate(true);
    try {
      const pending = await myragApi.uploadSystemUpdate(file);
      toast.success(`Đã chuẩn bị gói cập nhật ${pending.version} (${pending.files_count} tệp)`);
      onUpdateStateChanged?.();
      await triggerRestartAndReload();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Tệp cập nhật .zip không hợp lệ");
    } finally {
      setApplyingUpdate(false);
    }
  };

  return (
    <>
      <div
        role="tablist"
        aria-label="Mục cài đặt"
        className="flex flex-wrap gap-1.5 border-b border-border pb-2"
      >
        <Button
          type="button"
          role="tab"
          aria-selected={activeTab === "basic"}
          variant={activeTab === "basic" ? "default" : "ghost"}
          size="sm"
          className="h-9 md:h-8 gap-1.5 text-xs"
          onClick={() => setActiveTab("basic")}
        >
          <SettingsIcon className="h-3.5 w-3.5" /> Cơ bản
        </Button>
        <Button
          type="button"
          role="tab"
          aria-selected={activeTab === "troubleshoot"}
          variant={activeTab === "troubleshoot" ? "default" : "ghost"}
          size="sm"
          className="h-9 md:h-8 gap-1.5 text-xs"
          onClick={() => setActiveTab("troubleshoot")}
        >
          <Wrench className="h-3.5 w-3.5" /> Khắc phục sự cố
        </Button>
        <Button
          type="button"
          role="tab"
          aria-selected={activeTab === "advanced"}
          variant={activeTab === "advanced" ? "default" : "ghost"}
          size="sm"
          className="h-9 md:h-8 gap-1.5 text-xs"
          onClick={() => setActiveTab("advanced")}
        >
          <SlidersHorizontal className="h-3.5 w-3.5" /> Nâng cao (Kỹ thuật)
        </Button>
      </div>

      {activeTab === "basic" && settings && (
        <div className="space-y-4 text-xs">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div className="space-y-1.5">
              <Label htmlFor="memory-mode" className="text-xs">
                Cách trợ lý ghi nhớ sở thích
              </Label>
              <select
                id="memory-mode"
                value={memoryMode}
                onChange={(e) =>
                  setMemoryMode(e.target.value as "command_only" | "suggest" | "auto")
                }
                className="h-9 w-full rounded-md border border-input bg-background px-2.5 text-xs"
              >
                <option value="command_only">Chỉ khi tôi yêu cầu</option>
                <option value="suggest">Hỏi trước khi lưu sau lượt trả lời</option>
                <option value="auto">Tự động lưu (có nút hoàn tác)</option>
              </select>
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="docs-update-mode" className="text-xs">
                Kiểm tra cập nhật tài liệu
              </Label>
              <select
                id="docs-update-mode"
                value={docsUpdateMode}
                onChange={(e) =>
                  setDocsUpdateMode(e.target.value as "command_only" | "auto_detect")
                }
                className="h-9 w-full rounded-md border border-input bg-background px-2.5 text-xs"
              >
                <option value="command_only">Chỉ khi tôi bấm quét</option>
                <option value="auto_detect">Tự kiểm tra khi đồng bộ kho</option>
              </select>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 items-end">
            <div className="space-y-1.5">
              <Label htmlFor="daily-budget" className="text-xs">
                Giới hạn chi phí ngày (USD)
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
              <span>Ưu tiên suy luận sâu cho câu hỏi khó (chậm hơn)</span>
            </label>
          </div>

          <Separator />

          <div className="space-y-2.5 rounded-md border border-border p-3 bg-muted/30">
            <div className="flex items-center justify-between gap-2">
              <span className="font-medium">Thư mục chứa tài liệu trên máy:</span>
              <Button
                type="button"
                variant="outline"
                size="sm"
                className="h-7 px-2 text-xs gap-1 shrink-0"
                onClick={handleCopyVaultDir}
              >
                <Copy className="h-3 w-3" /> Sao chép đường dẫn
              </Button>
            </div>
            <div className="font-mono text-xs text-muted-foreground break-all rounded border border-border bg-background px-2.5 py-1.5">
              {settings.vault_dir}
            </div>
            <div className="flex items-center justify-between pt-1">
              <span className="font-medium">Đồng bộ Google Drive (1 chiều về máy):</span>
              <Badge variant={settings.gdrive_configured ? "default" : "secondary"}>
                {settings.gdrive_configured
                  ? `Đang nối ${settings.gdrive_folder_ids.length} thư mục`
                  : "Chưa kết nối"}
              </Badge>
            </div>
          </div>

          <div className="space-y-2.5 rounded-md border border-border p-3 bg-muted/30">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <span className="font-medium">Cập nhật phần mềm:</span>
                <Badge variant="outline" className="font-mono">
                  v{systemVersion?.current_version ?? "0.1.0"}
                </Badge>
                {updateCheck?.update_available && (
                  <Badge variant="default">Có bản mới v{updateCheck.latest_version}</Badge>
                )}
                {systemVersion?.pending_update && (
                  <Badge variant="secondary">
                    Chờ áp dụng {systemVersion.pending_update.version}
                  </Badge>
                )}
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                {systemVersion?.manifest_configured && (
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    className="h-7 px-2.5 text-xs gap-1"
                    disabled={checkingUpdate || applyingUpdate || restartingApp}
                    onClick={handleCheckUpdate}
                  >
                    <RefreshCw className={cn("h-3 w-3", checkingUpdate && "animate-spin")} />
                    {checkingUpdate ? "Đang kiểm tra..." : "Kiểm tra bản mới"}
                  </Button>
                )}
                <input
                  ref={patchFileInputRef}
                  type="file"
                  accept=".zip"
                  className="hidden"
                  onChange={handleUploadPatchFile}
                />
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  className="h-7 px-2.5 text-xs gap-1"
                  disabled={applyingUpdate || restartingApp}
                  onClick={() => patchFileInputRef.current?.click()}
                >
                  <Upload className="h-3 w-3" />
                  Cập nhật từ tệp .zip
                </Button>
              </div>
            </div>

            {updateCheck?.update_available && (
              <div className="rounded border border-primary/30 bg-background p-2.5 space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-medium text-foreground">
                    Phiên bản mới v{updateCheck.latest_version} đã sẵn sàng
                  </span>
                  <Button
                    type="button"
                    size="sm"
                    className="h-7 px-2.5 text-xs gap-1"
                    disabled={applyingUpdate || restartingApp}
                    onClick={handleDownloadAndApplyUpdate}
                  >
                    <Download className="h-3 w-3" />
                    {restartingApp
                      ? "Đang khởi động lại..."
                      : applyingUpdate
                        ? "Đang tải..."
                        : "Tải & Cập nhật ngay"}
                  </Button>
                </div>
                {updateCheck.notes && (
                  <p className="text-[11px] text-muted-foreground whitespace-pre-line">
                    {updateCheck.notes}
                  </p>
                )}
              </div>
            )}

            {systemVersion?.pending_update && !updateCheck?.update_available && (
              <div className="flex items-center justify-between gap-2 rounded border border-border bg-background p-2">
                <span className="text-[11px] text-muted-foreground">
                  Bản {systemVersion.pending_update.version} đã sẵn sàng (
                  {systemVersion.pending_update.files_count} tệp).
                </span>
                <Button
                  type="button"
                  size="sm"
                  className="h-7 px-2.5 text-xs"
                  disabled={restartingApp}
                  onClick={triggerRestartAndReload}
                >
                  {restartingApp ? "Đang khởi động lại..." : "Áp dụng & Khởi động lại"}
                </Button>
              </div>
            )}

            <p className="text-[11px] text-muted-foreground">
              {restartingApp
                ? "Đang áp dụng bản cập nhật và khởi động lại MyRAG… trang sẽ tự tải lại sau vài giây."
                : "Toàn bộ tài liệu (data\\vault), chỉ mục và lịch sử hội thoại luôn được giữ nguyên khi cập nhật."}
            </p>
          </div>
        </div>
      )}

      {activeTab === "troubleshoot" && (
        <TroubleshootPanel
          totalFiles={totalVaultFiles}
          lastSyncedTimeText={lastSyncedTimeText}
        />
      )}

      {activeTab === "advanced" && (
        <div className="space-y-4 text-xs">
          <div className="rounded-md border border-warn/40 bg-warn-tint px-3 py-2 text-xs text-warn-deep">
            Các thông số dưới đây dùng cho tinh chỉnh kỹ thuật. Nếu ứng dụng đang trả lời ổn định,
            bạn không cần thay đổi phần này.
          </div>

          {settings && (
            <div className="space-y-2 rounded-md border border-border p-3 bg-muted/30">
              <div className="font-semibold text-foreground">Mô hình AI &amp; Khóa kết nối</div>
              <div className="flex items-center justify-between gap-2">
                <span className="font-medium">Mô hình trả lời chính:</span>
                <div className="flex items-center gap-1.5 min-w-0">
                  <span className="font-mono truncate">{settings.llm_model}</span>
                  <Badge variant={settings.llm_key_configured ? "default" : "destructive"}>
                    {settings.llm_key_configured ? "Đã nối" : "Thiếu khóa"}
                  </Badge>
                </div>
              </div>
              <div className="flex items-center justify-between gap-2">
                <span className="font-medium">Mô hình kiểm chứng:</span>
                <div className="flex items-center gap-1.5 min-w-0">
                  <span className="font-mono truncate">{settings.system_one_model}</span>
                  <Badge variant={settings.decision_key_configured ? "default" : "destructive"}>
                    {settings.decision_key_configured ? "Đã nối" : "Thiếu khóa"}
                  </Badge>
                </div>
              </div>
              <div className="flex items-center justify-between gap-2">
                <span className="font-medium">Mô hình lập chỉ mục tìm kiếm:</span>
                <div className="flex items-center gap-1.5 min-w-0">
                  <span className="font-mono truncate">{settings.embedding_model}</span>
                  <Badge variant={settings.embedding_key_configured ? "default" : "destructive"}>
                    {settings.embedding_key_configured ? "Đã nối" : "Thiếu khóa"}
                  </Badge>
                </div>
              </div>
            </div>
          )}

          <div className="space-y-3 rounded-md border border-border p-3">
            <div className="flex items-center justify-between">
              <span className="font-semibold text-foreground">
                Hiệu chỉnh độ chặt kiểm chứng ({telemetrySummary?.total_calls ?? 0} lượt / 30 ngày)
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
                      <th className="px-2 py-1 text-left">Bộ lọc</th>
                      <th className="px-2 py-1 text-right">Lượt</th>
                      <th className="px-2 py-1 text-right">p50 ms</th>
                      <th className="px-2 py-1 text-right">p95 ms</th>
                      <th className="px-2 py-1 text-right">Tỉ lệ đạt</th>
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

            <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5 pt-1">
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

          <div className="space-y-3 rounded-md border border-border p-3">
            <div className="flex items-center gap-1.5 font-semibold text-foreground">
              <ShieldCheck className="h-4 w-4 text-primary" />
              Bảo mật &amp; Truy cập từ xa (Điện thoại / PWA)
            </div>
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
                  <span className="font-medium">Giới hạn tốc độ gửi yêu cầu:</span>
                  <span className="font-mono">
                    {securityPosture.rate_limit_rpm} / {securityPosture.chat_rate_limit_rpm} lượt/phút
                  </span>
                </div>
                {securityPosture.warnings.length > 0 && (
                  <div className="pt-1 space-y-1 text-warn-deep">
                    {securityPosture.warnings.map((w, idx) => (
                      <p key={idx} className="text-[11px] leading-snug">
                        • {w}
                      </p>
                    ))}
                  </div>
                )}
              </div>
            )}

            <div className="space-y-1.5">
              <Label htmlFor="remote-bearer-token" className="text-xs">
                Mật khẩu truy cập trên trình duyệt / điện thoại (lưu tạm trong phiên mở tab)
              </Label>
              <div className="flex gap-2">
                <Input
                  id="remote-bearer-token"
                  type="password"
                  placeholder="Nhập mật khẩu ứng dụng nếu mở từ thiết bị khác"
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
                  Lưu mật khẩu
                </Button>
              </div>
            </div>
          </div>
        </div>
      )}

      <div className="flex justify-end gap-2 pt-2">
        <Button variant="outline" size="sm" onClick={() => onOpenChange(false)}>
          Đóng
        </Button>
        {activeTab !== "troubleshoot" && (
          <Button size="sm" onClick={handleSave} disabled={saving}>
            {saving ? "Đang lưu..." : "Lưu cài đặt"}
          </Button>
        )}
      </div>
    </>
  );
}

export function SettingsDialog({
  open,
  onOpenChange,
  initialTab = "basic",
  settings,
  ...rest
}: SettingsDialogProps) {
  const formKey = `${open}-${initialTab}-${settings?.memory_mode ?? ""}-${settings?.docs_update_mode ?? ""}-${settings?.daily_budget_usd ?? ""}-${settings?.llm_reasoning_enabled ?? ""}-${JSON.stringify(settings?.s1_thresholds ?? {})}`;

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-2xl max-h-[88dvh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>Cài đặt</DialogTitle>
          <DialogDescription>
            Tùy chỉnh cách trợ lý làm việc. Các khóa kết nối luôn được bảo mật trên máy chủ của bạn.
          </DialogDescription>
        </DialogHeader>

        {open && (
          <SettingsDialogInner
            key={formKey}
            onOpenChange={onOpenChange}
            initialTab={initialTab}
            settings={settings}
            {...rest}
          />
        )}

        <div className="border-t border-border/60 pt-3 text-[11px] text-muted-foreground flex items-center justify-between">
          <span>
            Biểu tượng giao diện bởi{" "}
            <a
              href="https://icons8.com"
              target="_blank"
              rel="noopener noreferrer"
              className="underline underline-offset-2 hover:text-foreground transition-colors"
            >
              Icons8
            </a>
          </span>
        </div>
      </DialogContent>
    </Dialog>
  );
}
