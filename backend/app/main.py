from contextlib import asynccontextmanager
import logging
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from app.api.v1.router import api_router
from app.core.config import settings
from app.core.exceptions import setup_exception_handlers
from app.core.logging import setup_logging
from app.core.middleware import (
    AdvancedExceptionMiddleware,
    OptionalBearerAuthMiddleware,
    RateLimitingMiddleware,
)
from app.services.connection_manager import connection_manager
from app.tools.postgres import engine

setup_logging()
logger = logging.getLogger("copilot.main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.validate_production_settings()
    logger.info(f"Starting up {settings.PROJECT_NAME} (env={settings.ENVIRONMENT})...")
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception as e:
        logger.warning(f"Database connectivity check skipped/unavailable at startup: {e}")
    yield
    logger.info("Shutting down...")
    await connection_manager.dispose_all()


app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    lifespan=lifespan,
    docs_url=None if settings.is_production else "/docs",
    redoc_url=None if settings.is_production else "/redoc",
    openapi_url=None if settings.is_production else "/openapi.json",
)

origins = settings.cors_origins_list
allow_credentials = bool(origins and "*" not in origins)

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=allow_credentials,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
)
app.add_middleware(OptionalBearerAuthMiddleware)
app.add_middleware(AdvancedExceptionMiddleware)
app.add_middleware(RateLimitingMiddleware, rate_limit=settings.MAX_REQUESTS_PER_MINUTE)

setup_exception_handlers(app)

app.include_router(api_router, prefix=settings.API_V1_STR)
