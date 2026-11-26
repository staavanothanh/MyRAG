"""Slice 4.1 TDD tests for document tree builder, LocalStore storage, and VaultSync lifecycle."""

from pathlib import Path

import pymupdf
import pytest

from myrag.db.store import LocalStore
from myrag.ingest.doc_tree import build_document_tree, extract_pdf_outline
from myrag.ingest.vault_sync import LocalFolderConnector, VaultSync
from myrag.utils.chunking import TextBlock
from tests.fakes import FakeEmbeddingAdapter


def _make_pdf_with_toc(pages: list[str], toc: list[list[object]]) -> bytes:
    doc = pymupdf.open()
    for txt in pages:
        page = doc.new_page()
        page.insert_text((72, 72), txt)
    if toc:
        doc.set_toc(toc)
    raw = doc.tobytes()
    doc.close()
    return raw


@pytest.mark.asyncio
async def test_doc_tree_builders_and_store_roundtrip(tmp_path: Path) -> None:
    # 1. PDF outline builder
    pdf_bytes = _make_pdf_with_toc(
        [
            "Chapter 1 Overview of retention policy and audit logging.",
            "Section 1.1 Scope of regulated financial records.",
            "Chapter 2 Technical enforcement controls and timelines.",
            "Appendix A Reference thresholds table.",
        ],
        [
            [1, "Chapter 1 Overview", 1],
            [2, "Section 1.1 Scope", 2],
            [1, "Chapter 2 Controls", 3],
            [2, "Appendix A", 4],
        ],
    )
    outline = extract_pdf_outline(pdf_bytes)
    assert len(outline) == 4

    blocks = [
        TextBlock(text="Overview of retention policy.", page_start=1, page_end=1),
        TextBlock(text="Scope of regulated financial records.", page_start=2, page_end=2),
        TextBlock(text="Technical enforcement controls.", page_start=3, page_end=3),
        TextBlock(text="Reference thresholds table.", page_start=4, page_end=4),
    ]
    pdf_tree = build_document_tree(
        rel_path="policy/manual.pdf",
        title="manual.pdf",
        blocks=blocks,
        pdf_outline=outline,
    )
    assert pdf_tree is not None
    assert pdf_tree.source == "pdf_outline"
    assert pdf_tree.node_count == 4
    assert pdf_tree.max_depth == 2
    assert pdf_tree.nodes[0].page_start == 1
    assert pdf_tree.nodes[0].page_end == 2
    assert pdf_tree.nodes[0].children[0].title == "Section 1.1 Scope"

    # 2. Markdown headings builder (multilingual VN/EN, ignores fenced code comments)
    md_blocks = [
        TextBlock(
            text=(
                "# Chương 1 Quy định chung\nÁp dụng cho toàn bộ kho lưu trữ.\n"
                "```python\n# fake comment heading inside code fence\nx = 1\n```\n"
                "## Điều 1 Phạm vi\nKhông sửa file gốc trong Vault.\n"
                "# Chapter 2 Escalation\nMandatory human review within 24 hours."
            ),
            line_start=1,
            line_end=9,
        )
    ]
    md_tree = build_document_tree(
        rel_path="legal/guide.md",
        title="guide.md",
        blocks=md_blocks,
    )
    assert md_tree is not None
    assert md_tree.source == "markdown_headings"
    assert md_tree.node_count == 3
    assert md_tree.max_depth == 2
    flat = md_tree.flatten_nodes()
    assert flat[1][0] == "Chương 1 Quy định chung > Điều 1 Phạm vi"

    # 3. Page-window fallback for long headingless PDF (12 pages)
    long_blocks = [
        TextBlock(
            text=f"Body narrative for unindexed page {p}.",
            page_start=p,
            page_end=p,
        )
        for p in range(1, 13)
    ]
    win_tree = build_document_tree(rel_path="scan/long.pdf", title="long.pdf", blocks=long_blocks)
    assert win_tree is not None
    assert win_tree.source == "page_windows"
    assert len(win_tree.nodes) == 3  # Pages 1-5, 6-10, 11-12

    # 4. VaultSync persistence + cleanup + get_chunks_in_range
    vault_dir = tmp_path / "vault"
    index_dir = tmp_path / "index"
    (vault_dir / "docs").mkdir(parents=True, exist_ok=True)
    md_path = vault_dir / "docs" / "handbook.md"
    md_path.write_text(
        "# Intro\nGeneral context.\n\n## Rules\nSpecific retention is 730 days.\n",
        encoding="utf-8",
    )
    toc_pdf_path = vault_dir / "docs" / "toc.pdf"
    toc_pdf_path.write_bytes(pdf_bytes)

    store = LocalStore(index_dir / "myrag.sqlite", embedding_dim=1024)
    await store.initialize()
    syncer = VaultSync(
        connector=LocalFolderConnector(vault_dir),
        store=store,
        embedder=FakeEmbeddingAdapter(),
        index_dir=index_dir,
    )
    rep = await syncer.sync()
    assert rep.added == 2

    trees = await store.list_document_trees()
    assert len(trees) == 2
    pdf_entry = next(t for t in trees if t["rel_path"] == "docs/toc.pdf")
    fetched = await store.get_document_tree(pdf_entry["file_id"])
    assert fetched is not None
    assert fetched["node_count"] == 4
    assert (index_dir / fetched["tree_file_rel_path"]).exists()

    ch_range = await store.get_chunks_in_range(
        file_id=pdf_entry["file_id"], page_start=3, page_end=4
    )
    assert len(ch_range) >= 1
    assert any(c.page_start in {3, 4} for c in ch_range)

    # Delete file -> tree JSON and DB row cleaned up
    tree_rel = fetched["tree_file_rel_path"]
    toc_pdf_path.unlink()
    rep2 = await syncer.sync()
    assert rep2.deleted == 1
    assert not (index_dir / tree_rel).exists()
    assert await store.get_document_tree(pdf_entry["file_id"]) is None
