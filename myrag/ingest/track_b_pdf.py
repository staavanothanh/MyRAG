"""Track B ingestion: Layout & Vision PDF extraction (pymupdf + System One + Vision OCR).

Handles scanned PDFs and native PDFs containing embedded charts/tables while caching
rendered page PNGs and OCR Markdown by `page_sha256`.
"""

from __future__ import annotations

import asyncio
import hashlib
import io
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pymupdf
from PIL import Image

from myrag.ai.llm import LLMAdapter
from myrag.ai.system_one import SystemOneJudge
from myrag.db.store import LocalStore
from myrag.ingest.track_c import ExtractResult
from myrag.utils.chunking import TextBlock

_MIN_NATIVE_PAGE_CHARS = 40
_MIN_IMAGE_DIM_PX = 120
_PROCESS_POOL_PAGE_THRESHOLD = 6
_VISION_JPEG_THRESHOLD_BYTES = 800_000
_VISION_MAX_DIM_PX = 1600

OCR_PROMPT = (
    "You are a high-precision document digitization engine. Transcribe EVERY visible word, "
    "number, heading, footnote, table, stamp, and signature from this document page image into "
    "clean GitHub-Flavored Markdown.\n"
    "Rules:\n"
    "1. Preserve the original language(s) and diacritics strictly verbatim — do NOT translate.\n"
    "2. Preserve section hierarchy using Markdown headings (#, ##, ###).\n"
    "3. Render any tabular data as clean Markdown tables preserving all columns and values.\n"
    "4. Output ONLY the transcribed Markdown content for this page, with no preamble."
)

VISUAL_EXTRACT_PROMPT = (
    "Extract ONLY the factual data, labels, trends, numbers, and tables shown inside the "
    "charts, diagrams, or image-tables on this page into concise GitHub-Flavored Markdown.\n"
    "Do not repeat normal surrounding body text. Preserve the original language(s) verbatim."
)


@dataclass(slots=True)
class _RenderedPage:
    page_num: int
    native_text: str
    png_rel_path: str
    png_abs_path: str
    page_sha256: str
    has_candidate_images: bool
    page_width: float
    page_height: float
    image_metrics: list[dict[str, Any]]


def _prepare_vision_image(png_bytes: bytes) -> tuple[bytes, str]:
    """Compress oversized rendered PNGs to bounded JPEG before multimodal Vision LLM calls."""
    if len(png_bytes) <= _VISION_JPEG_THRESHOLD_BYTES:
        return png_bytes, "image/png"
    try:
        with Image.open(io.BytesIO(png_bytes)) as img:
            if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
                rgba = img.convert("RGBA")
                bg = Image.new("RGB", rgba.size, (255, 255, 255))
                bg.paste(rgba, mask=rgba.split()[3])
                rgb_img = bg
            elif img.mode != "RGB":
                rgb_img = img.convert("RGB")
            else:
                rgb_img = img.copy()

        rgb_img.thumbnail((_VISION_MAX_DIM_PX, _VISION_MAX_DIM_PX), Image.Resampling.LANCZOS)
        out = io.BytesIO()
        rgb_img.save(out, format="JPEG", quality=85, optimize=True)
        jpeg_bytes = out.getvalue()
        if len(jpeg_bytes) < len(png_bytes):
            return jpeg_bytes, "image/jpeg"
    except Exception:
        pass
    return png_bytes, "image/png"


