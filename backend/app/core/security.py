import base64
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import ipaddress
import logging
import os
from pathlib import Path
import re
import socket
from dataclasses import dataclass
from typing import Callable, Optional, Set
from urllib.parse import urlparse

import jwt
from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException, Request, status
from sqlalchemy.engine import make_url

from app.core.config import settings

logger = logging.getLogger("copilot.core.security")

ALLOWED_ROLES: Set[str] = {"admin", "analyst", "viewer"}
ALLOWED_DB_DRIVERS: Set[str] = {
    "postgresql",
    "postgresql+asyncpg",
    "postgresql+psycopg",
    "mysql",
    "mysql+aiomysql",
    "mysql+pymysql",
    "sqlite",
    "sqlite+aiosqlite",
    "duckdb",
    "mongodb",
    "mongodb+srv",
}
BLOCKED_METADATA_HOSTS: Set[str] = {
    "169.254.169.254",
    "100.100.100.200",
    "metadata.google.internal",
    "metadata.goog",
    "metadata",
}
_URL_CRED_PATTERN = re.compile(r"([a-zA-Z0-9+.-]+://)([^:@/\s]+):([^@/\s]+)@")
_DEV_FALLBACK_JWT_SECRET = "dev-only-insecure-jwt-secret-change-in-prod"


@dataclass(frozen=True)
class AuthContext:
    user_id: str
    tenant_id: str
    role: str
    auth_type: str = "dev"
    email: Optional[str] = None
    is_superuser: bool = False


def effective_jwt_secret() -> Optional[str]:
    if settings.JWT_SECRET_KEY:
        return settings.JWT_SECRET_KEY
    if not settings.is_production:
        return _DEV_FALLBACK_JWT_SECRET
    return None


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 120_000)
    return f"pbkdf2_sha256${base64.b64encode(salt).decode()}${base64.b64encode(digest).decode()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algo, salt_b64, digest_b64 = stored_hash.split("$", 2)
        if algo != "pbkdf2_sha256":
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(digest_b64)
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 120_000)
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def create_access_token(
    user_id: str,
    tenant_id: str = "default",
    role: str = "analyst",
    email: Optional[str] = None,
    is_superuser: bool = False,
) -> str:
    secret = effective_jwt_secret()
    if not secret:
        raise RuntimeError("JWT_SECRET_KEY must be configured in production.")
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user_id,
        "tenant_id": tenant_id,
        "role": role if role in ALLOWED_ROLES else "analyst",
        "email": email,
        "is_superuser": bool(is_superuser),
        "iat": now,
        "exp": now + timedelta(minutes=settings.JWT_EXPIRY_MINUTES),
    }
    return jwt.encode(payload, secret, algorithm=settings.JWT_ALGORITHM)


def authenticate_bearer_token(token: str) -> AuthContext:
    """Validate a Bearer token via constant-time static token check or HS256 JWT."""
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing bearer token.",
        )

    expected_static = settings.API_AUTH_TOKEN
    if expected_static and hmac.compare_digest(token, expected_static):
        return AuthContext(
            user_id="service-admin",
            tenant_id="default",
            role="admin",
            auth_type="static_token",
            is_superuser=True,
        )

    secret = effective_jwt_secret()
    if secret:
        try:
            payload = jwt.decode(
                token,
                secret,
                algorithms=[settings.JWT_ALGORITHM],
                options={"require": ["exp", "sub"]},
            )
            role = str(payload.get("role", "analyst")).lower()
            if role not in ALLOWED_ROLES:
                role = "viewer"
            tenant_id = str(payload.get("tenant_id") or "default").strip() or "default"
            user_id = str(payload["sub"]).strip()
            if not user_id:
                raise ValueError("Empty JWT subject")
            return AuthContext(
                user_id=user_id,
                tenant_id=tenant_id,
                role=role,
                auth_type="jwt",
                email=payload.get("email"),
                is_superuser=bool(payload.get("is_superuser", False)),
            )
        except (jwt.PyJWTError, ValueError) as exc:
            logger.warning(f"JWT authentication failed: {exc}")
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired bearer token.",
            )

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid bearer token.",
    )


def get_current_auth(request: Request) -> AuthContext:
    """FastAPI dependency returning verified AuthContext (or local dev context when auth disabled)."""
    cached = getattr(request.state, "auth", None)
    if isinstance(cached, AuthContext):
        return cached

    auth_required = settings.API_AUTH_ENABLED or settings.is_production
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        token = auth_header[7:].strip()
        ctx = authenticate_bearer_token(token)
        request.state.auth = ctx
        return ctx

    if auth_required:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing bearer token.",
        )

    dev_ctx = AuthContext(
        user_id="local-dev",
        tenant_id="default",
        role="admin",
        auth_type="dev",
        is_superuser=True,
    )
    request.state.auth = dev_ctx
    return dev_ctx


def require_roles(*allowed_roles: str) -> Callable[[Request], AuthContext]:
    """Dependency enforcing RBAC on protected endpoints."""
    allowed = {r.lower() for r in allowed_roles}

    def _dependency(request: Request) -> AuthContext:
        ctx = get_current_auth(request)
        if ctx.role.lower() not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions for this operation.",
            )
        return ctx

    return _dependency


def is_super_admin_email(email: Optional[str]) -> bool:
    """Returns True if email matches the configured platform super-admin account."""
    target = (settings.SUPER_ADMIN_EMAIL or "").strip().lower()
    return bool(target and email and email.strip().lower() == target)


