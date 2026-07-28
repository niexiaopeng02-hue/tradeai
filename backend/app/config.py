from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    app_name: str = "TradeAI"
    database_url: str = "sqlite+aiosqlite:///./tradeai.db"
    ai_mode: str = "mock"
    llm_provider: str = "openai-compatible"
    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    openai_model: str = "gpt-4.1-mini"
    embedding_model: str = "text-embedding-3-small"
    embedding_dimensions: int = 1536
    llm_timeout_seconds: float = 30
    secret_key: str = "change-me"
    vector_store: str = "chroma"
    rag_min_match_score: float = 0.35
    chroma_path: str = "vector_db/chroma"
    knowledge_upload_dir: str = "uploads/knowledge"
    gmail_client_id: str = ""
    gmail_client_secret: str = ""
    gmail_redirect_uri: str = "http://localhost:8080/api/email/oauth/gmail/callback"
    frontend_url: str = "http://localhost:8080"
    outlook_client_id: str = ""
    outlook_client_secret: str = ""
    outlook_tenant: str = "common"
    email_sync_max_messages: int = 50
    email_sync_ai_max_messages: int = 5
    email_sync_lookback_days: int = 30
    email_inquiry_filter_enabled: bool = True
    email_auto_sync_enabled: bool = False
    email_auto_sync_interval_seconds: int = 300
    ai_retry_batch_size: int = 3
    email_attachment_max_bytes: int = 10 * 1024 * 1024
    email_upload_dir: str = "uploads/email"
    environment: str = "development"
    demo_mode: bool = True
    allowed_origins: str = "http://localhost:5173,http://localhost:8080"
    rate_limit_per_minute: int = 120
    login_attempts_per_minute: int = 8
    upload_max_bytes: int = 15 * 1024 * 1024
    migration_version: str = "007"
    debug: bool = False

    @property
    def allowed_origins_list(self) -> list[str]:
        return [item.strip() for item in self.allowed_origins.split(",") if item.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