def _render_and_preflight_pdf_worker(
    rel_path: str,
    raw: bytes,
    index_dir_str: str,
) -> list[dict[str, object]]:
    """Top-level picklable worker rendering upright 150-DPI page PNGs & preflight metadata."""
    index_dir = Path(index_dir_str)
    file_hash = hashlib.sha256(rel_path.encode("utf-8")).hexdigest()[:12]
    out_dir = index_dir / "page_cache" / file_hash
    out_dir.mkdir(parents=True, exist_ok=True)

    doc = pymupdf.open(stream=raw, filetype="pdf")
    rendered: list[dict[str, object]] = []
    try:
        for page_idx in range(doc.page_count):
            page_num = page_idx + 1
            page = doc.load_page(page_idx)
            native_text = str(page.get_text("text") or "").strip()
            page_width = round(float(page.rect.width), 1)
            page_height = round(float(page.rect.height), 1)
            page_area = max(page_width * page_height, 1.0)

            # Check if page contains non-tiny raster images (charts/diagrams vs 16px icons)
            image_metrics: list[dict[str, Any]] = []
            for img_info in page.get_images(full=True):
                xref = int(img_info[0]) if img_info else 0
                width = int(img_info[2]) if len(img_info) > 2 else 0
                height = int(img_info[3]) if len(img_info) > 3 else 0
                if width >= _MIN_IMAGE_DIM_PX and height >= _MIN_IMAGE_DIM_PX:
                    cov = 0.0
                    try:
                        rects = page.get_image_rects(xref)
                        if rects:
                            rect_area = sum(
                                max(0.0, float(r.width) * float(r.height)) for r in rects
                            )
                            cov = min(1.0, max(0.0, rect_area / page_area))
                    except Exception:
                        cov = 0.0
                    image_metrics.append(
                        {
                            "width_px": width,
                            "height_px": height,
                            "coverage_ratio": round(cov, 3),
                        }
                    )

            image_metrics.sort(
                key=lambda m: (
                    float(m["coverage_ratio"]),
                    int(m["width_px"]) * int(m["height_px"]),
                ),
                reverse=True,
            )
            image_metrics = image_metrics[:8]
            has_large_image = bool(image_metrics)

            pix = page.get_pixmap(dpi=150)
            png_bytes = pix.tobytes("png")
            page_sha = hashlib.sha256(png_bytes).hexdigest()
            png_rel = f"page_cache/{file_hash}/p{page_num:04d}.png"
            png_abs = index_dir / png_rel
            png_abs.write_bytes(png_bytes)

            rendered.append(
                {
                    "page_num": page_num,
                    "native_text": native_text,
                    "png_rel_path": png_rel,
                    "png_abs_path": str(png_abs),
                    "page_sha256": page_sha,
                    "has_candidate_images": has_large_image,
                    "page_width": page_width,
                    "page_height": page_height,
                    "image_metrics": image_metrics,
                }
            )
    finally:
        doc.close()
    return rendered


def _count_pdf_pages(raw: bytes) -> int:
    doc = pymupdf.open(stream=raw, filetype="pdf")
    try:
        return int(doc.page_count)
    finally:
        doc.close()


def _coerce_metrics(raw: object) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        return []
    return [dict(item) for item in raw if isinstance(item, dict)]


