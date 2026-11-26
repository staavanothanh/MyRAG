"""Deep module managing User Memory (`/memory`) across 3 modes, dedup, and Vault export."""

from __future__ import annotations

import asyncio
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from myrag.ai.embeddings import EmbeddingAdapter
from myrag.ai.llm import LLMAdapter
from myrag.ai.system_one import SystemOneJudge
from myrag.db.store import LocalStore
from myrag.exceptions import InvalidInputError, NotFoundError
from myrag.utils.text_utils import norm_unicode_for_fts


def _cosine_sim(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


def _derive_memory_key(content: str) -> str:
    norm = norm_unicode_for_fts(content)
    tokens = [t for t in re.findall(r"\w+", norm, flags=re.UNICODE) if t != "_"]
    return "_".join(tokens[:6])[:64] or "memory"


@dataclass(slots=True)
class SaveMemoryResult:
    """Result of saving a memory after similarity + System One dedup/supersession check."""

    action: str  # "created" | "superseded" | "duplicate_skipped"
    memory: dict[str, Any]
    superseded_ids: list[str]


@dataclass(slots=True)
class MemoryCommandOutcome:
    """Structured response produced by handling `/memory ...` slash commands."""

    reply_text: str
    event_type: str  # "list" | "saved" | "duplicate" | "superseded" | "forgotten" | "proposed"
    memory: dict[str, Any] | None = None
    suggested_content: str = ""


class MemoryManager:
    """Manages persistent user preferences/context with System One dedup & Markdown export."""

    def __init__(
        self,
        *,
        store: LocalStore,
        embedder: EmbeddingAdapter,
        judge: SystemOneJudge,
        llm: LLMAdapter,
        vault_dir: Path,
    ) -> None:
        self.store = store
        self.embedder = embedder
        self.judge = judge
        self.llm = llm
        self.vault_dir = vault_dir

    @property
    def markdown_path(self) -> Path:
        return self.vault_dir / ".memory" / "memories.md"

    def _export_markdown_sync(self, memories: list[dict[str, Any]]) -> None:
        target = self.markdown_path
        target.parent.mkdir(parents=True, exist_ok=True)
        lines = [
            "# MyRAG User Memories",
            "",
            "> File này được MyRAG tự động đồng bộ từ `user_memories`.",
            "> Memory phản ánh ngữ cảnh cá nhân và **không ghi đè** số liệu trong tài liệu gốc.",
            "",
        ]
        if not memories:
            lines.append("_Chưa có memory nào đang hoạt động._")
        else:
            for mem in memories:
                short_id = str(mem["id"])[:8]
                lines.append(
                    f"- **[{short_id}]** (`{mem['category']}` · `{mem['updated_at'][:19]}`) "
                    f"{mem['content']}"
                )
        target.write_text("\n".join(lines) + "\n", encoding="utf-8")

    async def export_markdown(self) -> Path:
        """Write all active memories to `Vault/.memory/memories.md`."""
        memories = await self.store.list_memories(status="active")
        await asyncio.to_thread(self._export_markdown_sync, memories)
        return self.markdown_path

    async def save_memory(
        self,
        content: str,
        *,
        memory_key: str = "",
        category: str = "general",
        source_session_id: str | None = None,
    ) -> SaveMemoryResult:
        clean = content.strip()
        if not clean:
            raise InvalidInputError("Memory content must not be empty")

        vecs = await self.embedder.embed([clean])
        new_vec = vecs[0]
        active = await self.store.list_memories(status="active")

        scored = sorted(
            [(_cosine_sim(new_vec, m.get("embedding") or []), m) for m in active],
            key=lambda item: -item[0],
        )
        candidates = [m for sim, m in scored[:3] if sim >= 0.45]
        # Also include exact substring/keyword matches if short vectors weren't aligned
        if not candidates and active:
            lowered_words = {w for w in clean.lower().split() if len(w) >= 3}
            for m in active:
                m_words = {w for w in str(m["content"]).lower().split() if len(w) >= 3}
                if len(lowered_words & m_words) >= 2:
                    candidates.append(m)
                    if len(candidates) >= 3:
                        break

        superseded_ids: list[str] = []
        if candidates:
            relations = await asyncio.gather(
                *(
                    self.judge.check_memory_relation(
                        new_memory=clean, existing_memory=str(cand["content"])
                    )
                    for cand in candidates
                )
            )
            for cand, rel in zip(candidates, relations, strict=True):
                if rel.duplicates_existing >= 0.75:
                    return SaveMemoryResult(
                        action="duplicate_skipped",
                        memory=cand,
                        superseded_ids=[],
                    )
                if rel.supersedes_existing >= 0.65 or rel.contradicts_existing >= 0.65:
                    superseded_ids.append(str(cand["id"]))

        created = await self.store.create_memory(
            memory_key=memory_key.strip() or _derive_memory_key(clean),
            content=clean,
            category=category,
            source_session_id=source_session_id,
            embedding=new_vec,
        )
        for old_id in superseded_ids:
            await self.store.deactivate_memory(
                old_id, status="superseded", superseded_by=str(created["id"])
            )

        await self.export_markdown()
        action = "superseded" if superseded_ids else "created"
        return SaveMemoryResult(action=action, memory=created, superseded_ids=superseded_ids)

    async def update_memory(
        self, memory_id: str, *, content: str, category: str | None = None
    ) -> dict[str, Any]:
        clean = content.strip()
        if not clean:
            raise InvalidInputError("Memory content must not be empty")
        vecs = await self.embedder.embed([clean])
        updated = await self.store.update_memory(
            memory_id,
            content=clean,
            category=category,
            embedding=vecs[0],
        )
        await self.export_markdown()
        return updated

    async def forget_memory(self, id_or_prefix: str) -> dict[str, Any]:
        needle = id_or_prefix.strip()
        if not needle:
            raise InvalidInputError("Specify a memory ID or prefix to forget")
        active = await self.store.list_memories(status="active")
        matches = [m for m in active if str(m["id"]).startswith(needle)]
        if not matches:
            raise NotFoundError(f"Active memory matching '{needle}' not found")
        if len(matches) > 1:
            raise InvalidInputError(
                f"Multiple memories match prefix '{needle}'; provide more chars"
            )
        target = matches[0]
        await self.store.deactivate_memory(str(target["id"]), status="forgotten")
        await self.export_markdown()
        return target

    async def recall_relevant_memories(
        self,
        query_embedding: list[float],
        *,
        top_k: int = 3,
        min_score: float = 0.25,
    ) -> list[dict[str, Any]]:
        """Return top-K active memories similar to the query for prompt context."""
        active = await self.store.list_memories(status="active")
        ranked = [
            (sim, m)
            for m in active
            if (sim := _cosine_sim(query_embedding, m.get("embedding") or [])) >= min_score
        ]
        ranked.sort(key=lambda item: -item[0])
        return [m for _, m in ranked[:top_k]]

    async def extract_fact_from_turn(self, *, query: str, answer: str) -> str:
        prompt = (
            "Extract ONE concise, standalone user preference, working convention, or persistent "
            "factual constraint from the exchange below in 1 short sentence (same language).\n"
            "Do NOT invent facts. Output ONLY the extracted sentence.\n\n"
            f"User: {query[:1000]}\nAssistant: {answer[:1000]}"
        )
        extracted = await self.llm.complete(
            [{"role": "user", "content": prompt}],
            temperature=0.0,
            max_tokens=160,
            reasoning_enabled=False,
        )
        return extracted.strip()

    async def handle_slash_command(
        self,
        raw_command: str,
        *,
        session_id: str,
        recent_messages: list[dict[str, Any]],
    ) -> MemoryCommandOutcome:
        arg = raw_command.strip()[len("/memory") :].strip()
        lowered = arg.lower()

        if lowered == "list":
            active = await self.store.list_memories(status="active")
            if not active:
                return MemoryCommandOutcome(
                    reply_text="Hiện chưa có User Memory nào đang hoạt động.",
                    event_type="list",
                )
            bullet_lines = "\n".join(
                f"- `{str(m['id'])[:8]}` — {m['content']}" for m in active[:20]
            )
            return MemoryCommandOutcome(
                reply_text=f"**Danh sách User Memory ({len(active)}):**\n{bullet_lines}",
                event_type="list",
            )

        if lowered.startswith("forget "):
            prefix = arg[len("forget ") :].strip()
            removed = await self.forget_memory(prefix)
            return MemoryCommandOutcome(
                reply_text=f"Đã quên memory `{str(removed['id'])[:8]}`: {removed['content']}",
                event_type="forgotten",
                memory=removed,
            )

        if not arg:
            # Bare `/memory`: extract candidate fact from recent chat turn for confirmation
            last_user = next(
                (str(m["content"]) for m in reversed(recent_messages) if m["role"] == "user"), ""
            )
            last_asst = next(
                (str(m["content"]) for m in reversed(recent_messages) if m["role"] == "assistant"),
                "",
            )
            if not last_user:
                return MemoryCommandOutcome(
                    reply_text=(
                        "Cú pháp: `/memory <nội dung cần nhớ>`, "
                        "`/memory list`, hoặc `/memory forget <id>`."
                    ),
                    event_type="list",
                )
            proposed = await self.extract_fact_from_turn(query=last_user, answer=last_asst)
            return MemoryCommandOutcome(
                reply_text=f"Đề xuất lưu vào Memory (chờ bạn xác nhận):\n> {proposed}",
                event_type="proposed",
                suggested_content=proposed,
            )

        res = await self.save_memory(arg, source_session_id=session_id)
        short_id = str(res.memory["id"])[:8]
        if res.action == "duplicate_skipped":
            return MemoryCommandOutcome(
                reply_text=f"Memory tương tự đã tồn tại (`{short_id}`): {res.memory['content']}",
                event_type="duplicate",
                memory=res.memory,
            )
        if res.action == "superseded":
            return MemoryCommandOutcome(
                reply_text=(
                    f"Đã cập nhật & thay thế {len(res.superseded_ids)} memory cũ "
                    f"bằng `{short_id}`: {res.memory['content']}"
                ),
                event_type="superseded",
                memory=res.memory,
            )
        return MemoryCommandOutcome(
            reply_text=f"Đã lưu vào User Memory (`{short_id}`): {res.memory['content']}",
            event_type="saved",
            memory=res.memory,
        )

    async def evaluate_post_turn(
        self,
        *,
        query: str,
        answer: str,
        session_id: str,
        mode: str,
    ) -> dict[str, Any] | None:
        """Evaluate post-turn durable facts for `suggest` or `auto` memory modes."""
        if mode == "command_only":
            return None
        judgment = await self.judge.check_durable_memory(query=query, answer=answer)
        threshold = 0.70 if mode == "auto" else 0.65
        if judgment.contains_durable_user_fact < threshold:
            return None
        fact = await self.extract_fact_from_turn(query=query, answer=answer)
        if not fact:
            return None
        if mode == "suggest":
            return {
                "event_type": "suggested",
                "suggested_content": fact,
                "score": round(judgment.contains_durable_user_fact, 4),
            }
        saved_res = await self.save_memory(fact, source_session_id=session_id)
        return {
            "event_type": "auto_saved",
            "action": saved_res.action,
            "memory": saved_res.memory,
        }
