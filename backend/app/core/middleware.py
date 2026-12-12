from collections import OrderedDict
import logging
import time
import uuid
from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
import redis.asyncio as redis
from starlette.middleware.base import BaseHTTPMiddleware
from app.core.config import settings
from app.core.logging import request_id_var
from app.core.security import authenticate_bearer_token

logger = logging.getLogger("copilot.core.middleware")


class AdvancedExceptionMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
        request.state.request_id = request_id
        token = request_id_var.set(request_id)
        try:
            response = await call_next(request)
            response.headers["X-Request-ID"] = request_id
            return response
        except Exception as e:
            logger.error(f"Unhandled Exception [request_id={request_id}]: {e}", exc_info=True)
            detail = str(e) if not settings.is_production else "An unexpected internal error occurred."
            return JSONResponse(
                status_code=500,
                content={
                    "success": False,
                    "error": "Internal Server Error",
                    "detail": detail,
                    "request_id": request_id,
                },
                headers={"X-Request-ID": request_id},
            )
        finally:
            request_id_var.reset(token)


class RateLimitingMiddleware(BaseHTTPMiddleware):
    """Redis-backed fixed-window rate limiter with bounded in-memory fallback."""

    def __init__(self, app, rate_limit: int = 60, max_local_clients: int = 2048):
        super().__init__(app)
        self.rate_limit = rate_limit
        self.max_local_clients = max_local_clients
        self.clients: OrderedDict[str, list[float]] = OrderedDict()
        try:
            self._redis = redis.from_url(settings.REDIS_URL, socket_connect_timeout=1.0, socket_timeout=1.0)
        except Exception:
            self._redis = None

    @staticmethod
    def _extract_client_ip(request: Request) -> str:
        forwarded_for = request.headers.get("X-Forwarded-For", "").strip()
        if forwarded_for:
            return forwarded_for.split(",")[0].strip()
        return request.client.host if request.client else "unknown"

    async def _is_rate_limited_redis(self, client_ip: str) -> bool | None:
        if self._redis is None:
            return None
        try:
            bucket = int(time.time() // 60)
            key = f"rl:{client_ip}:{bucket}"
            count = await self._redis.incr(key)
            if count == 1:
                await self._redis.expire(key, 65)
            return count > self.rate_limit
        except Exception:
            return None

    def _is_rate_limited_local(self, client_ip: str) -> bool:
        now = time.time()
        timestamps = [t for t in self.clients.get(client_ip, []) if now - t < 60]
        if len(timestamps) >= self.rate_limit:
            self.clients[client_ip] = timestamps
            self.clients.move_to_end(client_ip)
            return True
        timestamps.append(now)
        self.clients[client_ip] = timestamps
        self.clients.move_to_end(client_ip)
        while len(self.clients) > self.max_local_clients:
            self.clients.popitem(last=False)
        return False

    async def dispatch(self, request: Request, call_next):
        client_ip = self._extract_client_ip(request)
        limited = await self._is_rate_limited_redis(client_ip)
        if limited is None:
            limited = self._is_rate_limited_local(client_ip)

        if limited:
            logger.warning(f"Rate limit exceeded for IP: {client_ip}")
            return JSONResponse(
                status_code=429,
                content={
                    "success": False,
                    "error": "Too Many Requests",
                    "detail": "Rate limit exceeded. Try again later.",
                },
            )
        return await call_next(request)


class OptionalBearerAuthMiddleware(BaseHTTPMiddleware):
    """Enforces Bearer JWT/static token auth when API_AUTH_ENABLED=true or in production."""

    DEV_EXEMPT_PATHS = {
        "/api/v1/health",
        "/api/v1/health/ready",
        "/api/v1/auth/login",
        "/api/v1/auth/register",
        "/docs",
        "/redoc",
        "/openapi.json",
    }
    PROD_EXEMPT_PATHS = {
        "/api/v1/health",
        "/api/v1/health/ready",
        "/api/v1/auth/login",
        "/api/v1/auth/register",
    }

    async def dispatch(self, request: Request, call_next):
        auth_required = settings.API_AUTH_ENABLED or settings.is_production
        if not auth_required or request.method == "OPTIONS":
            return await call_next(request)

        exempt = self.PROD_EXEMPT_PATHS if settings.is_production else self.DEV_EXEMPT_PATHS
        if request.url.path in exempt:
            return await call_next(request)

        auth_header = request.headers.get("Authorization", "")
        if not auth_header.startswith("Bearer "):
            return JSONResponse(
                status_code=401,
                content={"success": False, "error": "Unauthorized", "detail": "Invalid or missing bearer token."},
            )

        token = auth_header[7:].strip()
        try:
            request.state.auth = authenticate_bearer_token(token)
        except HTTPException as exc:
            return JSONResponse(
                status_code=exc.status_code,
                content={"success": False, "error": "Unauthorized", "detail": exc.detail},
            )

        return await call_next(request)
