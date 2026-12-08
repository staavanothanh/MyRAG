"""Server-side anti-spoofing re-hydration for `pinned_evidence` chat bridge."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from myrag.api.schemas import PinnedEvidenceRef
from myrag.db.store import LocalStore, RetrievedChunk, StoredChunk
from myrag.db.tabular_store import TabularStore, build_header_labels
from myrag.exceptions import InvalidInputError, NotFoundError
from myrag.rag.hierarchy import resolve_parent_context
from myrag.rag.tabular_query import TabularEvidence

MAX_PINNED_EVIDENCE = 12


def format_chunk_citation_label(chunk: RetrievedChunk | StoredChunk) -> str:
    """Build standard `[Title | Location]` label for a chunk."""
    if chunk.page_start is not None:
        if chunk.page_end is not None and chunk.page_end != chunk.page_start:
            return f"{chunk.title} | Trang {chunk.page_start}-{chunk.page_end}"
        return f"{chunk.title} | Trang {chunk.page_start}"
    if chunk.line_start is not None:
        if chunk.line_end is not None and chunk.line_end != chunk.line_start:
            return f"{chunk.title} | Dòng {chunk.line_start}-{chunk.line_end}"
        return f"{chunk.title} | Dòng {chunk.line_start}"
    if chunk.section_path:
        return f"{chunk.title} | {chunk.section_path}"
    cid = chunk.id if isinstance(chunk, StoredChunk) else chunk.chunk_id
    return f"{chunk.title} | Chunk #{cid}"


@dataclass(slots=True)
class PinnedEvidenceBundle:
    """Server-rehydrated pinned evidence ready for `UnifiedChatRAG`."""

    chunks: list[RetrievedChunk] = field(default_factory=list)
    tabular_evidences: list[TabularEvidence] = field(default_factory=list)
    summary_items: list[dict[str, Any]] = field(default_factory=list)
    file_ids: list[str] = field(default_factory=list)

    @property
    def is_empty(self) -> bool:
        return not self.chunks and not self.tabular_evidences

    def to_user_metadata(
        self, scope_mode: Literal["pinned_plus_retrieve", "pinned_files_only"]
    ) -> dict[str, Any]:
        return {
            "pinned_scope_mode": scope_mode,
            "pinned_evidence": list(self.summary_items),
        }


def _dedupe_refs(refs: Sequence[PinnedEvidenceRef]) -> list[PinnedEvidenceRef]:
    deduped: list[PinnedEvidenceRef] = []
    seen: set[tuple[str, str, int | None, str | None, int | None]] = set()
    for ref in refs:
        key = (
            ref.kind,
            ref.file_id,
            ref.chunk_id,
            ref.sheet_name,
            ref.row_index,
        )
        if key not in seen:
            seen.add(key)
            deduped.append(ref)
    return deduped


async def rehydrate_pinned_evidence(
    *,
    store: LocalStore,
    tabular_store: TabularStore | None,
    refs: Sequence[PinnedEvidenceRef],
) -> PinnedEvidenceBundle:
    """Verify refs against active Vault files and load verbatim content from SQLite/DuckDB."""
    if len(refs) > MAX_PINNED_EVIDENCE:
        raise InvalidInputError(
            f"Tối đa {MAX_PINNED_EVIDENCE} nguồn được phép ghim trong một lượt hỏi.",
            error_code="too_many_pinned_sources",
        )

    unique_refs = _dedupe_refs(refs)
    if not unique_refs:
        return PinnedEvidenceBundle()

    file_cache: dict[str, dict[str, Any]] = {}
    chunks: list[RetrievedChunk] = []
    tabular_evidences: list[TabularEvidence] = []
    summary_items: list[dict[str, Any]] = []
    file_ids: list[str] = []
    seen_fids: set[str] = set()

    for ref in unique_refs:
        vf = file_cache.get(ref.file_id)
        if vf is None:
            vf = await store.get_vault_file_optional(ref.file_id)
            if vf is None:
                raise NotFoundError(f"Pinned file {ref.file_id} not found")
            if str(vf.get("lifecycle_status") or "active") != "active":
                raise InvalidInputError(
                    f"Pinned file {ref.file_id} is no longer active",
                    error_code="inactive_pinned_file",
                )
            if str(vf.get("status") or "") != "indexed":
                raise InvalidInputError(
                    f"Pinned file {ref.file_id} is not indexed",
                    error_code="unindexed_pinned_file",
                )
            file_cache[ref.file_id] = vf

        if ref.file_id not in seen_fids:
            seen_fids.add(ref.file_id)
            file_ids.append(ref.file_id)

        if ref.kind == "document":
            if ref.chunk_id is None or ref.chunk_id < 1:
                raise InvalidInputError("Document pinned_evidence requires valid chunk_id")
            stored = await store.get_chunk_by_id(ref.chunk_id)
            if stored.file_id != ref.file_id:
                raise InvalidInputError(
                    f"Chunk {ref.chunk_id} does not belong to file {ref.file_id}",
                    error_code="mismatched_pinned_ref",
                )
            retrieved = RetrievedChunk(
                chunk_id=stored.id,
                file_id=stored.file_id,
                rel_path=stored.rel_path,
                title=stored.title,
                collection=stored.collection,
                content=stored.content,
                page_start=stored.page_start,
                page_end=stored.page_end,
                section_path=stored.section_path,
                line_start=stored.line_start,
                line_end=stored.line_end,
                rrf_score=1.0,
                page_image_rel_path=stored.page_image_rel_path,
            )
            chunks.append(retrieved)
            is_pdf = stored.rel_path.lower().endswith(".pdf")
            page_image_url = (
                f"/api/vault/pages/{stored.file_id}/{stored.page_start}"
                if stored.page_start is not None and (stored.page_image_rel_path or is_pdf)
                else None
            )
            summary_items.append(
                {
                    "kind": "document",
                    "file_id": stored.file_id,
                    "title": stored.title,
                    "rel_path": stored.rel_path,
                    "collection": stored.collection,
                    "label": format_chunk_citation_label(retrieved),
                    "chunk_id": stored.id,
                    "page_start": stored.page_start,
                    "page_end": stored.page_end,
                    "line_start": stored.line_start,
                    "line_end": stored.line_end,
                    "section_path": stored.section_path or None,
                    "page_image_url": page_image_url,
                    "sheet_name": None,
                    "row_index": None,
                }
            )
        elif ref.kind == "tabular":
            if (
                not ref.sheet_name
                or not ref.sheet_name.strip()
                or ref.row_index is None
                or ref.row_index < 1
            ):
                raise InvalidInputError("Tabular pinned_evidence requires sheet_name and row_index")
            if tabular_store is None:
                raise InvalidInputError("Tabular store is not available")
            sheet = await store.get_tabular_sheet(ref.file_id, ref.sheet_name)
            win = await tabular_store.fetch_row_window(
                sheet["table_name"], row_center=ref.row_index, radius=0
            )
            matched_row: dict[str, Any] | None = None
            for row in win.rows:
                raw_idx = row.get("row_index")
                if raw_idx is not None and int(raw_idx) == ref.row_index:
                    matched_row = row
                    break
            if matched_row is None:
                raise NotFoundError(
                    f"Row {ref.row_index} not found in sheet '{ref.sheet_name}' "
                    f"of file {ref.file_id}"
                )

            header_map = build_header_labels(sheet)
            loc = f"Sheet {sheet['sheet_name']}, Dòng {ref.row_index}"
            label = f"{sheet['title']} | {loc}"
            kv_parts = [
                f"{header_map.get(k, k)}={v}"
                for k, v in matched_row.items()
                if k not in {"parent_context", "parent_row_index"} and v not in ("", None)
            ]
            parent_chain = str(matched_row.get("parent_context") or "").strip()
            if not parent_chain:
                parent_chain = " > ".join(
                    await resolve_parent_context(
                        tabular_store=tabular_store,
                        table_name=str(sheet["table_name"]),
                        row=matched_row,
                    )
                )
            prefix = f"Ngữ cảnh mục cha: {parent_chain} | " if parent_chain else ""
            summary_line = f"[{label}] {prefix}{', '.join(kv_parts)}"

            tabular_evidences.append(
                TabularEvidence(
                    file_id=str(sheet["file_id"]),
                    rel_path=str(sheet["rel_path"]),
                    title=str(sheet["title"]),
                    collection=str(sheet["collection"]),
                    sheet_name=str(sheet["sheet_name"]),
                    table_name=str(sheet["table_name"]),
                    row_index=ref.row_index,
                    label=label,
                    summary_line=summary_line,
                    columns=win.columns,
                    rows=[matched_row],
                )
            )
            summary_items.append(
                {
                    "kind": "tabular",
                    "file_id": str(sheet["file_id"]),
                    "title": str(sheet["title"]),
                    "rel_path": str(sheet["rel_path"]),
                    "collection": str(sheet["collection"]),
                    "label": label,
                    "chunk_id": None,
                    "page_start": None,
                    "page_end": None,
                    "line_start": ref.row_index,
                    "line_end": ref.row_index,
                    "section_path": f"Sheet {sheet['sheet_name']}",
                    "page_image_url": None,
                    "sheet_name": str(sheet["sheet_name"]),
                    "row_index": ref.row_index,
                }
            )

    return PinnedEvidenceBundle(
        chunks=chunks,
        tabular_evidences=tabular_evidences,
        summary_items=summary_items,
        file_ids=file_ids,
    )
