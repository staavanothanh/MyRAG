"""Deep module for 2-tier document conflict detection & `/docs-update` resolution."""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass
from typing import Any

from myrag.ai.embeddings import EmbeddingAdapter
from myrag.ai.system_one import SystemOneJudge
from myrag.db.store import LocalStore
from myrag.ingest.vault_sync import ProgressCallback, SyncReport, VaultSync
from myrag.ingest.writer_lock import run_index_writer
from myrag.utils.text_utils import norm_unicode_for_fts

_VERSION_TOKEN_RE = re.compile(r"(?:^|[_\-\s.])(?:v\d+|\d{4}[.\-_]\d{2}(?:[.\-_]\d{2})?)", re.I)


@dataclass(slots=True)
class PendingDiffPreview:
    """Tier 1 deterministic diff + filename-version pairing preview (< 100ms)."""

    added: list[str]
    modified: list[str]
    deleted: list[str]
    version_pairs: list[dict[str, str]]

    @property
    def total_changes(self) -> int:
        return len(self.added) + len(self.modified) + len(self.deleted)


@dataclass(slots=True)
class DocsUpdateReport:
    """Combined sync + Tier 2 semantic conflict detection summary."""

    sync: SyncReport
    new_conflicts: list[dict[str, Any]]
    total_pending_conflicts: int


def _stem_base(rel_path: str) -> str:
    stem = rel_path.rsplit("/", 1)[-1].rsplit(".", 1)[0]
    cleaned = _VERSION_TOKEN_RE.sub("", stem).strip(" _-.")
    norm = norm_unicode_for_fts(cleaned)
    tokens = [t for t in re.findall(r"\w+", norm, flags=re.UNICODE) if t != "_"]
    return "_".join(tokens)


class ConflictResolver:
    """Detects version/semantic conflicts between Vault documents and persists resolutions."""

    def __init__(
        self,
        *,
        store: LocalStore,
        vault_sync: VaultSync,
        embedder: EmbeddingAdapter,
        judge: SystemOneJudge,
    ) -> None:
        self.store = store
        self.vault_sync = vault_sync
        self.embedder = embedder
        self.judge = judge

    async def preview_pending_diff(self) -> PendingDiffPreview:
        """Tier 1 deterministic Vault vs SQLite manifest diff without invoking models."""
        scanned, diagnostics = await asyncio.to_thread(self.vault_sync.connector.scan_snapshot)
        if not diagnostics.complete or not diagnostics.root_exists:
            from myrag.exceptions import FileOperationError

            raise FileOperationError("Không thể kiểm tra đầy đủ thư mục tài liệu.")
        existing_rows = await self.store.list_vault_files()
        existing_by_path = {row["rel_path"]: row for row in existing_rows}
        scanned_paths = {sf.rel_path for sf in scanned}

        added: list[str] = []
        modified: list[str] = []
        deleted = [p for p in existing_by_path if p not in scanned_paths]

        for sf in scanned:
            prev = existing_by_path.get(sf.rel_path)
            if prev is None:
                added.append(sf.rel_path)
            elif prev["sha256"] != sf.sha256:
                modified.append(sf.rel_path)

        version_pairs: list[dict[str, str]] = []
        for new_path in added:
            col = new_path.split("/", 1)[0] if "/" in new_path else "root"
            base = _stem_base(new_path)
            if not base or len(base) < 3:
                continue
            for old_path, old_row in existing_by_path.items():
                if (
                    old_row["collection"] == col
                    and old_row.get("lifecycle_status", "active") == "active"
                    and old_path != new_path
                    and _stem_base(old_path) == base
                ):
                    version_pairs.append({"new_path": new_path, "existing_path": old_path})

        return PendingDiffPreview(
            added=added,
            modified=modified,
            deleted=deleted,
            version_pairs=version_pairs,
        )

    async def run_docs_update(
        self, *, on_progress: ProgressCallback | None = None
    ) -> DocsUpdateReport:
        """Serialize the entire sync and conflict scan against cooperating writers."""
        return await run_index_writer(
            self.store.db_path.parent.resolve(),
            lambda: self._run_docs_update_locked(on_progress=on_progress),
        )

    async def _run_docs_update_locked(
        self, *, on_progress: ProgressCallback | None = None
    ) -> DocsUpdateReport:
        sync_report = await self.vault_sync._sync_locked(on_progress=on_progress)
        if sync_report.errors or not sync_report.scan_complete:
            return DocsUpdateReport(
                sync=sync_report,
                new_conflicts=[],
                total_pending_conflicts=len(await self.store.list_conflicts(status="pending")),
            )
        changed_files = await self.store.pending_conflict_revisions()

        new_conflicts: list[dict[str, Any]] = []
        checked_file_pairs: set[tuple[str, str]] = set()

        for changed in changed_files:
            file_id_a = str(changed["id"])
            chunks_a = await self.store.list_chunks_for_file(file_id_a, limit=12)
            if not chunks_a:
                continue

            texts_a = [str(ch["content"])[:2000] for ch in chunks_a]
            vecs_a = await self.embedder.embed(texts_a)

            for ch_a, vec_a in zip(chunks_a, vecs_a, strict=True):
                candidates = await self.store.hybrid_search(
                    str(ch_a["content"])[:400],
                    vec_a,
                    collections=[str(changed["collection"])],
                    top_k=10,
                )
                other_candidates = [c for c in candidates if c.file_id != file_id_a][:5]
                for cand in other_candidates:
                    pair_key = (
                        min(file_id_a, cand.file_id),
                        max(file_id_a, cand.file_id),
                    )
                    if pair_key in checked_file_pairs:
                        continue

                    decision = await self.judge.check_semantic_conflict(
                        new_passage={
                            "title": changed["title"],
                            "rel_path": changed["rel_path"],
                            "page": ch_a["page_start"],
                            "text": str(ch_a["content"])[:3000],
                        },
                        existing_passage={
                            "title": cand.title,
                            "rel_path": cand.rel_path,
                            "page": cand.page_start,
                            "text": cand.content[:3000],
                        },
                    )
                    if (
                        decision.contradicts_claim >= 0.60
                        or decision.supersedes_by_date_or_authority >= 0.65
                    ):
                        checked_file_pairs.add(pair_key)
                        conflict = await self.store.create_conflict(
                            file_id_a=file_id_a,
                            file_id_b=cand.file_id,
                            rel_path_a=str(changed["rel_path"]),
                            rel_path_b=cand.rel_path,
                            excerpt_a=str(ch_a["content"])[:800],
                            excerpt_b=cand.content[:800],
                            description=(
                                f"Xung đột/cập nhật giữa `{changed['rel_path']}` "
                                f"và `{cand.rel_path}`."
                            ),
                            conflict_type="semantic",
                            s1_scores={
                                "contradicts_claim": round(decision.contradicts_claim, 4),
                                "supersedes_by_date_or_authority": round(
                                    decision.supersedes_by_date_or_authority, 4
                                ),
                            },
                        )
                        new_conflicts.append(conflict)

            await self.store.ack_conflict_revision(
                file_id_a, str(changed["sha256"]), int(changed["queue_revision"])
            )

        total_pending = len(await self.store.list_conflicts(status="pending"))
        return DocsUpdateReport(
            sync=sync_report,
            new_conflicts=new_conflicts,
            total_pending_conflicts=total_pending,
        )

    async def resolve(self, conflict_id: str, *, action: str, note: str = "") -> dict[str, Any]:
        """Resolve a pending conflict via one of the 3 lifecycle choices."""
        return await self.store.resolve_conflict(conflict_id, action=action, note=note)
