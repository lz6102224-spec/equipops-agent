"""Application settings loaded from environment / .env file."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Database & cache
    database_url: str = "postgresql+psycopg://equipops:equipops@localhost:5432/equipops"
    checkpoint_sqlite_path: str = "./data/cache/checkpoints.db"
    redis_url: str = "redis://localhost:6379/0"

    # Dual-model routing (OpenAI-compatible APIs)
    # "auto": use live LLM when real API key is set, else deterministic offline mock engine
    llm_mode: Literal["auto", "mock", "live"] = "auto"

    llm_main_base_url: str = "https://api.deepseek.com/v1"
    llm_main_api_key: str = ""
    llm_main_model: str = "deepseek-chat"

    llm_fast_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    llm_fast_api_key: str = ""
    llm_fast_model: str = "qwen-turbo"

    # HITL approval token security
    approval_token_secret: str = "change-me-in-production-equipops-secret"
    approval_token_ttl_seconds: int = 1800

    # External rag-maintenance-qa bridge (optional; falls back to sample mode if empty)
    rag_repo_path: str = ""
    rag_bbox_cache_db: str = "./data/cache/chunk_bboxes.db"

    # MCP server endpoints & client behavior
    mcp_transport_mode: Literal["inprocess", "http"] = "inprocess"
    mcp_tool_timeout_seconds: float = 15.0
    rag_mcp_url: str = "http://127.0.0.1:8001/mcp"
    ops_mcp_url: str = "http://127.0.0.1:8002/mcp"

    # Gateway limits & CORS
    rate_limit_per_minute: int = 60
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Langfuse observability (Week 4)
    trace_sqlite_path: str = "./data/cache/traces.db"
    langfuse_host: str = "http://localhost:3000"
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""

    @property
    def resolved_rag_repo_path(self) -> Path | None:
        if not self.rag_repo_path or not self.rag_repo_path.strip():
            return None
        return Path(self.rag_repo_path).expanduser().resolve()

    @property
    def resolved_bbox_cache_db(self) -> Path:
        return Path(self.rag_bbox_cache_db).expanduser().resolve()

    @property
    def resolved_checkpoint_sqlite_path(self) -> Path:
        return Path(self.checkpoint_sqlite_path).expanduser().resolve()

    @property
    def resolved_trace_sqlite_path(self) -> Path:
        return Path(self.trace_sqlite_path).expanduser().resolve()

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
