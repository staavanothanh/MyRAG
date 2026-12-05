"use client";

import { useEffect, useState } from "react";
import { buildAuthHeaders, getStoredAuthToken, myragApi } from "@/lib/api";

export async function openRawVaultFile(
  fileId: string,
  fileName: string,
  download = false
): Promise<void> {
  const url = myragApi.getRawFileUrl(fileId, download);
  const token = getStoredAuthToken();
  if (!token) {
    if (download) {
      const a = document.createElement("a");
      a.href = url;
      a.download = fileName || "document";
      a.rel = "noopener noreferrer";
      document.body.appendChild(a);
      a.click();
      a.remove();
    } else {
      window.open(url, "_blank", "noopener,noreferrer");
    }
    return;
  }

  const res = await fetch(url, { headers: buildAuthHeaders() });
  if (!res.ok) {
    throw new Error(`Không thể mở tệp gốc (HTTP ${res.status})`);
  }
  const blob = await res.blob();
  const blobUrl = URL.createObjectURL(blob);
  if (download) {
    const a = document.createElement("a");
    a.href = blobUrl;
    a.download = fileName || "document";
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(blobUrl), 15000);
  } else {
    window.open(blobUrl, "_blank", "noopener,noreferrer");
    setTimeout(() => URL.revokeObjectURL(blobUrl), 60000);
  }
}

export function AuthenticatedPageImg({
  src,
  alt,
  className,
}: {
  src: string;
  alt: string;
  className?: string;
}) {
  const token = getStoredAuthToken();
  const [unauthErrorSrc, setUnauthErrorSrc] = useState<string | null>(null);
  const [blobState, setBlobState] = useState<{ src: string; url: string | null; err: boolean }>({
    src: "",
    url: null,
    err: false,
  });

  useEffect(() => {
    if (!token) return;
    const ac = new AbortController();
    let created: string | null = null;
    fetch(src, { headers: buildAuthHeaders(), signal: ac.signal })
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.blob();
      })
      .then((blob) => {
        created = URL.createObjectURL(blob);
        setBlobState({ src, url: created, err: false });
      })
      .catch(() => {
        if (!ac.signal.aborted) {
          setBlobState({ src, url: null, err: true });
        }
      });
    return () => {
      ac.abort();
      if (created) URL.revokeObjectURL(created);
    };
  }, [src, token]);

  if (!token) {
    if (unauthErrorSrc === src) {
      return (
        <div className="p-6 text-center text-xs text-destructive">
          Không thể tải ảnh trang PDF từ chỉ mục hiện tại.
        </div>
      );
    }
    return (
      // eslint-disable-next-line @next/next/no-img-element
      <img
        src={src}
        alt={alt}
        className={className ?? "w-full h-auto block"}
        onError={() => setUnauthErrorSrc(src)}
      />
    );
  }

  const activeUrl = blobState.src === src ? blobState.url : null;
  const hasErr = blobState.src === src && blobState.err;
  if (hasErr) {
    return (
      <div className="p-6 text-center text-xs text-destructive">
        Không thể tải ảnh trang PDF (kiểm tra mật khẩu truy cập trong Cài đặt).
      </div>
    );
  }
  if (!activeUrl) {
    return (
      <div className="p-8 text-center text-xs text-muted-foreground">Đang tải ảnh trang…</div>
    );
  }
  return (
    // eslint-disable-next-line @next/next/no-img-element
    <img src={activeUrl} alt={alt} className={className ?? "w-full h-auto block"} />
  );
}
