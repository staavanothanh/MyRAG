"""Tests for VaultSync SHA-256 diffing and Track C extractors (.md, .txt, .docx, .pdf)."""

import io
from pathlib import Path

import docx
import pymupdf
import pytest
from loguru import logger

from myrag.db.store import LocalStore
from myrag.exceptions import ExternalServiceError
from myrag.ingest.vault_sync import LocalFolderConnector, VaultSync
from tests.fakes import FakeEmbeddingAdapter


def _make_native_pdf(path: Path, pages: list[str]) -> None:
    doc = pymupdf.open()
    for page_text in pages:
        page = doc.new_page()
        page.insert_text((72, 72), page_text)
    doc.save(str(path))
    doc.close()


def _make_docx(path: Path) -> None:
    d = docx.Document()
    d.add_heading("Section Alpha", level=1)
    d.add_paragraph("Retain audit logs for 365 days.")
    buf = io.BytesIO()
    d.save(buf)
    path.write_bytes(buf.getvalue())


@pytest.mark.asyncio
async def test_vault_sync_incremental_diff_and_track_c(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    (vault / "policies").mkdir(parents=True)
    (vault / "manuals").mkdir(parents=True)

    md_file = vault / "policies" / "security.md"
    md_file.write_text("# Security\nRotate keys every 90 days.\n", encoding="utf-8")

    pdf_file = vault / "manuals" / "guide.pdf"
    _make_native_pdf(pdf_file, ["Page one installation steps.", "Page two compliance rules."])

    docx_file = vault / "manuals" / "audit.docx"
    _make_docx(docx_file)

    blank_pdf = vault / "manuals" / "scanned.pdf"
    _make_native_pdf(blank_pdf, ["   "])

    store = LocalStore(tmp_path / "index" / "myrag.sqlite", embedding_dim=1024)
    await store.initialize()
    embedder = FakeEmbeddingAdapter()
    syncer = VaultSync(connector=LocalFolderConnector(vault), store=store, embedder=embedder)

    # First sync adds 3 indexed files + skips 1 scanned PDF as needs_ocr
    r1 = await syncer.sync()
    assert r1.added == 3
    assert r1.skipped == 1
    assert r1.errors == []

    tree = await store.get_vault_tree()
    assert tree["total_files"] == 4
    assert tree["total_chunks"] >= 4

    # An unreadable file is retried even when its bytes have not changed.
    embed_calls_before = len(embedder.calls)
    r2 = await syncer.sync()
    assert r2.added == 0
    assert r2.updated == 0
    assert r2.deleted == 0
    assert r2.unchanged == 3
    assert r2.skipped == 1
    assert len(embedder.calls) == embed_calls_before

    # Modify 1 file and delete 1 file -> incremental update & delete
    md_file.write_text("# Security\nRotate keys every 30 days.\n", encoding="utf-8")
    docx_file.unlink()
    r3 = await syncer.sync()
    assert r3.updated == 1
    assert r3.deleted == 1

    # Confirm user files inside vault were never altered by MyRAG
    assert "Rotate keys every 30 days." in md_file.read_text(encoding="utf-8")


@pytest.mark.asyncio
async def test_vault_sync_logs_per_file_errors_to_terminal_and_continues(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    (vault / "policies").mkdir(parents=True)

    (vault / "policies" / "valid.md").write_text(
        "# Valid\nKeep audit logs cleanly indexed.\n", encoding="utf-8"
    )
    _make_native_pdf(vault / "policies" / "broken.pdf", ["Some text that will fail Track B."])

    class FailingPDFTrack:
        async def extract(self, *, rel_path: str, title: str, raw: bytes) -> object:
            raise ExternalServiceError("System One HTTP 413: payload too large")

    store = LocalStore(tmp_path / "index" / "myrag.sqlite", embedding_dim=1024)
    await store.initialize()
    syncer = VaultSync(
        connector=LocalFolderConnector(vault),
        store=store,
        embedder=FakeEmbeddingAdapter(),
        pdf_track=FailingPDFTrack(),
    )

    captured: list[str] = []
    sink_id = logger.add(lambda msg: captured.append(str(msg)), level="ERROR")
    try:
        report = await syncer.sync()
    finally:
        logger.remove(sink_id)

    assert report.added == 1
    assert len(report.errors) == 1
    assert "broken.pdf" in report.errors[0]
    assert "HTTP 413" in report.errors[0]
    assert any("broken.pdf" in msg and "HTTP 413" in msg for msg in captured)
