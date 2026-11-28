from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Runtime configuration for the Python Agent Harness."""

    model_config = SettingsConfigDict(
        env_prefix="DOC_AGENT_",
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "doc-format-agent"
    host: str = "127.0.0.1"
    port: int = 8090

    # Existing Java document engine.
    java_base_url: str = "http://127.0.0.1:8080"
    java_internal_token: str = "dev-internal-token"
    java_timeout_seconds: float = 60.0

    # LangGraph / budget.
    max_steps: int = 12
    max_plan_rounds: int = 2
    token_budget: int = 120_000
    approval_high_threshold: int = 10
    approval_middle_threshold: int = 50

    # LLM planner / reflect. Pollinations is a free, no-key demo provider;
    # production should point this at DeepSeek, Doubao/Ark, or a local model.
    llm_enabled: bool = True
    llm_planner_enabled: bool = True
    llm_reflect_enabled: bool = True
    llm_reflect_every_step: bool = False
    llm_reflect_max_calls: int = 1
    llm_min_interval_seconds: float = 46.0
    llm_fallback_rule_planner: bool = True
    llm_provider: str = "pollinations"
    llm_base_url: str = "https://text.pollinations.ai/openai"
    llm_api_key: str = ""
    llm_model: str = "openai-fast"
    llm_timeout_seconds: float = 60.0
    llm_temperature: float = 0.1
    llm_max_tokens: int = 1200
    llm_max_retries: int = 1

    # Retrieval.
    vector_store: str = "memory"  # memory | pgvector
    postgres_dsn: str = "postgresql://docagent:docagent123@127.0.0.1:5432/doc_agent"
    embedding_provider: str = "hash"  # hash | openai
    embedding_dim: int = 256
    embedding_model: str = "text-embedding-3-small"
    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    rag_top_k: int = 5

    # Local persistence. The production deployment can replace this with PostgreSQL.
    data_dir: Path = BASE_DIR / "data"
    upload_dir: Path = BASE_DIR / "data" / "uploads"

    # MCP server.
    mcp_transport: str = "stdio"  # stdio | streamable-http
    mcp_host: str = "127.0.0.1"
    mcp_port: int = 8091


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    return settings
