"""Application configuration loaded from environment variables / .env."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class MyRAGSettings(BaseSettings):
    """Decoupled 3-role AI configuration plus local storage and RAG thresholds."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Role 1: System Two / LLM (chat synthesis & future OCR)
    llm_api_key: str = Field(default="", alias="LLM_API_KEY")
    llm_base_url: str = Field(default="https://openrouter.ai/api/v1", alias="LLM_BASE_URL")
    myrag_llm_model: str = Field(
        default="deepseek/deepseek-v4.1-flash-1017", alias="MYRAG_LLM_MODEL"
    )
    myrag_llm_optional_free_model: str = Field(
        default="inclusionai/ling-3.2-flash:free", alias="MYRAG_LLM_OPTIONAL_FREE_MODEL"
    )
    myrag_llm_reasoning_enabled: bool = Field(default=False, alias="MYRAG_LLM_REASONING_ENABLED")

    # Role 2: System One / Decision Model (Chốt 2 retrieval/injection/conflict gate)
    decision_model_api_key: str = Field(default="", alias="DECISION_MODEL_API_KEY")
    decision_model_base_url: str = Field(
        default="https://openrouter.ai/api/v1", alias="DECISION_MODEL_BASE_URL"
    )
    myrag_system_one_model: str = Field(
        default="cloudflare/clef-flash", alias="MYRAG_SYSTEM_ONE_MODEL"
    )

    # Role 3: Embedding Model
    embedding_model_api_key: str = Field(default="", alias="EMBEDDING_MODEL_API_KEY")
    embedding_model_base_url: str = Field(
        default="https://openrouter.ai/api/v1", alias="EMBEDDING_MODEL_BASE_URL"
    )
    myrag_embedding_model: str = Field(default="baai/bge-m3", alias="MYRAG_EMBEDDING_MODEL")
    myrag_embedding_dim: int = Field(default=1024, alias="MYRAG_EMBEDDING_DIM")

    # Local Vault & Index paths
    myrag_vault_dir: Path = Field(default=Path("./data/vault"), alias="MYRAG_VAULT_DIR")
    myrag_index_dir: Path = Field(default=Path("./.myrag_index"), alias="MYRAG_INDEX_DIR")
    myrag_app_root: Path | None = Field(default=None, alias="MYRAG_APP_ROOT")
    myrag_update_manifest_url: str = Field(default="", alias="MYRAG_UPDATE_MANIFEST_URL")

    # Chunking & Phase 0 calibrated System One thresholds
    myrag_chunk_size: int = Field(default=900, alias="MYRAG_CHUNK_SIZE")
    myrag_chunk_overlap: int = Field(default=120, alias="MYRAG_CHUNK_OVERLAP")
    myrag_s1_injection_threshold: float = Field(default=0.65, alias="MYRAG_S1_INJECTION_THRESHOLD")
    myrag_s1_relevance_threshold: float = Field(default=0.30, alias="MYRAG_S1_RELEVANCE_THRESHOLD")
    myrag_s1_evidence_threshold: float = Field(default=0.30, alias="MYRAG_S1_EVIDENCE_THRESHOLD")
    myrag_s1_contradiction_threshold: float = Field(
        default=0.50, alias="MYRAG_S1_CONTRADICTION_THRESHOLD"
    )
    myrag_s1_max_concurrency: int = Field(default=6, alias="MYRAG_S1_MAX_CONCURRENCY")

    # Operational modes & privacy controls
    myrag_memory_mode: str = Field(default="command_only", alias="MYRAG_MEMORY_MODE")
    myrag_docs_update_mode: str = Field(default="command_only", alias="MYRAG_DOCS_UPDATE_MODE")
    myrag_daily_budget_usd: float = Field(default=2.00, alias="MYRAG_DAILY_BUDGET_USD")
    myrag_openrouter_data_collection: str = Field(
        default="deny", alias="MYRAG_OPENROUTER_DATA_COLLECTION"
    )

    # Google Drive 1-way mirror (Phase 3)
    google_drive_credentials_file: str = Field(default="", alias="GOOGLE_DRIVE_CREDENTIALS_FILE")
    google_drive_sync_folder_ids: str = Field(default="", alias="GOOGLE_DRIVE_SYNC_FOLDER_IDS")

    # Security & API server (Pre-Phase 4 Security Gate)
    open_notebook_encryption_key: str = Field(default="", alias="OPEN_NOTEBOOK_ENCRYPTION_KEY")
    myrag_app_password: str = Field(default="", alias="MYRAG_APP_PASSWORD")
    myrag_api_host: str = Field(default="127.0.0.1", alias="MYRAG_API_HOST")
    myrag_api_port: int = Field(default=5055, alias="MYRAG_API_PORT")
    cors_origins: str = Field(default="", alias="CORS_ORIGINS")
    myrag_remote_access_mode: str = Field(default="local_only", alias="MYRAG_REMOTE_ACCESS_MODE")
    myrag_cf_access_enabled: bool = Field(default=False, alias="MYRAG_CF_ACCESS_ENABLED")
    myrag_cf_access_team_domain: str = Field(default="", alias="MYRAG_CF_ACCESS_TEAM_DOMAIN")
    myrag_cf_access_aud: str = Field(default="", alias="MYRAG_CF_ACCESS_AUD")
    myrag_cf_access_allowed_emails: str = Field(default="", alias="MYRAG_CF_ACCESS_ALLOWED_EMAILS")
    myrag_rate_limit_rpm: int = Field(default=120, alias="MYRAG_RATE_LIMIT_RPM")
    myrag_chat_rate_limit_rpm: int = Field(default=30, alias="MYRAG_CHAT_RATE_LIMIT_RPM")

    @property
    def cf_allowed_emails_list(self) -> list[str]:
        """Configured lowercase allowlist of Cloudflare Access user emails."""
        return [
            em.strip().lower()
            for em in self.myrag_cf_access_allowed_emails.split(",")
            if em.strip()
        ]

    @property
    def gdrive_folder_ids_list(self) -> list[str]:
        """Configured non-empty Google Drive folder IDs."""
        return [fid.strip() for fid in self.google_drive_sync_folder_ids.split(",") if fid.strip()]

    @property
    def sqlite_path(self) -> Path:
        """Path to the local SQLite database file."""
        return self.myrag_index_dir / "myrag.sqlite"

    @property
    def duckdb_path(self) -> Path:
        """Path to the local DuckDB analytical database file (Phase 2)."""
        return self.myrag_index_dir / "myrag.duckdb"


@lru_cache(maxsize=1)
def get_settings() -> MyRAGSettings:
    """Return cached application settings instance."""
    return MyRAGSettings()


def clear_settings_cache() -> None:
    """Clear cached settings (intended for isolated unit/integration tests)."""
    get_settings.cache_clear()
