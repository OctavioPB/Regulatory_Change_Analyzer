import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.api.middleware.rate_limit import IngestRateLimitMiddleware
from src.api.routers import addendum, agents, alerts, applicability, audit, chat, contracts, cross_mapping, dashboard, documents, export, health, heatmap, ingestion, obligations, remediation, tasks, trends, users
from src.config import settings
from src.database import engine, init_db

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    await init_db()
    logger.info("API started")
    yield
    await engine.dispose()


app = FastAPI(
    title="Regulatory Change Analyzer",
    description="Automated monitoring and impact analysis of regulatory changes",
    version="0.1.0",
    lifespan=lifespan,
)

_origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins,
    # Browsers reject credentialed requests against a wildcard origin
    allow_credentials="*" not in _origins,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(
    IngestRateLimitMiddleware,
    max_requests=settings.ingest_rate_limit,
    window_seconds=60,
)

app.include_router(health.router)
app.include_router(alerts.router, prefix="/api/v1")
app.include_router(applicability.router, prefix="/api/v1")
app.include_router(remediation.router, prefix="/api/v1")
app.include_router(obligations.router, prefix="/api/v1")
app.include_router(contracts.router, prefix="/api/v1")
app.include_router(documents.router, prefix="/api/v1")
app.include_router(ingestion.router, prefix="/api/v1")
app.include_router(dashboard.router, prefix="/api/v1")
app.include_router(export.router, prefix="/api/v1")
app.include_router(audit.router, prefix="/api/v1")
app.include_router(tasks.router, prefix="/api/v1")
app.include_router(cross_mapping.router, prefix="/api/v1")
app.include_router(trends.router, prefix="/api/v1")
app.include_router(heatmap.router, prefix="/api/v1")
app.include_router(chat.router, prefix="/api/v1")
app.include_router(addendum.router, prefix="/api/v1")
app.include_router(agents.router, prefix="/api/v1")
app.include_router(users.router, prefix="/api/v1")