def require_superuser() -> Callable[[Request], AuthContext]:
    """Dependency enforcing platform-wide super-admin privileges."""

    def _dependency(request: Request) -> AuthContext:
        ctx = get_current_auth(request)
        if not (ctx.is_superuser or is_super_admin_email(ctx.email)):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Platform super-admin privileges are required.",
            )
        return ctx

    return _dependency


def _get_fernet() -> Optional[Fernet]:
    raw_key = (settings.CONNECTION_ENCRYPTION_KEY or "").strip()
    if not raw_key:
        return None
    try:
        return Fernet(raw_key.encode("utf-8"))
    except Exception:
        derived = base64.urlsafe_b64encode(hashlib.sha256(raw_key.encode("utf-8")).digest())
        return Fernet(derived)


def encrypt_secret(plaintext: str) -> str:
    """Encrypts a connection string with Fernet when CONNECTION_ENCRYPTION_KEY is configured."""
    if not plaintext:
        return plaintext
    fernet = _get_fernet()
    if fernet is None:
        if settings.is_production:
            raise RuntimeError("CONNECTION_ENCRYPTION_KEY must be set in production.")
        logger.warning("CONNECTION_ENCRYPTION_KEY is unset; storing connection URL unencrypted in development.")
        return plaintext
    token = fernet.encrypt(plaintext.encode("utf-8")).decode("utf-8")
    return f"enc:{token}"


def decrypt_secret(stored: str) -> str:
    """Decrypts an encrypted connection string ('enc:...') or returns legacy plaintext."""
    if not stored or not stored.startswith("enc:"):
        return stored
    fernet = _get_fernet()
    if fernet is None:
        raise RuntimeError("CONNECTION_ENCRYPTION_KEY is required to decrypt stored connections.")
    token = stored[4:].encode("utf-8")
    try:
        return fernet.decrypt(token).decode("utf-8")
    except InvalidToken as exc:
        raise RuntimeError("Failed to decrypt stored database connection URL.") from exc


def sanitize_connection_error(message: object) -> str:
    """Redacts embedded URL credentials from error messages."""
    return _URL_CRED_PATTERN.sub(r"\1****:****@", str(message))


def _is_blocked_ip(ip_obj: ipaddress._BaseAddress, allow_private: bool) -> bool:
    if ip_obj.is_link_local or ip_obj.is_multicast or ip_obj.is_unspecified:
        return True
    if str(ip_obj) in BLOCKED_METADATA_HOSTS:
        return True
    if not allow_private and (ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_reserved):
        return True
    return False


def _validate_network_host(host: Optional[str]) -> None:
    clean_host = (host or "").strip().lower()
    if not clean_host:
        raise ValueError("Database host is required.")
    if clean_host in BLOCKED_METADATA_HOSTS or clean_host.endswith(".internal"):
        raise ValueError("Target database host is blocked for security reasons.")

    allow_private = settings.ALLOW_PRIVATE_DB_HOSTS

    try:
        ip_obj = ipaddress.ip_address(clean_host.strip("[]"))
        if _is_blocked_ip(ip_obj, allow_private=allow_private):
            raise ValueError("Target database IP address is not allowed.")
        return
    except ValueError as exc:
        if "not allowed" in str(exc):
            raise

    try:
        infos = socket.getaddrinfo(clean_host, None)
        for info in infos:
            addr = info[4][0].split("%")[0]
            ip_obj = ipaddress.ip_address(addr)
            if _is_blocked_ip(ip_obj, allow_private=allow_private):
                raise ValueError("Target database host resolves to a restricted IP address.")
    except socket.gaierror:
        pass


def validate_connection_url(connection_url: str) -> str:
    """Validates dialect allowlist and blocks SSRF targets across SQL, DuckDB, and MongoDB."""
    raw = (connection_url or "").strip()
    if not raw:
        raise ValueError("Connection URL cannot be empty.")

    lower = raw.lower()
    if lower.startswith("mongodb://") or lower.startswith("mongodb+srv://"):
        parsed = urlparse(raw)
        hosts_part = parsed.hostname
        if not hosts_part and parsed.netloc:
            netloc_no_auth = parsed.netloc.rsplit("@", 1)[-1]
            first_host = netloc_no_auth.split(",")[0].split(":")[0]
            hosts_part = first_host
        _validate_network_host(hosts_part)
        return raw

    if lower.startswith("duckdb:///") or lower == "duckdb:///:memory:":
        if settings.is_production and lower != "duckdb:///:memory:":
            raw_path = raw[len("duckdb:///") :]
            resolved = Path(raw_path).resolve()
            upload_root = Path(settings.UPLOAD_DIR).resolve()
            if upload_root not in resolved.parents and resolved != upload_root:
                raise ValueError("DuckDB paths outside the managed upload directory are disabled in production.")
        return raw

    try:
        parsed_sa = make_url(raw)
    except Exception as exc:
        raise ValueError("Invalid database connection URL format.") from exc

    driver = parsed_sa.drivername.lower()
    if driver not in ALLOWED_DB_DRIVERS:
        raise ValueError(f"Unsupported database driver '{driver}'.")

    if driver.startswith("sqlite"):
        if settings.is_production or not settings.ALLOW_SQLITE_CONNECTIONS:
            raise ValueError("SQLite connections are disabled in this environment.")
        return raw

    _validate_network_host(parsed_sa.host)
    return raw
