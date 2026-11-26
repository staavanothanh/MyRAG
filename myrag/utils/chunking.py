"""Token-aware chunking preserving page numbers, line numbers, and section breadcrumbs."""

from dataclasses import dataclass

import tiktoken

_ENCODING = tiktoken.get_encoding("cl100k_base")


def count_tokens(text: str) -> int:
    """Count BPE tokens accurately with cl100k_base."""
    if not text:
        return 0
    return len(_ENCODING.encode(text, disallowed_special=()))


@dataclass(slots=True)
class TextBlock:
    """Logical document segment (e.g. PDF page, Markdown section, or line range)."""

    text: str
    page_start: int | None = None
    page_end: int | None = None
    section_path: str = ""
    line_start: int | None = None
    line_end: int | None = None
    page_image_rel_path: str = ""


@dataclass(slots=True)
class ChunkSpec:
    """Index-ready chunk with complete provenance metadata."""

    chunk_index: int
    content: str
    token_count: int
    page_start: int | None
    page_end: int | None
    section_path: str
    line_start: int | None
    line_end: int | None
    page_image_rel_path: str = ""


def _split_oversized_text(text: str, max_tokens: int, overlap_tokens: int) -> list[str]:
    """Split a single block exceeding `max_tokens` along paragraph/line boundaries or tokens."""
    paragraphs = [p for p in text.split("\n\n") if p.strip()]
    if len(paragraphs) > 1:
        parts: list[str] = []
        buf: list[str] = []
        buf_tok = 0
        for para in paragraphs:
            ptok = count_tokens(para)
            if ptok > max_tokens:
                if buf:
                    parts.append("\n\n".join(buf))
                    buf, buf_tok = [], 0
                parts.extend(_split_by_tokens(para, max_tokens, overlap_tokens))
                continue
            if buf and buf_tok + ptok > max_tokens:
                parts.append("\n\n".join(buf))
                overlap_tail = (
                    buf[-1]
                    if overlap_tokens > 0 and count_tokens(buf[-1]) <= overlap_tokens
                    else ""
                )
                buf = [overlap_tail, para] if overlap_tail else [para]
                buf_tok = count_tokens("\n\n".join(buf))
            else:
                buf.append(para)
                buf_tok += ptok
        if buf:
            parts.append("\n\n".join(buf))
        return parts
    return _split_by_tokens(text, max_tokens, overlap_tokens)


def _split_by_tokens(text: str, max_tokens: int, overlap_tokens: int) -> list[str]:
    """Fallback token-window splitter for dense unbroken blocks."""
    tokens = _ENCODING.encode(text, disallowed_special=())
    if len(tokens) <= max_tokens:
        return [text]
    step = max(1, max_tokens - max(0, min(overlap_tokens, max_tokens // 2)))
    out: list[str] = []
    for start in range(0, len(tokens), step):
        window = tokens[start : start + max_tokens]
        decoded = _ENCODING.decode(window).strip()
        if decoded:
            out.append(decoded)
        if start + max_tokens >= len(tokens):
            break
    return out


def chunk_blocks(
    blocks: list[TextBlock],
    *,
    chunk_size: int = 900,
    chunk_overlap: int = 120,
) -> list[ChunkSpec]:
    """Pack or split `TextBlock` items into citation-ready `ChunkSpec` slices."""
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")

    chunks: list[ChunkSpec] = []
    acc_texts: list[str] = []
    acc_tokens = 0
    acc_page_start: int | None = None
    acc_page_end: int | None = None
    acc_line_start: int | None = None
    acc_line_end: int | None = None
    acc_section = ""
    acc_page_image = ""

    def flush() -> None:
        nonlocal \
            acc_texts, \
            acc_tokens, \
            acc_page_start, \
            acc_page_end, \
            acc_line_start, \
            acc_line_end, \
            acc_section, \
            acc_page_image
        if not acc_texts:
            return
        body = "\n\n".join(acc_texts).strip()
        if body:
            chunks.append(
                ChunkSpec(
                    chunk_index=len(chunks),
                    content=body,
                    token_count=count_tokens(body),
                    page_start=acc_page_start,
                    page_end=acc_page_end,
                    section_path=acc_section,
                    line_start=acc_line_start,
                    line_end=acc_line_end,
                    page_image_rel_path=acc_page_image,
                )
            )
        acc_texts = []
        acc_tokens = 0
        acc_page_start = None
        acc_page_end = None
        acc_line_start = None
        acc_line_end = None
        acc_section = ""
        acc_page_image = ""

    for block in blocks:
        clean = block.text.strip()
        if not clean:
            continue
        btok = count_tokens(clean)
        if btok > chunk_size:
            flush()
            for part in _split_oversized_text(clean, chunk_size, chunk_overlap):
                chunks.append(
                    ChunkSpec(
                        chunk_index=len(chunks),
                        content=part,
                        token_count=count_tokens(part),
                        page_start=block.page_start,
                        page_end=block.page_end,
                        section_path=block.section_path,
                        line_start=block.line_start,
                        line_end=block.line_end,
                        page_image_rel_path=block.page_image_rel_path,
                    )
                )
            continue

        # Keep distinct PDF pages separate so `[File | Trang X]` citations remain page-exact
        should_flush = bool(acc_texts) and (
            acc_tokens + btok > chunk_size
            or (
                block.page_start is not None
                and acc_page_end is not None
                and block.page_start != acc_page_end
            )
        )
        if should_flush:
            flush()

        if not acc_texts:
            acc_page_start = block.page_start
            acc_line_start = block.line_start
            acc_section = block.section_path
            acc_page_image = block.page_image_rel_path
        elif block.section_path and not acc_section:
            acc_section = block.section_path
        if block.page_image_rel_path and not acc_page_image:
            acc_page_image = block.page_image_rel_path

        if block.page_end is not None:
            acc_page_end = block.page_end
        elif block.page_start is not None:
            acc_page_end = block.page_start

        if block.line_end is not None:
            acc_line_end = block.line_end
        elif block.line_start is not None:
            acc_line_end = block.line_start

        acc_texts.append(clean)
        acc_tokens += btok

    flush()
    return chunks
