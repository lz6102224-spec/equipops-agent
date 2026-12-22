"""FastAPI application factory & lifespan wiring for EquipOps-Agent."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import sessionmaker

from backend.app.api.chat import router as chat_router
from backend.app.api.ops import router as ops_router
from backend.app.core.cache import CacheAndRateLimiter
from backend.app.core.config import Settings, get_settings
from backend.app.core.observability import TraceRecorder
from backend.app.db.checkpointer import open_checkpointer
from backend.app.db.session import create_all_tables, get_engine
from backend.app.graph.builder import build_agent_graph
from backend.app.llm.router import LLMRouter
from backend.app.mcp_client.gateway import ToolGateway


def create_app(
    settings: Settings | None = None,
    llm_router: LLMRouter | None = None,
    tool_gateway: ToolGateway | None = None,
) -> FastAPI:
    cfg = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        engine = get_engine(cfg.database_url)
        create_all_tables(engine)
        session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

        router_impl = llm_router or LLMRouter(cfg)
        gateway_impl = tool_gateway or ToolGateway(cfg, session_factory=session_factory)
        cache = CacheAndRateLimiter(cfg.redis_url, rate_limit_per_minute=cfg.rate_limit_per_minute)
        cache_backend = await cache.connect()
        trace_recorder = TraceRecorder(
            trace_db_path=cfg.resolved_trace_sqlite_path,
            langfuse_host=cfg.langfuse_host,
            langfuse_public_key=cfg.langfuse_public_key,
            langfuse_secret_key=cfg.langfuse_secret_key,
        )

        async with open_checkpointer(cfg) as (checkpointer, ckpt_backend):
            graph = build_agent_graph(
                llm_router=router_impl,
                tool_gateway=gateway_impl,
                settings=cfg,
                checkpointer=checkpointer,
            )
            app.state.settings = cfg
            app.state.engine = engine
            app.state.session_factory = session_factory
            app.state.llm_router = router_impl
            app.state.tool_gateway = gateway_impl
            app.state.cache = cache
            app.state.cache_backend = cache_backend
            app.state.trace_recorder = trace_recorder
            app.state.checkpointer_backend = ckpt_backend
            app.state.graph = graph
            try:
                yield
            finally:
                await cache.close()
                engine.dispose()

    app = FastAPI(
        title="EquipOps-Agent API",
        version="0.2.0",
        description="Industrial Equipment Intelligent O&M and Diagnosis Agent Gateway",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origin_list or ["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["Accept-Ranges", "Content-Range", "Content-Length", "Content-Disposition"],
    )
    app.include_router(ops_router)
    app.include_router(chat_router)
    return app


app = create_app()
