import logging
from pathlib import Path
from typing import Literal

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Database
    database_url: str = "postgresql+asyncpg://rca_user:rca_pass@localhost:5432/regulatory_db"
    database_url_sync: str = "postgresql://rca_user:rca_pass@localhost:5432/regulatory_db"

    # LLM — "anthropic" (Claude API), "ollama" (local models such as Qwen / Gemma) or "gemini"
    # (Gemini API free tier, public radar only: ADR-007)
    llm_provider: Literal["anthropic", "ollama", "gemini"] = "anthropic"
    anthropic_api_key: str = ""
    # Claude model id, an Ollama tag (e.g. "qwen3:4b-instruct-2507-q4_K_M") or an exact Gemini model id
    llm_model: str = "claude-opus-5-5"
    ollama_url: str = "http://localhost:11434"
    ollama_num_ctx: int = 32768       # Ollama defaults to 4096, too small for agent transcripts
    ollama_timeout_s: float = 900.0   # large local models can be slow on partial GPU offload
    gemini_api_key: str = ""
    gemini_url: str = "https://generativelanguage.googleapis.com/v1beta"

    @property
    def llm_enabled(self) -> bool:
        """Whether LLM features run for real (else they use their no-LLM fallbacks)."""
        if self.llm_provider == "ollama":
            return True
        if self.llm_provider == "gemini":
            return bool(self.gemini_api_key)
        return bool(self.anthropic_api_key)

    # Public regulatory radar (ADR-004 to ADR-010). RADAR_MODE marks the radar process: it holds
    # public data only, so it is the only process allowed to use a free-tier provider.
    radar_mode: bool = False
    radar_window_days: int = 7               # every run re-reads the last N days (catch-up, ADR-005)
    radar_max_model_requests: int = 150      # hard budget per run (ADR-007)
    radar_max_turns: int = 6                 # agent turns per item (ADR-008)
    radar_prompt_version: str = "radar-v1"
    radar_site_dir: Path = Path("./site")
    radar_site_url: str = ""                 # public base URL, for the RSS feed
    radar_heartbeat_url: str = ""            # external dead-man's switch, pinged after each run
    radar_pause_s: float = 1.0               # between requests to the same host
    radar_stale_hours: int = 36              # the site warns when the last run is older

    @model_validator(mode="after")
    def gemini_only_in_radar(self) -> "Settings":
        # Free-tier content is used by the provider to improve its products: no contract text may
        # ever reach it, so only the radar process (public data, its own database) may select it.
        if self.llm_provider == "gemini" and not self.radar_mode:
            raise ValueError("LLM_PROVIDER=gemini is allowed only with RADAR_MODE=true (ADR-007)")
        return self

    # Storage
    data_dir: Path = Path("./data")
    raw_dir: Path = Path("./data/raw")
    processed_dir: Path = Path("./data/processed")
    contracts_dir: Path = Path("./data/contracts")
    cache_dir: Path = Path("./data/cache")
    evidence_dir: Path = Path("./data/evidence")     # ADR-002 remediation evidence, stored by SHA-256

    # Task queue
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/0"
    celery_result_backend: str = "redis://localhost:6379/1"

    # Embeddings (src/mapping/embedder.py). bge-m3 via Ollama: multilingual es/en, 1024 dims.
    # EMBEDDING_DIM is the pgvector column size: changing model/dim needs `alembic upgrade head`
    # and `python scripts/reembed.py`. For the [ml] extra: sentence-transformers +
    # all-MiniLM-L6-v2 + 384 (English-only).
    embedding_provider: Literal["ollama", "sentence-transformers", "none"] = "ollama"
    embedding_model: str = "bge-m3"
    embedding_dim: int = 1024

    # Scraping
    scrape_interval_hours: int = 24

    # Application
    app_env: str = "development"
    log_level: str = "INFO"
    secret_key: str = "change-this-in-production"
    # SQL echo is very noisy and slows every request — opt-in only
    db_echo: bool = False
    # Comma-separated list of allowed CORS origins ("*" = any, without credentials)
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Max upload size for contract files (bytes)
    max_upload_bytes: int = 20 * 1024 * 1024

    # RBAC — JSON map of {"api-key": "role"}, empty = dev mode (admin)
    api_keys: str = "{}"

    # Task manager integration
    jira_base_url: str = ""          # e.g. https://yourorg.atlassian.net
    jira_email: str = ""
    jira_api_token: str = ""
    jira_project_key: str = "COMP"
    asana_access_token: str = ""
    asana_project_gid: str = ""
    task_manager: str = "none"       # "jira" | "asana" | "none"

    # Rate limiting (requests per minute per IP on ingest endpoints)
    ingest_rate_limit: int = 10

    @field_validator("data_dir", "raw_dir", "processed_dir", "contracts_dir", "cache_dir", "evidence_dir",
                     mode="after")
    @classmethod
    def ensure_dir_exists(cls, v: Path) -> Path:
        v.mkdir(parents=True, exist_ok=True)
        return v


settings = Settings()

logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s  %(name)s  %(levelname)s  %(message)s",
)
