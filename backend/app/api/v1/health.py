from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
import redis.asyncio as redis
from sqlalchemy import text
from app.core.config import settings
from app.core.security import AuthContext, get_current_auth
from app.gateway.gateway import gateway
from app.tools.postgres import engine

router = APIRouter()


@router.get("/health", tags=["System"])
async def health_check():
    db_ok = False
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
            db_ok = True
    except Exception:
        db_ok = False

    return {
        "status": "ok",
        "version": settings.VERSION,
        "model": settings.MODEL_NAME,
        "dialect": settings.DEFAULT_DIALECT,
        "database_connected": db_ok,
    }


@router.get("/health/ready", tags=["System"])
async def readiness_check():
    db_ok = False
    redis_ok = False

    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
            db_ok = True
    except Exception:
        db_ok = False

    try:
        r = redis.from_url(settings.REDIS_URL, socket_connect_timeout=1.0, socket_timeout=1.0)
        redis_ok = bool(await r.ping())
        await r.aclose()
    except Exception:
        redis_ok = False

    payload = {
        "status": "ready" if db_ok else "degraded",
        "database_connected": db_ok,
        "redis_connected": redis_ok,
    }
    if not db_ok:
        return JSONResponse(status_code=503, content=payload)
    return payload


@router.get("/health/metrics", tags=["System"])
async def service_metrics(auth: AuthContext = Depends(get_current_auth)):
    return {
        "tenant_id": auth.tenant_id,
        "token_usage": gateway.token_tracker.get_usage(),
    }
