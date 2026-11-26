"""Domain-agnostic hierarchical document tree builder ($0 deterministic outline/heading parser).

Extracts structural section trees from PDF outlines, Markdown ATX headings, or page windows
without any hard-coded business domains or language templates (ADR-05).
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pymupdf

from myrag.utils.chunking import TextBlock

_HEADING_RE = re.compile(r"^\s*(#{1,4})\s+(.+?)\s*#*\s*$")
_MAX_SUMMARY_CHARS = 220


@dataclass(slots=True)
class DocumentTreeNode:
    """Single node inside a hierarchical document navigation tree."""

    node_id: str
    title: str
    level: int
    page_start: int | None = None
    page_end: int | None = None
    line_start: int | None = None
    line_end: int | None = None
    summary: str = ""
    children: list[DocumentTreeNode] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "node_id": self.node_id,
            "title": self.title,
            "level": self.level,
            "page_start": self.page_start,
            "page_end": self.page_end,
            "line_start": self.line_start,
            "line_end": self.line_end,
            "summary": self.summary,
            "children": [c.to_dict() for c in self.children],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DocumentTreeNode:
        return cls(
            node_id=str(data.get("node_id", "")),
            title=str(data.get("title", "")),
            level=int(data.get("level", 1)),
            page_start=data.get("page_start"),
            page_end=data.get("page_end"),
            line_start=data.get("line_start"),
            line_end=data.get("line_end"),
            summary=str(data.get("summary", "")),
            children=[
                cls.from_dict(c) for c in (data.get("children") or []) if isinstance(c, dict)
            ],
        )


@dataclass(slots=True)
class DocumentTree:
    """Hierarchical section/page tree attached to an indexed document."""

    rel_path: str
    title: str
    source: str  # "pdf_outline" | "markdown_headings" | "page_windows"
    node_count: int
    max_depth: int
    nodes: list[DocumentTreeNode] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "rel_path": self.rel_path,
            "title": self.title,
            "source": self.source,
            "node_count": self.node_count,
            "max_depth": self.max_depth,
            "nodes": [n.to_dict() for n in self.nodes],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DocumentTree:
        nodes = [
            DocumentTreeNode.from_dict(n) for n in (data.get("nodes") or []) if isinstance(n, dict)
        ]
        node_count, max_depth = _count_nodes_and_depth(nodes)
        return cls(
            rel_path=str(data.get("rel_path", "")),
            title=str(data.get("title", "")),
            source=str(data.get("source", "markdown_headings")),
            node_count=int(data.get("node_count", node_count)),
            max_depth=int(data.get("max_depth", max_depth)),
            nodes=nodes,
        )

    def flatten_nodes(self) -> list[tuple[str, DocumentTreeNode]]:
        """Return `(breadcrumb_path, node)` pairs across all tree levels in pre-order."""
        out: list[tuple[str, DocumentTreeNode]] = []

        def _walk(node: DocumentTreeNode, prefix: str) -> None:
            path = f"{prefix} > {node.title}" if prefix else node.title
            out.append((path, node))
            for child in node.children:
                _walk(child, path)

        for root in self.nodes:
            _walk(root, "")
        return out


def _count_nodes_and_depth(nodes: list[DocumentTreeNode], depth: int = 1) -> tuple[int, int]:
    if not nodes:
        return 0, 0
    total = 0
    best_depth = depth
    for node in nodes:
        total += 1
        if node.children:
            sub_cnt, sub_depth = _count_nodes_and_depth(node.children, depth + 1)
            total += sub_cnt
            best_depth = max(best_depth, sub_depth)
    return total, best_depth


def _clean_snippet(text: str, limit: int = _MAX_SUMMARY_CHARS) -> str:
    compact = re.sub(r"\s+", " ", text).strip()
    if len(compact) <= limit:
        return compact
    return compact[: limit - 1].rstrip() + "…"


def extract_pdf_outline(raw: bytes) -> list[tuple[int, str, int]]:
    """Extract PDF bookmarks/TOC as sanitized `(level, title, 1-based page)` tuples."""
    if not raw:
        return []
    doc = pymupdf.open(stream=raw, filetype="pdf")
    try:
        page_count = max(1, int(doc.page_count))
        toc = doc.get_toc(simple=True)
        out: list[tuple[int, str, int]] = []
        for entry in toc:
            if not isinstance(entry, (list, tuple)) or len(entry) < 3:
                continue
            level = max(1, min(6, int(entry[0] or 1)))
            heading = str(entry[1] or "").strip()
            if not heading:
                continue
            page_num = max(1, min(page_count, int(entry[2] or 1)))
            out.append((level, heading, page_num))
        return out
    except Exception:
        return []
    finally:
        doc.close()


def _summarize_pages(blocks: list[TextBlock], page_start: int, page_end: int) -> str:
    snippets: list[str] = []
    for blk in blocks:
        ps = blk.page_start if blk.page_start is not None else 1
        pe = blk.page_end if blk.page_end is not None else ps
        if pe >= page_start and ps <= page_end and blk.text.strip():
            snippets.append(blk.text.strip())
            if sum(len(s) for s in snippets) >= _MAX_SUMMARY_CHARS:
                break
    return _clean_snippet(" ".join(snippets))


def _insert_node_by_level(
    roots: list[DocumentTreeNode],
    stack: list[tuple[int, DocumentTreeNode]],
    node: DocumentTreeNode,
) -> None:
    while stack and stack[-1][0] >= node.level:
        stack.pop()
    if stack:
        stack[-1][1].children.append(node)
    else:
        roots.append(node)
    stack.append((node.level, node))


def _build_from_pdf_outline(
    *,
    rel_path: str,
    title: str,
    blocks: list[TextBlock],
    pdf_outline: list[tuple[int, str, int]],
) -> DocumentTree:
    max_page = max((blk.page_end or blk.page_start or 1 for blk in blocks), default=1)
    max_page = max(max_page, max((p for _, _, p in pdf_outline), default=1))

    flat_nodes: list[DocumentTreeNode] = []
    roots: list[DocumentTreeNode] = []
    stack: list[tuple[int, DocumentTreeNode]] = []

    for idx, (level, heading, page_start) in enumerate(pdf_outline, start=1):
        # End page runs up to next item at same or higher level (or inclusive page_start)
        page_end = max_page
        for next_lvl, _, next_page in pdf_outline[idx:]:
            if next_lvl <= level:
                page_end = max(page_start, next_page - 1 if next_page > page_start else page_start)
                break
        node = DocumentTreeNode(
            node_id=f"n{idx:03d}",
            title=heading,
            level=level,
            page_start=page_start,
            page_end=page_end,
            summary=_summarize_pages(blocks, page_start, page_end),
        )
        flat_nodes.append(node)
        _insert_node_by_level(roots, stack, node)

    node_count, max_depth = _count_nodes_and_depth(roots)
    return DocumentTree(
        rel_path=rel_path,
        title=title,
        source="pdf_outline",
        node_count=node_count,
        max_depth=max_depth,
        nodes=roots,
    )


def _build_from_markdown_headings(
    *,
    rel_path: str,
    title: str,
    blocks: list[TextBlock],
) -> DocumentTree | None:
    entries: list[dict[str, Any]] = []
    current_body: list[str] = []

    def _flush_body() -> None:
        if entries and current_body:
            entries[-1]["summary"] = _clean_snippet(" ".join(current_body))
        current_body.clear()

    running_line = 1
    in_fence = False
    for blk in blocks:
        lines = blk.text.splitlines()
        blk_line_start = blk.line_start if blk.line_start is not None else running_line
        for offset, line in enumerate(lines):
            stripped_fence = line.strip()
            if stripped_fence.startswith("```") or stripped_fence.startswith("~~~"):
                in_fence = not in_fence
                continue
            m = None if in_fence else _HEADING_RE.match(line)
            if m:
                _flush_body()
                level = len(m.group(1))
                heading = m.group(2).strip()
                if heading:
                    entries.append(
                        {
                            "level": level,
                            "title": heading,
                            "page_start": blk.page_start,
                            "page_end": blk.page_end or blk.page_start,
                            "line_start": blk_line_start + offset,
                            "line_end": blk.line_end or (blk_line_start + offset),
                            "summary": "",
                        }
                    )
            else:
                stripped = line.strip()
                if stripped and entries:
                    current_body.append(stripped)
        if entries and blk.page_end is not None:
            entries[-1]["page_end"] = max(
                int(entries[-1]["page_end"] or blk.page_end), blk.page_end
            )
        if entries and blk.line_end is not None:
            entries[-1]["line_end"] = max(
                int(entries[-1]["line_end"] or blk.line_end), blk.line_end
            )
        running_line = (
            (blk.line_end + 1) if blk.line_end is not None else (running_line + len(lines))
        )

    _flush_body()
    if not entries:
        return None

    roots: list[DocumentTreeNode] = []
    stack: list[tuple[int, DocumentTreeNode]] = []
    nodes: list[DocumentTreeNode] = []
    for idx, ent in enumerate(entries, start=1):
        # Refine line_end up to line before next heading at same/higher level if present
        line_end = ent["line_end"]
        for nxt in entries[idx:]:
            if nxt["level"] <= ent["level"] and nxt["line_start"] is not None:
                line_end = max(int(ent["line_start"] or 1), int(nxt["line_start"]) - 1)
                break
        node = DocumentTreeNode(
            node_id=f"n{idx:03d}",
            title=str(ent["title"]),
            level=int(ent["level"]),
            page_start=ent["page_start"],
            page_end=ent["page_end"],
            line_start=ent["line_start"],
            line_end=line_end,
            summary=str(ent["summary"]),
        )
        nodes.append(node)
        _insert_node_by_level(roots, stack, node)

    node_count, max_depth = _count_nodes_and_depth(roots)
    return DocumentTree(
        rel_path=rel_path,
        title=title,
        source="markdown_headings",
        node_count=node_count,
        max_depth=max_depth,
        nodes=roots,
    )


def _build_page_windows(
    *,
    rel_path: str,
    title: str,
    blocks: list[TextBlock],
    window_pages: int = 5,
) -> DocumentTree | None:
    pages = sorted({blk.page_start for blk in blocks if blk.page_start is not None})
    if len(pages) < 6:
        return None

    step = max(2, window_pages)
    first_page, last_page = pages[0], pages[-1]
    roots: list[DocumentTreeNode] = []
    idx = 1
    cur = first_page
    while cur <= last_page:
        end_p = min(last_page, cur + step - 1)
        summary = _summarize_pages(blocks, cur, end_p)
        roots.append(
            DocumentTreeNode(
                node_id=f"w{idx:03d}",
                title=f"Pages {cur}-{end_p}" if cur != end_p else f"Page {cur}",
                level=1,
                page_start=cur,
                page_end=end_p,
                summary=summary,
            )
        )
        idx += 1
        cur = end_p + 1

    node_count, max_depth = _count_nodes_and_depth(roots)
    return DocumentTree(
        rel_path=rel_path,
        title=title,
        source="page_windows",
        node_count=node_count,
        max_depth=max_depth,
        nodes=roots,
    )


def build_document_tree(
    *,
    rel_path: str,
    title: str,
    blocks: list[TextBlock],
    pdf_outline: list[tuple[int, str, int]] | None = None,
    window_pages: int = 5,
) -> DocumentTree | None:
    """Build a structural tree from PDF outline, Markdown headings, or page windows."""
    if not blocks:
        return None
    if pdf_outline:
        return _build_from_pdf_outline(
            rel_path=rel_path, title=title, blocks=blocks, pdf_outline=pdf_outline
        )
    md_tree = _build_from_markdown_headings(rel_path=rel_path, title=title, blocks=blocks)
    if md_tree is not None and md_tree.node_count >= 2:
        return md_tree
    return _build_page_windows(
        rel_path=rel_path, title=title, blocks=blocks, window_pages=window_pages
    )


def _tree_rel_path(rel_path: str) -> str:
    digest = hashlib.sha256(rel_path.encode("utf-8")).hexdigest()[:12]
    return f"trees/{digest}.json"


def write_tree_json(index_dir: Path, rel_path: str, tree: DocumentTree) -> str:
    """Persist serialized tree JSON inside `{index_dir}/trees/` (never touching Vault)."""
    rel = _tree_rel_path(rel_path)
    target = index_dir / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(tree.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    return rel


def delete_tree_json(index_dir: Path | None, rel_path: str) -> None:
    """Remove cached tree JSON file when a vault document is removed."""
    if index_dir is None:
        return
    target = index_dir / _tree_rel_path(rel_path)
    if target.exists():
        target.unlink()
