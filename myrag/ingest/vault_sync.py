"""Deep module for read-only Local Vault scanning and incremental SHA-256 index sync."""

import asyncio
import hashlib
import inspect
import os
import threading
import time
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from loguru import logger

from myrag.ai.embeddings import EmbeddingAdapter
from myrag.db.store import LocalStore
from myrag.db.tabular_store import TabularStore
from myrag.exceptions import format_user_error
from myrag.ingest.doc_tree import (
    build_document_tree,
    delete_tree_json,
    extract_pdf_outline,
    write_tree_json,
)
from myrag.ingest.track_a_tabular import TRACK_A_EXTENSIONS, extract_track_a
from myrag.ingest.track_c import extract_track_c
from myrag.ingest.writer_lock import run_index_writer
from myrag.utils.chunking import ChunkSpec, chunk_blocks

ProgressCallback = Callable[[str, str, int, int, str], None]


class PDFTrackAdapter(Protocol):
    """Seam for Phase 2 Track B Vision PDF extraction."""

    async def extract(self, *, rel_path: str, title: str, raw: bytes) -> Any:
        """Extract `TextBlock` list for a PDF file."""
        ...


@dataclass(slots=True)
class ScannedFile:
    """Read-only snapshot of one file inside the source connector."""

    rel_path: str
    collection: str
    title: str
    file_ext: str
    sha256: str
    size_bytes: int
    mtime_ns: int


@dataclass(slots=True)
class ScanDiagnostics:
    """Completeness and safety facts for a read-only source scan."""

    complete: bool = True
    root_exists: bool = True
    errors: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)


@dataclass(slots=True)
class SyncReport:
    """Summary returned after syncing vault files with SQLite indices."""

    added: int = 0
    updated: int = 0
    deleted: int = 0
    unchanged: int = 0
    skipped: int = 0
    errors: list[str] = field(default_factory=list)
    duration_ms: float = 0.0
    scan_complete: bool = True
    scan_errors: list[str] = field(default_factory=list)
    scan_skipped: list[str] = field(default_factory=list)


class SourceConnector(Protocol):
    """Seam allowing future read-only connectors (e.g. Google Drive) alongside local folder."""

    def scan(self) -> list[ScannedFile]:
        """Return metadata and SHA-256 digests for all discoverable vault files."""
        ...

    def scan_snapshot(self) -> tuple[list[ScannedFile], ScanDiagnostics]:
        """Return the scan and its diagnostics from the same operation."""
        ...

    def read_bytes(self, rel_path: str) -> bytes:
        """Read raw bytes of a vault file without mutating it."""
        ...


