"""FastAPI application entry point."""
from __future__ import annotations

from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded

from configs.logging_config import configure_logging
from configs.settings import get_settings
from api.routes.auth import router as auth_router
from api.routes.workflow import router as workflow_router
from api.routes.knowledge import router as knowledge_router
from api.websocket import router as ws_router
from api.schemas import HealthResponse

configure_logging()
logger = structlog.get_logger(__name__)

# ── Rate limiter (module-level so routes can import it) ───────────────────────
limiter = Limiter(key_func=get_remote_address, default_limits=["200/minute"])


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    logger.info("app.starting", env=settings.app_env)

    # Initialize connections
    from memory.redis_memory import get_redis_memory
    from memory.neo4j_memory import get_neo4j_memory
    from kafka.producer import get_producer
    from kafka.admin import ensure_topics
    from db.session import create_tables

    await get_redis_memory()
    await get_neo4j_memory()
    await get_producer()
    await ensure_topics()
    await create_tables()  # idempotent — Alembic handles migrations in prod

    # OpenTelemetry
    from monitoring.tracing_otel import setup_otel
    setup_otel(app)

    # LangSmith tracing
    if settings.langsmith_api_key:
        import os
        os.environ["LANGCHAIN_TRACING_V2"] = "true"
        os.environ["LANGCHAIN_API_KEY"] = settings.langsmith_api_key
        os.environ["LANGCHAIN_PROJECT"] = settings.langsmith_project
        logger.info("langsmith.enabled", project=settings.langsmith_project)

    logger.info("app.ready")
    yield

    logger.info("app.shutting_down")
    from memory.redis_memory import _memory
    if _memory:
        await _memory.disconnect()
    from memory.neo4j_memory import _neo4j_memory
    if _neo4j_memory:
        await _neo4j_memory.disconnect()
    from kafka.producer import _producer
    if _producer:
        await _producer.stop()
    from db.session import get_engine
    await get_engine().dispose()


app = FastAPI(
    title="Autonomous Multi-Agent Workflow Platform",
    description=(
        "Production-grade AI platform where specialized agents autonomously "
        "orchestrate complex enterprise workflows via LangGraph + Kafka."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

# ── Rate limiting ─────────────────────────────────────────────────────────────
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# ── CORS — no wildcard with credentials ──────────────────────────────────────
settings = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept"],
)

# ── Prometheus instrumentation ────────────────────────────────────────────────
from prometheus_fastapi_instrumentator import Instrumentator
Instrumentator().instrument(app).expose(app)

# ── Routers ───────────────────────────────────────────────────────────────────
# All REST routes are versioned under /api/v1 so we can introduce /api/v2 without
# breaking existing integrations. WebSocket stays unversioned — clients negotiate
# the protocol via message schema, not URL.
app.include_router(auth_router, prefix="/api/v1")
app.include_router(workflow_router, prefix="/api/v1")
app.include_router(knowledge_router, prefix="/api/v1")
app.include_router(ws_router)


@app.get("/health", response_model=HealthResponse, tags=["Health"])
async def health_check() -> HealthResponse:
    components: dict[str, str] = {}

    try:
        from memory.redis_memory import get_redis_memory
        redis = await get_redis_memory()
        await redis._client.ping()
        components["redis"] = "ok"
    except Exception as e:
        components["redis"] = f"error: {e}"

    try:
        from memory.neo4j_memory import get_neo4j_memory
        neo4j = await get_neo4j_memory()
        async with neo4j._driver.session() as s:
            await s.run("RETURN 1")
        components["neo4j"] = "ok"
    except Exception as e:
        components["neo4j"] = f"error: {e}"

    try:
        from kafka.producer import get_producer
        await get_producer()
        components["kafka"] = "ok"
    except Exception as e:
        components["kafka"] = f"error: {e}"

    try:
        from db.session import get_engine
        async with get_engine().connect() as conn:
            await conn.execute(__import__("sqlalchemy").text("SELECT 1"))
        components["postgres"] = "ok"
    except Exception as e:
        components["postgres"] = f"error: {e}"

    overall = "ok" if all(v == "ok" for v in components.values()) else "degraded"
    return HealthResponse(status=overall, components=components)
