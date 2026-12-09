"""Runtime settings, all from environment variables (never from the repo)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]

RerankProvider = Literal["openrouter", "anthropic", "fake", "fake-timeout", "fake-error", "off"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SHELFWISE_", env_file=".env", extra="ignore")

    database_url: str = "postgresql://shelfwise:shelfwise@localhost:5432/shelfwise"

    # Retrieval
    retrieve_depth: int = 50  # candidates taken from each retriever before RRF
    candidates: int = 20  # results returned / sent to the reranker
    rrf_k: int = 60
    vector_exact: bool = True  # exact scan: deterministic; HNSW when the catalogue outgrows it

    # Rerank
    # openrouter (default, prompt rerank.v3) or anthropic (direct, prompt rerank.v1).
    # ADR-008, ADR-009.
    rerank_provider: RerankProvider = "openrouter"
    prompt_version: str = "rerank.v3"
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    prompts_dir: Path = REPO_ROOT / "prompts"
    rerank_timeout_s: float = 2.0

    # Cost control
    daily_budget_usd: float = 1.00

    # Abuse control
    rate_limit_per_minute: int = 30
    trust_proxy_headers: bool = False
    max_query_chars: int = 200

    # Data handling: query_log rows older than this are deleted by the retention job.
    log_retention_days: int = 30

    cors_origins: list[str] = ["http://localhost:3000"]

    # Read without the SHELFWISE_ prefix so the standard variable name works.
    anthropic_api_key: SecretStr | None = Field(default=None, validation_alias="ANTHROPIC_API_KEY")
    openrouter_api_key: SecretStr | None = Field(
        default=None, validation_alias="OPENROUTER_API_KEY"
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