class LocalFolderConnector:
    """Read-only connector over a local directory tree (`MYRAG_VAULT_DIR`)."""

    def __init__(self, vault_dir: Path) -> None:
        self.vault_dir = vault_dir
        self._last_scan = ScanDiagnostics()
        self._scan_lock = threading.Lock()

    def scan_snapshot(self) -> tuple[list[ScannedFile], ScanDiagnostics]:
        with self._scan_lock:
            files = self.scan()
            return files, self._last_scan

    def scan(self) -> list[ScannedFile]:
        discovered: list[ScannedFile] = []
        root_resolved = self.vault_dir.resolve()
        if not self.vault_dir.exists() or not self.vault_dir.is_dir():
            self._last_scan = ScanDiagnostics(
                complete=False,
                root_exists=False,
                errors=["Vault root does not exist or is not a directory"],
            )
            return discovered

        try:
            root_stat = self.vault_dir.stat()
        except OSError:
            self._last_scan = ScanDiagnostics(
                complete=False, root_exists=False, errors=["Không thể xác định thư mục Vault"]
            )
            return discovered

        errors: list[str] = []
        skipped: list[str] = []

        def on_error(exc: OSError) -> None:
            errors.append(f"Không thể đọc một phần thư mục: {exc.filename or ''}")

        for root, dirs, files in os.walk(self.vault_dir, followlinks=False, onerror=on_error):
            linked_dirs = [d for d in dirs if (Path(root) / d).is_symlink()]
            if linked_dirs:
                errors.append("Không thể kiểm tra thư mục liên kết an toàn")
            dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in linked_dirs)
            for fname in sorted(files):
                if fname.startswith(".") or fname.startswith("~$"):
                    continue
                fpath = Path(root) / fname
                try:
                    resolved = fpath.resolve()
                    if not resolved.is_relative_to(root_resolved):
                        errors.append("Có liên kết nằm ngoài thư mục tài liệu")
                        continue
                    if not fpath.is_file():
                        continue
                    rel = fpath.relative_to(self.vault_dir).as_posix()
                    parts = rel.split("/")
                    collection = parts[0] if len(parts) > 1 else "root"
                    stat = resolved.stat()
                    digest = hashlib.sha256(resolved.read_bytes()).hexdigest()
                    discovered.append(
                        ScannedFile(
                            rel_path=rel,
                            collection=collection,
                            title=resolved.name,
                            file_ext=resolved.suffix.lower(),
                            sha256=digest,
                            size_bytes=stat.st_size,
                            mtime_ns=stat.st_mtime_ns,
                        )
                    )
                except (OSError, ValueError) as exc:
                    errors.append(f"Không thể đọc {fpath.name} ({type(exc).__name__})")
        try:
            final_root_stat = self.vault_dir.stat()
            if self.vault_dir.resolve() != root_resolved or (
                root_stat.st_dev,
                root_stat.st_ino,
            ) != (final_root_stat.st_dev, final_root_stat.st_ino):
                errors.append("Thư mục Vault đã thay đổi trong khi quét")
        except OSError:
            errors.append("Không thể xác định thư mục Vault sau khi quét")
        self._last_scan = ScanDiagnostics(
            complete=not errors,
            root_exists=True,
            errors=errors,
            skipped=skipped,
        )
        return discovered

    def scan_diagnostics(self) -> ScanDiagnostics:
        return self._last_scan

    def read_bytes(self, rel_path: str) -> bytes:
        target = (self.vault_dir / rel_path).resolve()
        root_resolved = self.vault_dir.resolve()
        if not target.is_relative_to(root_resolved):
            raise ValueError(f"Unsafe vault relative path: {rel_path}")
        return target.read_bytes()


def _format_embed_header(title: str, chunk: ChunkSpec) -> str:
    if chunk.page_start is not None:
        loc = f"Trang {chunk.page_start}"
    elif chunk.line_start is not None:
        loc = f"Dòng {chunk.line_start}"
    elif chunk.section_path:
        loc = chunk.section_path
    else:
        loc = "Chunk"
    return f"{title} ({loc}):\n{chunk.content[:4000]}"


