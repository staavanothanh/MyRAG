"""Deep module for read-only Local Vault scanning and incremental SHA-256 index sync."""

import asyncio
import hashlib
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from myrag.ai.embeddings import EmbeddingAdapter
from myrag.db.store import LocalStore
from myrag.ingest.track_c import extract_track_c
from myrag.utils.chunking import ChunkSpec, chunk_blocks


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
class SyncReport:
    """Summary returned after syncing vault files with SQLite indices."""

    added: int = 0
    updated: int = 0
    deleted: int = 0
    unchanged: int = 0
    skipped: int = 0
    errors: list[str] = field(default_factory=list)
    duration_ms: float = 0.0


class SourceConnector(Protocol):
    """Seam allowing future read-only connectors (e.g. Google Drive) alongside local folder."""

    def scan(self) -> list[ScannedFile]:
        """Return metadata and SHA-256 digests for all discoverable vault files."""
        ...

    def read_bytes(self, rel_path: str) -> bytes:
        """Read raw bytes of a vault file without mutating it."""
        ...


class LocalFolderConnector:
    """Read-only connector over a local directory tree (`MYRAG_VAULT_DIR`)."""

    def __init__(self, vault_dir: Path) -> None:
        self.vault_dir = vault_dir

    def ensure_dir(self) -> None:
        self.vault_dir.mkdir(parents=True, exist_ok=True)

    def scan(self) -> list[ScannedFile]:
        self.ensure_dir()
        discovered: list[ScannedFile] = []
        for root, dirs, files in os.walk(self.vault_dir):
            dirs[:] = sorted(d for d in dirs if not d.startswith("."))
            for fname in sorted(files):
                if fname.startswith(".") or fname.startswith("~$"):
                    continue
                fpath = Path(root) / fname
                if not fpath.is_file():
                    continue
                rel = fpath.relative_to(self.vault_dir).as_posix()
                parts = rel.split("/")
                collection = parts[0] if len(parts) > 1 else "root"
                stat = fpath.stat()
                digest = hashlib.sha256(fpath.read_bytes()).hexdigest()
                discovered.append(
                    ScannedFile(
                        rel_path=rel,
                        collection=collection,
                        title=fpath.name,
                        file_ext=fpath.suffix.lower(),
                        sha256=digest,
                        size_bytes=stat.st_size,
                        mtime_ns=stat.st_mtime_ns,
                    )
                )
        return discovered

    def read_bytes(self, rel_path: str) -> bytes:
        target = (self.vault_dir / rel_path).resolve()
        root_resolved = self.vault_dir.resolve()
        if not str(target).startswith(str(root_resolved)):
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
        chunk_size: int = 900,
        chunk_overlap: int = 120,
    ) -> None:
        self.connector = connector
        self.store = store
        self.embedder = embedder
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap

    async def sync(self) -> SyncReport:
        t0 = time.perf_counter()
        report = SyncReport()
        scanned = await asyncio.to_thread(self.connector.scan)
        existing_rows = await self.store.list_vault_files()
        existing_by_path = {row["rel_path"]: row for row in existing_rows}
        scanned_paths = {sf.rel_path for sf in scanned}

        for old_path in existing_by_path:
            if old_path not in scanned_paths:
                await self.store.delete_vault_file(old_path)
                report.deleted += 1

        for sf in scanned:
            prev = existing_by_path.get(sf.rel_path)
            if prev is not None and prev["sha256"] == sf.sha256:
                report.unchanged += 1
                continue

            is_update = prev is not None
            try:
                raw = await asyncio.to_thread(self.connector.read_bytes, sf.rel_path)
                extracted = await asyncio.to_thread(extract_track_c, sf.file_ext, raw)
                if extracted.status != "indexed":
                    await self.store.upsert_vault_file_with_chunks(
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
                await self.store.upsert_vault_file_with_chunks(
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
                if is_update:
                    report.updated += 1
                else:
                    report.added += 1
            except Exception as exc:
                report.errors.append(f"{sf.rel_path}: {exc}")

        report.duration_ms = (time.perf_counter() - t0) * 1000.0
        return report