class LayoutVisionPDFTrack:
    """Preflights PDF pages, screens embedded visuals with System One, and runs cached OCR."""

    def __init__(
        self,
        *,
        store: LocalStore,
        llm: LLMAdapter,
        judge: SystemOneJudge,
        index_dir: Path,
        ocr_concurrency: int = 3,
    ) -> None:
        self.store = store
        self.llm = llm
        self.judge = judge
        self.index_dir = index_dir
        self.ocr_concurrency = max(1, ocr_concurrency)

    async def extract(
        self,
        *,
        rel_path: str,
        title: str,
        raw: bytes,
        on_progress: Callable[[str], None] | None = None,
    ) -> ExtractResult:
        page_count = await asyncio.to_thread(_count_pdf_pages, raw)
        if page_count == 0:
            return ExtractResult(
                blocks=[],
                track="track_b",
                status="skipped_empty",
                message="Empty PDF document",
            )

        if on_progress is not None:
            with suppress(Exception):
                on_progress(f"Đang render {page_count} trang PDF — {title}")

        if page_count >= _PROCESS_POOL_PAGE_THRESHOLD:
            loop = asyncio.get_running_loop()
            with ProcessPoolExecutor(max_workers=2) as pool:
                raw_pages = await loop.run_in_executor(
                    pool, _render_and_preflight_pdf_worker, rel_path, raw, str(self.index_dir)
                )
        else:
            raw_pages = await asyncio.to_thread(
                _render_and_preflight_pdf_worker, rel_path, raw, str(self.index_dir)
            )

        rendered = [
            _RenderedPage(
                page_num=int(str(p["page_num"])),
                native_text=str(p["native_text"]),
                png_rel_path=str(p["png_rel_path"]),
                png_abs_path=str(p["png_abs_path"]),
                page_sha256=str(p["page_sha256"]),
                has_candidate_images=bool(p["has_candidate_images"]),
                page_width=float(str(p.get("page_width", 0.0))),
                page_height=float(str(p.get("page_height", 0.0))),
                image_metrics=_coerce_metrics(p.get("image_metrics")),
            )
            for p in raw_pages
        ]

        sem = asyncio.Semaphore(self.ocr_concurrency)
        screen_sem = asyncio.Semaphore(max(1, self.judge.max_concurrency))
        total_pages = len(rendered)
        done_pages = 0

        async def _process_page(rp: _RenderedPage) -> TextBlock | None:
            nonlocal done_pages
            is_scanned = len(rp.native_text) < _MIN_NATIVE_PAGE_CHARS
            cached = await self.store.get_page_cache(rp.page_sha256)

            if not is_scanned and not rp.has_candidate_images:
                # Fast pure-text page: cache PNG path only, $0 LLM/System One
                await self.store.upsert_page_cache(
                    page_sha256=rp.page_sha256,
                    rel_path=rel_path,
                    page_num=rp.page_num,
                    png_rel_path=rp.png_rel_path,
                    ocr_markdown="",
                    is_scanned=False,
                    has_visual_content=False,
                )
                return TextBlock(
                    text=rp.native_text,
                    page_start=rp.page_num,
                    page_end=rp.page_num,
                    section_path=f"Trang {rp.page_num}",
                    page_image_rel_path=rp.png_rel_path,
                )

            if cached is not None and (cached["ocr_markdown"] or not cached["has_visual_content"]):
                ocr_md = str(cached["ocr_markdown"])
                has_vis = bool(cached["has_visual_content"])
            else:
                ocr_md = ""
                has_vis = False
                if is_scanned:
                    png_bytes = await asyncio.to_thread(Path(rp.png_abs_path).read_bytes)
                    vision_bytes, vision_mime = await asyncio.to_thread(
                        _prepare_vision_image, png_bytes
                    )
                    async with sem:
                        ocr_md = await self.llm.complete_with_image(
                            f"{OCR_PROMPT}\n\n[Document: {title} | Page {rp.page_num}]",
                            vision_bytes,
                            mime_type=vision_mime,
                        )
                    has_vis = bool(ocr_md)
                elif rp.has_candidate_images:
                    async with screen_sem:
                        screen = await self.judge.screen_image(
                            page_num=rp.page_num,
                            title=title,
                            native_text=rp.native_text,
                            image_metrics=rp.image_metrics,
                            page_size=(rp.page_width, rp.page_height),
                        )
                    if screen.should_extract:
                        png_bytes = await asyncio.to_thread(Path(rp.png_abs_path).read_bytes)
                        vision_bytes, vision_mime = await asyncio.to_thread(
                            _prepare_vision_image, png_bytes
                        )
                        async with sem:
                            vis_prompt = (
                                f"{VISUAL_EXTRACT_PROMPT}\n\n"
                                f"[Document: {title} | Page {rp.page_num}]"
                            )
                            ocr_md = await self.llm.complete_with_image(
                                vis_prompt,
                                vision_bytes,
                                mime_type=vision_mime,
                            )
                        has_vis = bool(ocr_md)

                await self.store.upsert_page_cache(
                    page_sha256=rp.page_sha256,
                    rel_path=rel_path,
                    page_num=rp.page_num,
                    png_rel_path=rp.png_rel_path,
                    ocr_markdown=ocr_md,
                    is_scanned=is_scanned,
                    has_visual_content=has_vis,
                )

            if is_scanned:
                combined = ocr_md.strip()
            elif ocr_md.strip():
                combined = (
                    f"{rp.native_text}\n\n"
                    f"[Nội dung biểu đồ/hình ảnh — Trang {rp.page_num}]\n{ocr_md.strip()}"
                )
            else:
                combined = rp.native_text

            if not combined:
                return None

            return TextBlock(
                text=combined,
                page_start=rp.page_num,
                page_end=rp.page_num,
                section_path=f"Trang {rp.page_num}",
                page_image_rel_path=rp.png_rel_path,
            )

        async def _tracked_process(rp: _RenderedPage) -> TextBlock | None:
            nonlocal done_pages
            try:
                return await _process_page(rp)
            finally:
                done_pages += 1
                if on_progress is not None:
                    with suppress(Exception):
                        on_progress(f"Đang OCR/xử lý trang {done_pages}/{total_pages} — {title}")

        processed = await asyncio.gather(*(_tracked_process(rp) for rp in rendered))
        blocks = [blk for blk in processed if blk is not None]
        if not blocks:
            return ExtractResult(
                blocks=[],
                track="track_b",
                status="skipped_empty",
                message="No readable or OCR content extracted from PDF",
            )
        return ExtractResult(blocks=blocks, track="track_b", status="indexed")