class VaultSync:
    """Incrementally synchronizes `SourceConnector` files into `LocalStore`."""

    def __init__(
        self,
        *,
        connector: SourceConnector,
        store: LocalStore,
        embedder: EmbeddingAdapter,
        tabular_store: TabularStore | None = None,
        pdf_track: PDFTrackAdapter | None = None,
        index_dir: Path | None = None,
        chunk_size: int = 900,
        chunk_overlap: int = 120,
    ) -> None:
        self.connector = connector
        self.store = store
        self.embedder = embedder
        self.tabular_store = tabular_store
        self.pdf_track = pdf_track
        self.index_dir = index_dir
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap

    async def _cleanup_old_tabular_tables(self, rel_path: str) -> None:
        if self.tabular_store is None:
            return
        old_tables = await self.store.get_tabular_table_names_for_file(rel_path)
        if old_tables:
            await self.tabular_store.drop_tables(old_tables)

    async def sync(self, *, on_progress: ProgressCallback | None = None) -> SyncReport:
        return await run_index_writer(
            self.store.db_path.parent.resolve(),
            lambda: self._sync_locked(on_progress=on_progress),
        )

    async def _sync_locked(self, *, on_progress: ProgressCallback | None = None) -> SyncReport:
        t0 = time.perf_counter()
        report = SyncReport()
        if on_progress is not None:
            with suppress(Exception):
                on_progress("scanning", "", 0, 0, "Đang quét thư mục Vault...")
        scanned, scan_diag = await asyncio.to_thread(self.connector.scan_snapshot)
        if not scan_diag.complete or not scan_diag.root_exists:
            report.scan_complete = False
            report.scan_errors = list(scan_diag.errors)
            report.scan_skipped = list(scan_diag.skipped)
            report.errors.extend(scan_diag.errors)
            report.errors.extend(scan_diag.skipped)
            report.duration_ms = (time.perf_counter() - t0) * 1000.0
            if on_progress is not None:
                with suppress(Exception):
                    on_progress(
                        "failed",
                        "",
                        0,
                        0,
                        "Không thể kiểm tra đầy đủ thư mục Vault; dữ liệu cũ được giữ nguyên.",
                    )
            return report

        existing_rows = await self.store.list_vault_files()
        existing_by_path = {row["rel_path"]: row for row in existing_rows}
        scanned_paths = {sf.rel_path for sf in scanned}

        for old_path in existing_by_path:
            if old_path not in scanned_paths:
                await self._cleanup_old_tabular_tables(old_path)
                await asyncio.to_thread(delete_tree_json, self.index_dir, old_path)
                await self.store.delete_vault_file(old_path)
                report.deleted += 1

        total_files = len(scanned)
        for idx, sf in enumerate(scanned, start=1):
            prev = existing_by_path.get(sf.rel_path)
            if prev is not None and prev["sha256"] == sf.sha256 and prev["status"] == "indexed":
                report.unchanged += 1
                continue

            if on_progress is not None:
                with suppress(Exception):
                    on_progress(
                        "indexing",
                        sf.rel_path,
                        idx - 1,
                        total_files,
                        f"Đang xử lý ({idx}/{total_files}): {sf.title}",
                    )

            is_update = prev is not None
            try:
                raw = await asyncio.to_thread(self.connector.read_bytes, sf.rel_path)
                if hashlib.sha256(raw).hexdigest() != sf.sha256:
                    raise ValueError("Tài liệu đã thay đổi trong khi cập nhật")

                if sf.file_ext in TRACK_A_EXTENSIONS and self.tabular_store is not None:
                    await self._cleanup_old_tabular_tables(sf.rel_path)
                    tab_res = await extract_track_a(
                        rel_path=sf.rel_path,
                        title=sf.title,
                        file_ext=sf.file_ext,
                        raw=raw,
                        index_dir=self.index_dir,
                    )
                    if tab_res.status != "indexed":
                        await self.store.upsert_vault_file_with_chunks(
                            rel_path=sf.rel_path,
                            collection=sf.collection,
                            title=sf.title,
                            file_ext=sf.file_ext,
                            sha256=sf.sha256,
                            size_bytes=sf.size_bytes,
                            mtime_ns=sf.mtime_ns,
                            track="track_a",
                            status=tab_res.status,
                            status_message=tab_res.message,
                            chunks=[],
                            embeddings=[],
                        )
                        report.skipped += 1
                        continue

                    for sheet in tab_res.sheets:
                        await self.tabular_store.load_sheet_from_rows(
                            sheet.table_name, sheet.sql_columns, sheet.rows
                        )
                    chunks = await asyncio.to_thread(
                        chunk_blocks,
                        tab_res.summary_blocks,
                        chunk_size=self.chunk_size,
                        chunk_overlap=self.chunk_overlap,
                    )
                    embed_inputs = [_format_embed_header(sf.title, c) for c in chunks]
                    embeddings = await self.embedder.embed(embed_inputs) if embed_inputs else []
                    file_id = await self.store.upsert_vault_file_with_chunks(
                        rel_path=sf.rel_path,
                        collection=sf.collection,
                        title=sf.title,
                        file_ext=sf.file_ext,
                        sha256=sf.sha256,
                        size_bytes=sf.size_bytes,
                        mtime_ns=sf.mtime_ns,
                        track="track_a",
                        status="indexed",
                        status_message="",
                        chunks=chunks,
                        embeddings=embeddings,
                    )
                    await self.store.replace_tabular_catalog_for_file(
                        file_id=file_id,
                        rel_path=sf.rel_path,
                        collection=sf.collection,
                        title=sf.title,
                        sheets=[
                            {
                                "sheet_name": sh.sheet_name,
                                "table_name": sh.table_name,
                                "row_count": sh.row_count,
                                "data_start_row": sh.data_start_row,
                                "banner": sh.banner,
                                "columns": sh.columns,
                                "sample_rows": sh.sample_rows,
                            }
                            for sh in tab_res.sheets
                        ],
                    )
                    if is_update:
                        report.updated += 1
                    else:
                        report.added += 1
                    continue

                if sf.file_ext == ".pdf" and self.pdf_track is not None:
                    pdf_sig = inspect.signature(self.pdf_track.extract)
                    if "on_progress" in pdf_sig.parameters and on_progress is not None:

                        def _pdf_progress(
                            msg: str,
                            _rel: str = sf.rel_path,
                            _done: int = idx - 1,
                            _tot: int = total_files,
                        ) -> None:
                            on_progress("indexing", _rel, _done, _tot, msg)

                        extracted = await self.pdf_track.extract(  # type: ignore[call-arg]
                            rel_path=sf.rel_path,
                            title=sf.title,
                            raw=raw,
                            on_progress=_pdf_progress,
                        )
                    else:
                        extracted = await self.pdf_track.extract(
                            rel_path=sf.rel_path, title=sf.title, raw=raw
                        )
                else:
                    extracted = await asyncio.to_thread(extract_track_c, sf.file_ext, raw)

                if extracted.status != "indexed":
                    skipped_fid = await self.store.upsert_vault_file_with_chunks(
                        rel_path=sf.rel_path,
                        collection=sf.collection,
                        title=sf.title,
                        file_ext=sf.file_ext,
                        sha256=sf.sha256,
                        size_bytes=sf.size_bytes,
                        mtime_ns=sf.mtime_ns,
                        track=extracted.track,
                        status=extracted.status,
                        status_message=extracted.message,
                        chunks=[],
                        embeddings=[],
                    )
                    await asyncio.to_thread(delete_tree_json, self.index_dir, sf.rel_path)
                    await self.store.delete_document_tree(skipped_fid)
                    report.skipped += 1
                    continue

                chunks = await asyncio.to_thread(
                    chunk_blocks,
                    extracted.blocks,
                    chunk_size=self.chunk_size,
                    chunk_overlap=self.chunk_overlap,
                )
                embed_inputs = [_format_embed_header(sf.title, c) for c in chunks]
                embeddings = await self.embedder.embed(embed_inputs) if embed_inputs else []
                file_id = await self.store.upsert_vault_file_with_chunks(
                    rel_path=sf.rel_path,
                    collection=sf.collection,
                    title=sf.title,
                    file_ext=sf.file_ext,
                    sha256=sf.sha256,
                    size_bytes=sf.size_bytes,
                    mtime_ns=sf.mtime_ns,
                    track=extracted.track,
                    status="indexed",
                    status_message="",
                    chunks=chunks,
                    embeddings=embeddings,
                )

                # Phase 4: Build & persist structural navigation tree ($0 outline/heading parse)
                pdf_outline = (
                    await asyncio.to_thread(extract_pdf_outline, raw)
                    if sf.file_ext == ".pdf"
                    else None
                )
                doc_tree = await asyncio.to_thread(
                    build_document_tree,
                    rel_path=sf.rel_path,
                    title=sf.title,
                    blocks=extracted.blocks,
                    pdf_outline=pdf_outline,
                )
                if doc_tree is not None:
                    tree_file_rel = (
                        await asyncio.to_thread(
                            write_tree_json, self.index_dir, sf.rel_path, doc_tree
                        )
                        if self.index_dir is not None
                        else ""
                    )
                    await self.store.upsert_document_tree(
                        file_id=file_id,
                        rel_path=sf.rel_path,
                        collection=sf.collection,
                        title=sf.title,
                        node_count=doc_tree.node_count,
                        max_depth=doc_tree.max_depth,
                        tree_dict=doc_tree.to_dict(),
                        tree_file_rel_path=tree_file_rel,
                    )
                else:
                    await asyncio.to_thread(delete_tree_json, self.index_dir, sf.rel_path)
                    await self.store.delete_document_tree(file_id)

                if is_update:
                    report.updated += 1
                else:
                    report.added += 1
            except Exception as exc:
                safe_error = format_user_error(exc)
                logger.error("VaultSync failed for {}: {}", sf.rel_path, safe_error)
                report.errors.append(f"{sf.rel_path}: {safe_error}")

        if on_progress is not None:
            with suppress(Exception):
                on_progress("completed", "", total_files, total_files, "Hoàn tất đồng bộ kho.")
        report.duration_ms = (time.perf_counter() - t0) * 1000.0
        return report
