"use client";

import { AlertTriangle, Clock, ShieldCheck, Wrench } from "@/components/icons/Icons8";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { getTroubleshootFlowState } from "@/lib/knowledgeMaintenance";
import { cn } from "@/lib/utils";

interface TroubleshootPanelProps {
  totalFiles: number;
  lastSyncedTimeText: string | null;
}

export function TroubleshootPanel({ totalFiles, lastSyncedTimeText }: TroubleshootPanelProps) {
  const state = getTroubleshootFlowState({
    maintenanceContractReady: false,
    totalFiles,
    phase: "idle",
  });

  return (
    <div className="space-y-4 text-xs">
      <div className="rounded-md border border-border bg-muted/30 p-3 space-y-2">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 font-semibold text-foreground">
            <Wrench className="h-4 w-4 text-primary shrink-0" />
            <span>{state.title}</span>
          </div>
          <Badge variant="outline" className="text-[11px] font-normal">
            Tạm khóa theo cổng an toàn
          </Badge>
        </div>
        <p className="text-foreground/90 leading-relaxed">{state.description}</p>
      </div>

      <div className="rounded-md border border-border p-3 space-y-2.5 bg-background">
        <div className="font-medium text-foreground">Thông tin trước khi chạy</div>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
          <div className="rounded border border-border/80 bg-muted/20 p-2.5 space-y-1">
            <div className="text-[11px] text-muted-foreground">Phạm vi xử lý</div>
            <div className="font-medium text-foreground">Toàn kho ({totalFiles} tài liệu)</div>
            <div className="text-[11px] text-muted-foreground">
              {lastSyncedTimeText
                ? `Cập nhật gần nhất lúc ${lastSyncedTimeText}`
                : "Chưa ghi nhận lần cập nhật thành công"}
            </div>
          </div>

          <div className="rounded border border-border/80 bg-muted/20 p-2.5 space-y-1">
            <div className="text-[11px] text-muted-foreground">Ước tính chi phí &amp; thời gian</div>
            <div className="font-medium text-foreground">{state.costLabel}</div>
            <div className="flex items-center gap-1 text-[11px] text-muted-foreground">
              <Clock className="h-3 w-3 shrink-0" />
              <span>{state.durationLabel}</span>
            </div>
          </div>
        </div>

        <div className="flex items-start gap-2 rounded border border-border/80 bg-muted/20 p-2.5">
          <ShieldCheck className="h-4 w-4 text-primary shrink-0 mt-0.5" />
          <div className="space-y-1 text-foreground/90 leading-relaxed">
            <div>{state.sourceSafetyNote}</div>
            <div>
              {state.actionEnabled
                ? "Các lựa chọn mâu thuẫn đã lưu và lịch sử trò chuyện vẫn được giữ; tài liệu có nội dung đổi sẽ được đánh dấu cần xem lại."
                : "Yêu cầu bắt buộc trước khi mở khóa: máy chủ phải chứng minh giữ được lịch sử trò chuyện, lựa chọn mâu thuẫn và khôi phục an toàn nếu lỗi."}
            </div>
          </div>
        </div>
      </div>

      <div
        role="note"
        className="flex items-start gap-2 rounded-md border border-warn/40 bg-warn-tint px-3 py-2.5 text-warn-deep"
      >
        <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
        <p className="leading-relaxed">{state.pauseWarning}</p>
      </div>

      <div
        className={cn(
          "rounded-md border p-3 space-y-2.5",
          state.tone === "destructive"
            ? "border-destructive/40 bg-destructive-tint text-danger-deep"
            : "border-border bg-muted/20"
        )}
      >
        <div className="font-medium text-foreground">{state.headline}</div>
        {state.blockerNotice && (
          <p className="text-muted-foreground leading-relaxed">{state.blockerNotice}</p>
        )}
        <div className="flex flex-wrap items-center gap-2 pt-0.5">
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={!state.actionEnabled}
            aria-disabled={!state.actionEnabled}
            title="Chờ backend hoàn tất kiểm chứng an toàn trước khi bật"
            className="min-h-11 md:min-h-9"
          >
            Bắt đầu sửa dữ liệu tìm kiếm
          </Button>
          <span className="text-[11px] text-muted-foreground">
            Nút chỉ mở khi máy chủ hoàn tất kiểm tra an toàn nâng cấp và khôi phục.
          </span>
        </div>
      </div>
    </div>
  );
}
