"""User Memory CRUD endpoints (/api/memories)."""

from fastapi import APIRouter, Depends, status

from myrag.api.dependencies import AppContainer, get_container
from myrag.api.schemas import MemoryCreateRequest, MemoryItem, MemoryUpdateRequest

router = APIRouter(prefix="/api/memories", tags=["memories"])


@router.get("", response_model=list[MemoryItem])
async def list_memories(
    container: AppContainer = Depends(get_container),
) -> list[MemoryItem]:
    """List active User Memories stored locally."""
    rows = await container.store.list_memories(status="active")
    return [MemoryItem(**{k: v for k, v in row.items() if k != "embedding"}) for row in rows]


@router.post("", response_model=MemoryItem, status_code=status.HTTP_201_CREATED)
async def create_memory(
    payload: MemoryCreateRequest,
    container: AppContainer = Depends(get_container),
) -> MemoryItem:
    """Create a User Memory (running System One dedup/supersession + Markdown export)."""
    res = await container.memory_manager.save_memory(
        payload.content,
        memory_key=payload.memory_key,
        category=payload.category,
    )
    row = res.memory
    return MemoryItem(**{k: v for k, v in row.items() if k != "embedding"})


@router.put("/{memory_id}", response_model=MemoryItem)
async def update_memory(
    memory_id: str,
    payload: MemoryUpdateRequest,
    container: AppContainer = Depends(get_container),
) -> MemoryItem:
    """Update a User Memory and refresh `Vault/.memory/memories.md`."""
    updated = await container.memory_manager.update_memory(
        memory_id, content=payload.content, category=payload.category
    )
    return MemoryItem(**{k: v for k, v in updated.items() if k != "embedding"})


@router.delete("/{memory_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_memory(
    memory_id: str,
    container: AppContainer = Depends(get_container),
) -> None:
    """Forget an active User Memory and refresh `Vault/.memory/memories.md`."""
    await container.memory_manager.forget_memory(memory_id)
