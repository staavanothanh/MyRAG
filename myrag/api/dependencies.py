"""Dependency container wiring settings, stores, AI adapters, ingestors, and RAG engines."""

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
from myrag.db.tabular_store import TabularStore
from myrag.ingest.gdrive_mirror import GoogleDriveMirror, HttpxGoogleDriveClient
from myrag.ingest.sync_jobs import VaultSyncJobManager
from myrag.ingest.track_b_pdf import LayoutVisionPDFTrack
from myrag.ingest.vault_sync import LocalFolderConnector, VaultSync
from myrag.rag.chat_engine import UnifiedChatRAG
from myrag.rag.conflict_resolver import ConflictResolver
from myrag.rag.memory_manager import MemoryManager
from myrag.rag.query_planner import QueryPlanner
from myrag.rag.tabular_query import TabularQueryEngine
from myrag.rag.tree_navigator import TreeNavigator
from myrag.rag.verifier import AnswerVerifier
from myrag.search.local_search import LocalVaultSearchService


@dataclass(slots=True)
class AppContainer:
    """Holds initialized runtime services for dependency injection and testing."""

    settings: MyRAGSettings
    store: LocalStore
    tabular_store: TabularStore
    embedder: EmbeddingAdapter
    llm: LLMAdapter
    judge: SystemOneJudge
    vault_sync: VaultSync
    memory_manager: MemoryManager
    conflict_resolver: ConflictResolver
    gdrive_mirror: GoogleDriveMirror
    chat_rag: UnifiedChatRAG
    sync_jobs: VaultSyncJobManager | None = None
    local_search_service: LocalVaultSearchService | None = None


def build_default_container(settings: MyRAGSettings | None = None) -> AppContainer:
    """Build production/dev `AppContainer` from `MyRAGSettings`."""
    cfg = settings or get_settings()
    store = LocalStore(cfg.sqlite_path, embedding_dim=cfg.myrag_embedding_dim)
    tabular_store = TabularStore(cfg.duckdb_path)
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
    pdf_track = LayoutVisionPDFTrack(
        store=store,
        llm=llm,
        judge=judge,
        index_dir=cfg.myrag_index_dir,
    )
    vault_sync = VaultSync(
        connector=connector,
        store=store,
        embedder=embedder,
        tabular_store=tabular_store,
        pdf_track=pdf_track,
        index_dir=cfg.myrag_index_dir,
        chunk_size=cfg.myrag_chunk_size,
        chunk_overlap=cfg.myrag_chunk_overlap,
    )
    tabular_engine = TabularQueryEngine(
        store=store,
        tabular_store=tabular_store,
        llm=llm,
    )
    verifier = AnswerVerifier(
        judge=judge,
        store=store,
        risk_threshold=judge.thresholds.verification_risk_max,
    )
    memory_manager = MemoryManager(
        store=store,
        embedder=embedder,
        judge=judge,
        llm=llm,
        vault_dir=cfg.myrag_vault_dir,
    )
    conflict_resolver = ConflictResolver(
        store=store,
        vault_sync=vault_sync,
        embedder=embedder,
        judge=judge,
    )
    gdrive_mirror = GoogleDriveMirror(
        client=HttpxGoogleDriveClient(credentials_file=cfg.google_drive_credentials_file),
        store=store,
        vault_sync=vault_sync,
        vault_dir=cfg.myrag_vault_dir,
    )
    tree_navigator = TreeNavigator(store=store, judge=judge)
    query_planner = QueryPlanner(llm=llm)
    chat_rag = UnifiedChatRAG(
        store=store,
        embedder=embedder,
        judge=judge,
        llm=llm,
        tabular_store=tabular_store,
        tabular_engine=tabular_engine,
        verifier=verifier,
        memory_manager=memory_manager,
        conflict_resolver=conflict_resolver,
        tree_navigator=tree_navigator,
        query_planner=query_planner,
    )
    sync_jobs = VaultSyncJobManager(
        store=store,
        vault_sync=vault_sync,
        conflict_resolver=conflict_resolver,
    )
    return AppContainer(
        settings=cfg,
        store=store,
        tabular_store=tabular_store,
        embedder=embedder,
        llm=llm,
        judge=judge,
        vault_sync=vault_sync,
        memory_manager=memory_manager,
        conflict_resolver=conflict_resolver,
        gdrive_mirror=gdrive_mirror,
        chat_rag=chat_rag,
        sync_jobs=sync_jobs,
        local_search_service=LocalVaultSearchService(
            store=store,
            tabular_store=tabular_store,
        ),
    )


def get_container(request: Request) -> AppContainer:
    """FastAPI dependency returning the app's `AppContainer`."""
    container: AppContainer = request.app.state.container
    return container
