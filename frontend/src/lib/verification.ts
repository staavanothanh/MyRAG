import type { VerificationResult } from "@/lib/api";

export type VerificationBadgeKind =
  | "verifying"
  | "verified"
  | "partial"
  | "legacy_unverified_coverage"
  | "caution"
  | "error";

export interface VerificationDisplayState {
  kind: VerificationBadgeKind;
  label: string;
  tooltip: string;
  coverageSummary: string | null;
}

export function getVerificationDisplay(
  verification: VerificationResult
): VerificationDisplayState {
  if (verification.status === "verifying") {
    return {
      kind: "verifying",
      label: "Đang kiểm tra nguồn…",
      tooltip: "Đang đối chiếu câu trả lời với tài liệu gốc",
      coverageSummary: null,
    };
  }

  if (verification.status === "error") {
    return {
      kind: "error",
      label: "Chưa kiểm chứng được",
      tooltip: verification.reason ?? "Chưa thể kiểm chứng tự động",
      coverageSummary: null,
    };
  }

  const cov = verification.coverage;
  const covSummary = cov
    ? `${cov.checked}/${cov.total} nguồn · ${cov.answer_checked_chars}/${cov.answer_total_chars} ký tự`
    : null;

  const isCovComplete =
    cov !== undefined &&
    cov !== null &&
    cov.checked >= cov.total &&
    cov.answer_checked_chars >= cov.answer_total_chars;

  if (verification.status === "verified") {
    if (!cov) {
      // Legacy persisted data without `coverage` must never show full green verified badge
      return {
        kind: "legacy_unverified_coverage",
        label: "Mới đối chiếu một phần",
        tooltip:
          "Dữ liệu phiên cũ chưa có thông số độ phủ kiểm chứng; vui lòng xem lại nguồn trực tiếp.",
        coverageSummary: null,
      };
    }
    if (!isCovComplete) {
      return {
        kind: "partial",
        label: "Mới đối chiếu một phần",
        tooltip:
          verification.reason ??
          `Mới đối chiếu một phần (${covSummary}). Vui lòng kiểm tra thêm phần còn lại.`,
        coverageSummary: covSummary,
      };
    }
    return {
      kind: "verified",
      label: "Đã đối chiếu nguồn",
      tooltip: verification.reason ?? "Nội dung đã được đối chiếu đầy đủ với tài liệu gốc",
      coverageSummary: covSummary,
    };
  }

  // status === "caution"
  const unmatchedCount = verification.code_check?.unmatched_labels?.length ?? 0;
  const risk = verification.risk ?? 0;
  if (cov && !isCovComplete && unmatchedCount === 0 && risk < 0.35) {
    return {
      kind: "partial",
      label: "Mới đối chiếu một phần",
      tooltip:
        verification.reason ??
        `Mới đối chiếu một phần (${covSummary}). Vui lòng xem thêm trích dẫn chưa kiểm hết.`,
      coverageSummary: covSummary,
    };
  }

  return {
    kind: "caution",
    label: "Cần xem lại nguồn",
    tooltip: verification.reason ?? "Một phần trích dẫn cần xem lại trực tiếp",
    coverageSummary: covSummary,
  };
}
