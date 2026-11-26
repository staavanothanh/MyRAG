"""Hierarchical document tree navigator combining lexical pre-filtering and System One."""

from __future__ import annotations

from typing import Any

from myrag.ai.system_one import SystemOneJudge, SystemOneThresholds
from myrag.db.store import LocalStore, RetrievedChunk
from myrag.ingest.doc_tree import DocumentTree
from myrag.utils.text_utils import norm_unicode_for_fts


def _char_trigrams(text: str) -> set[str]:
    compact = "".join(norm_unicode_for_fts(text).split())
    if len(compact) < 3:
        return {compact} if compact else set()
    return {compact[i : i + 3] for i in range(len(compact) - 2)}


def _lexical_node_score(query_tokens: set[str], query_tris: set[str], text: str) -> float:
    norm = norm_unicode_for_fts(text)
    toks = set(norm.split())
    tok_overlap = len(query_tokens & toks) / max(1, len(query_tokens))
    tris = _char_trigrams(text)
    tri_overlap = len(query_tris & tris) / max(1, len(query_tris))
    return 0.65 * tok_overlap + 0.35 * tri_overlap


class TreeNavigator:
    """Deep module navigating stored `DocumentTree` structures for long documents."""

    def __init__(self, *, store: LocalStore, judge: SystemOneJudge) -> None:
        self.store = store
        self.judge = judge

    async def navigate(
        self,
        query: str,
        *,
        session_id: str | None = None,
        collections: list[str] | None = None,
        thresholds: SystemOneThresholds | None = None,
        max_candidates: int = 10,
        max_selected_nodes: int = 4,
        max_chunks: int = 12,
    ) -> list[RetrievedChunk]:
        """Select relevant tree sections via System One and return ordered chunks in range."""
        trees_raw = await self.store.list_document_trees(collections=collections, limit=25)
        if not trees_raw:
            return []

        query_norm = norm_unicode_for_fts(query)
        query_tokens = set(query_norm.split())
        query_tris = _char_trigrams(query)

        flattened: list[dict[str, Any]] = []
        root_fallbacks: list[dict[str, Any]] = []
        for entry in trees_raw:
            tree_dict = entry.get("tree")
            if not isinstance(tree_dict, dict):
                continue
            tree = DocumentTree.from_dict(tree_dict)
            for idx, (breadcrumb, node) in enumerate(tree.flatten_nodes()):
                haystack = f"{entry['title']} {breadcrumb} {node.summary}"
                item = {
                    "file_id": str(entry["file_id"]),
                    "doc_title": str(entry["title"]),
                    "rel_path": str(entry["rel_path"]),
                    "node_id": node.node_id,
                    "section_path": breadcrumb,
                    "page_start": node.page_start,
                    "page_end": node.page_end,
                    "line_start": node.line_start,
                    "line_end": node.line_end,
                    "summary": node.summary,
                    "_lex": _lexical_node_score(query_tokens, query_tris, haystack),
                }
                flattened.append(item)
                if node.level == 1 or idx < 2:
                    root_fallbacks.append(item)

        if not flattened:
            return []

        ranked = sorted(flattened, key=lambda n: (-float(n["_lex"]), str(n["node_id"])))
        reserve_roots = min(2, max(0, max_candidates - 1), len(root_fallbacks))
        lex_slots = max(1, max_candidates - reserve_roots)
        candidates: list[dict[str, Any]] = ranked[:lex_slots]
        seen_keys = {(c["file_id"], c["node_id"]) for c in candidates}
        # Guarantee structural diversity from root nodes within the scored candidate budget
        for root_item in root_fallbacks:
            if len(candidates) >= max_candidates:
                break
            key = (root_item["file_id"], root_item["node_id"])
            if key not in seen_keys:
                candidates.append(root_item)
                seen_keys.add(key)
        for extra in ranked[lex_slots:]:
            if len(candidates) >= max_candidates:
                break
            key = (extra["file_id"], extra["node_id"])
            if key not in seen_keys:
                candidates.append(extra)
                seen_keys.add(key)

        scored, latency_ms = await self.judge.score_tree_nodes(
            query, candidates, thresholds=thresholds
        )
        active = thresholds or self.judge.thresholds
        selected = [pair for pair in scored if pair[1] >= active.tree_node][:max_selected_nodes]

        await self.store.log_system_one_telemetry(
            session_id=session_id,
            query=query,
            gate="tree_navigation",
            model=self.judge.adapter.model,
            candidate_count=len(candidates),
            accepted_count=len(selected),
            conflicting_count=0,
            rejected_count=max(0, len(candidates) - len(selected)),
            latency_ms=latency_ms,
            metadata={
                "top_node_scores": [round(float(s), 4) for _, s in scored[:5]],
            },
        )

        if not selected:
            return []

        chunks: list[RetrievedChunk] = []
        seen_chunk_ids: set[int] = set()
        for node_meta, node_score in selected:
            fetched = await self.store.get_chunks_in_range(
                file_id=str(node_meta["file_id"]),
                page_start=node_meta.get("page_start"),
                page_end=node_meta.get("page_end"),
                line_start=node_meta.get("line_start"),
                line_end=node_meta.get("line_end"),
                limit=6,
            )
            for ch in fetched:
                if ch.chunk_id in seen_chunk_ids:
                    continue
                seen_chunk_ids.add(ch.chunk_id)
                ch.rrf_score = max(ch.rrf_score, float(node_score))
                if not ch.section_path:
                    ch.section_path = str(node_meta.get("section_path", ""))
                chunks.append(ch)
                if len(chunks) >= max_chunks:
                    return chunks

        return chunks
