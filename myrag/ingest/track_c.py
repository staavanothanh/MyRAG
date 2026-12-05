"""Track C ingestion: Plain Text, Markdown, Native-Text PDF, and DOCX.

Domain-, language-, and template-agnostic extraction preserving page, section, and line spans.
"""

import io
import re
from dataclasses import dataclass
from pathlib import Path

import docx
import pymupdf

from myrag.utils.chunking import TextBlock

TRACK_C_EXTENSIONS = {".md", ".markdown", ".txt", ".pdf", ".docx"}
_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
_MIN_NATIVE_PDF_CHARS = 30


@dataclass(slots=True)
class ExtractResult:
    """Outcome of running Track C extraction on a single file."""

    blocks: list[TextBlock]
    track: str
    status: str  # "indexed" | "needs_ocr" | "skipped_empty" | "skipped_unsupported"
    message: str = ""


def _decode_text_bytes(raw: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "cp1252"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _extract_markdown_or_text(raw: bytes) -> ExtractResult:
    text = _decode_text_bytes(raw)
    lines = text.splitlines()
    if not any(line.strip() for line in lines):
        return ExtractResult(
            blocks=[], track="track_c", status="skipped_empty", message="Empty text file"
        )

    headings_stack: list[tuple[int, str]] = []
    blocks: list[TextBlock] = []
    cur_lines: list[str] = []
    cur_start = 1
    cur_section = ""

    def flush(end_line: int) -> None:
        body = "\n".join(cur_lines).strip()
        if body:
            blocks.append(
                TextBlock(
                    text=body,
                    section_path=cur_section,
                    line_start=cur_start,
                    line_end=end_line,
                )
            )
        cur_lines.clear()

    for idx, line in enumerate(lines, 1):
        match = _HEADING_RE.match(line)
        if match:
            if cur_lines:
                flush(idx - 1)
            level = len(match.group(1))
            heading = match.group(2).strip()
            headings_stack = [(lvl, h) for lvl, h in headings_stack if lvl < level]
            headings_stack.append((level, heading))
            cur_section = " > ".join(h for _, h in headings_stack)
            cur_start = idx
            cur_lines.append(line)
        else:
            if not cur_lines:
                cur_start = idx
            cur_lines.append(line)

    if cur_lines:
        flush(len(lines))

    return ExtractResult(blocks=blocks, track="track_c", status="indexed")


def _extract_native_pdf(raw: bytes) -> ExtractResult:
    doc = pymupdf.open(stream=raw, filetype="pdf")
    try:
        blocks: list[TextBlock] = []
        total_chars = 0
        for page_idx in range(doc.page_count):
            page_num = page_idx + 1
            page = doc.load_page(page_idx)
            page_text = str(page.get_text("text") or "").strip()
            total_chars += len(page_text)
            if page_text:
                blocks.append(
                    TextBlock(
                        text=page_text,
                        page_start=page_num,
                        page_end=page_num,
                        section_path=f"Trang {page_num}",
                    )
                )
        if total_chars < _MIN_NATIVE_PDF_CHARS:
            return ExtractResult(
                blocks=[],
                track="track_c",
                status="needs_ocr",
                message=(
                    "Scanned/image PDF detected — Vision OCR (Track A) will be enabled in Phase 2"
                ),
            )
        return ExtractResult(blocks=blocks, track="track_c", status="indexed")
    finally:
        doc.close()


def _extract_docx(raw: bytes) -> ExtractResult:
    document = docx.Document(io.BytesIO(raw))
    blocks: list[TextBlock] = []
    current_section = ""
    section_lines: list[str] = []

    def flush() -> None:
        body = "\n".join(section_lines).strip()
        if body:
            blocks.append(TextBlock(text=body, section_path=current_section))
        section_lines.clear()

    for para in document.paragraphs:
        txt = para.text.strip()
        if not txt:
            continue
        style_name = (para.style.name or "").lower() if para.style else ""
        if style_name.startswith("heading"):
            flush()
            current_section = txt
            level = 2
            for part in style_name.split():
                if part.isdigit():
                    level = max(1, min(4, int(part)))
                    break
            section_lines.append(f"{'#' * level} {txt}")
        else:
            section_lines.append(txt)

    for table in document.tables:
        rows_txt: list[str] = []
        col_count = 0
        for row in table.rows:
            cells = [
                cell.text.strip().replace("\n", " ").replace("|", "\\|")
                for cell in row.cells
            ]
            if any(cells):
                col_count = max(col_count, len(cells))
                rows_txt.append("| " + " | ".join(cells) + " |")
        if rows_txt:
            if len(rows_txt) >= 1 and col_count >= 1:
                sep = "| " + " | ".join("---" for _ in range(col_count)) + " |"
                rows_txt.insert(1, sep)
            section_lines.append("\n".join(rows_txt))

    flush()
    if not blocks:
        return ExtractResult(
            blocks=[], track="track_c", status="skipped_empty", message="Empty DOCX document"
        )
    return ExtractResult(blocks=blocks, track="track_c", status="indexed")


def extract_track_c(file_ext: str, raw: bytes) -> ExtractResult:
    """Extract normalized `TextBlock`s for Track C file extensions."""
    ext = file_ext.lower()
    if ext not in TRACK_C_EXTENSIONS:
        return ExtractResult(
            blocks=[],
            track="unsupported",
            status="skipped_unsupported",
            message=f"Unsupported extension '{ext}' in Phase 1 Track C",
        )
    if ext in {".md", ".markdown", ".txt"}:
        return _extract_markdown_or_text(raw)
    if ext == ".pdf":
        return _extract_native_pdf(raw)
    if ext == ".docx":
        return _extract_docx(raw)
    return ExtractResult(
        blocks=[],
        track="unsupported",
        status="skipped_unsupported",
        message=f"Unhandled extension {ext}",
    )


def describe_file_extension(path: Path) -> str:
    """Return normalized lowercase extension including leading dot."""
    return path.suffix.lower()
