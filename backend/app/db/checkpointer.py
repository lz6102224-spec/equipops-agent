"""Async persistent checkpointer factory supporting PostgreSQL 16 and SQLite."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from langgraph.checkpoint.memory import MemorySaver

from backend.app.core.config import Settings


@asynccontextmanager
async def open_checkpointer(settings: Settings) -> AsyncIterator[tuple[Any, str]]:
    """Yield `(checkpointer, backend_name)` and cleanly close underlying pools/connections."""
    url = (settings.database_url or "").strip()

    if url.startswith("postgresql"):
        from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

        # psycopg3 expects postgresql:// rather than SQLAlchemy's postgresql+psycopg://
        pg_url = url.replace("postgresql+psycopg://", "postgresql://", 1)
        async with AsyncPostgresSaver.from_conn_string(pg_url) as saver:
            await saver.setup()
            yield saver, "postgres"
        return

    if url.startswith("sqlite:///") and ":memory:" not in url:
        from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

        ckpt_path = settings.resolved_checkpoint_sqlite_path
        ckpt_path.parent.mkdir(parents=True, exist_ok=True)
        async with AsyncSqliteSaver.from_conn_string(str(ckpt_path)) as saver:
            await saver.setup()
            yield saver, "sqlite"
        return

    yield MemorySaver(), "memory"
