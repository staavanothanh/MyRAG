"""Dependency container wiring settings, store, AI adapters, VaultSync, and UnifiedChatRAG."""

from dataclasses import dataclass

from fastapi import Request

from myrag.ai.embeddings import (
    EmbeddingAdapter,
    OpenAICompatEmbeddingAdapter,
)
from myrag.ai.llm import LLMAdapter, OpenAICompatLLMAdapter
from myrag.ai.system_one import (
    OpenRouterClefAdapter,
    SystemOneJudge,
    SystemOneThresholds,
)
from myrag.config import MyRAGSettings, get_settings
from myrag.db.store import LocalStore
from myrag.ingest.vault_sync import LocalFolderConnector, VaultSync
from myrag.rag.chat_engine import UnifiedChatRAG


@dataclass(slots=True)
class AppContainer:
    """Holds initialized runtime services for dependency injection and testing."""

    settings: MyRAGSettings
    store: LocalStore
    embedder: EmbeddingAdapter
    llm: LLMAdapter
    judge: SystemOneJudge
    vault_sync: VaultSync
    chat_rag: UnifiedChatRAG


def build_default_container(settings: MyRAGSettings | None = None) -> AppContainer:
    """Build production/dev `AppContainer` from `MyRAGSettings`."""
    cfg = settings or get_settings()
    store = LocalStore(cfg.sqlite_path, embedding_dim=cfg.myrag_embedding_dim)
    embedder = OpenAICompatEmbeddingAdapter(
        api_key=cfg.embedding_model_api_key,
        base_url=cfg.embedding_model_base_url,
        model=cfg.myrag_embedding_model,
    )
    llm = OpenAICompatLLMAdapter(
        api_key=cfg.llm_api_key,
        base_url=cfg.llm_base_url,
        model=cfg.myrag_llm_model,
        default_reasoning_enabled=cfg.myrag_llm_reasoning_enabled,
        data_collection=cfg.myrag_openrouter_data_collection,
    )
    s1_adapter = OpenRouterClefAdapter(
        api_key=cfg.decision_model_api_key,
        base_url=cfg.decision_model_base_url,
        model=cfg.myrag_system_one_model,
    )
    judge = SystemOneJudge(
        s1_adapter,
        thresholds=SystemOneThresholds(
            injection=cfg.myrag_s1_injection_threshold,
            relevance=cfg.myrag_s1_relevance_threshold,
            evidence=cfg.myrag_s1_evidence_threshold,
            contradiction=cfg.myrag_s1_contradiction_threshold,
        ),
        max_concurrency=cfg.myrag_s1_max_concurrency,
    )
    connector = LocalFolderConnector(cfg.myrag_vault_dir)
    vault_sync = VaultSync(
        connector=connector,
        store=store,
        embedder=embedder,
        chunk_size=cfg.myrag_chunk_size,
        chunk_overlap=cfg.myrag_chunk_overlap,
    )
    chat_rag = UnifiedChatRAG(
        store=store,
        embedder=embedder,
        judge=judge,
        llm=llm,
    )
    return AppContainer(
        settings=cfg,
        store=store,
        embedder=embedder,
        llm=llm,
        judge=judge,
        vault_sync=vault_sync,
        chat_rag=chat_rag,
    )


def get_container(request: Request) -> AppContainer:
    """FastAPI dependency returning the app's `AppContainer`."""
    container: AppContainer = request.app.state.container
    return container
