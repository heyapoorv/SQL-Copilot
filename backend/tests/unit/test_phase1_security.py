from datetime import datetime, timedelta, timezone
import jwt
import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.security import (
    decrypt_secret,
    encrypt_secret,
    sanitize_connection_error,
    validate_connection_url,
)
from app.main import app


def test_encrypt_decrypt_roundtrip(monkeypatch):
    monkeypatch.setattr(settings, "CONNECTION_ENCRYPTION_KEY", "unit-test-super-secret-passphrase")
    raw = "postgresql+asyncpg://user:secretpass@db.example.com:5432/analytics"
    encrypted = encrypt_secret(raw)
    assert encrypted.startswith("enc:")
    assert "secretpass" not in encrypted
    assert decrypt_secret(encrypted) == raw


def test_ssrf_blocks_metadata_and_private_ips(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "ALLOW_PRIVATE_DB_HOSTS", False)
    monkeypatch.setattr(settings, "ALLOW_SQLITE_CONNECTIONS", False)

    with pytest.raises(ValueError):
        validate_connection_url("postgresql+asyncpg://u:p@169.254.169.254:5432/db")

    with pytest.raises(ValueError):
        validate_connection_url("postgresql+asyncpg://u:p@metadata.google.internal:5432/db")

    with pytest.raises(ValueError):
        validate_connection_url("postgresql+asyncpg://u:p@10.0.0.5:5432/db")

    with pytest.raises(ValueError):
        validate_connection_url("sqlite+aiosqlite:///./local.db")


def test_sanitize_connection_error_masks_credentials():
    msg = "FATAL: could not connect to postgresql+asyncpg://alice:TopSecret123@db.internal:5432/app"
    sanitized = sanitize_connection_error(msg)
    assert "TopSecret123" not in sanitized
    assert "****:****@" in sanitized


def test_production_config_validation_fails_fast(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "API_AUTH_ENABLED", False)
    monkeypatch.setattr(settings, "CORS_ORIGINS", "*")
    monkeypatch.setattr(settings, "CONNECTION_ENCRYPTION_KEY", None)
    with pytest.raises(RuntimeError, match="Invalid production security configuration"):
        settings.validate_production_settings()


def test_jwt_auth_rbac_and_health_exempt(monkeypatch):
    monkeypatch.setattr(settings, "API_AUTH_ENABLED", True)
    monkeypatch.setattr(settings, "JWT_SECRET_KEY", "test-jwt-secret-key-at-least-32-bytes")
    monkeypatch.setattr(settings, "API_AUTH_TOKEN", None)

    client = TestClient(app)

    # Health remains accessible
    health = client.get("/api/v1/health")
    assert health.status_code == 200

    # Unauthenticated request rejected
    unauth = client.get("/api/v1/connections")
    assert unauth.status_code == 401

    # Viewer token can read connections, but cannot create connections (403 RBAC)
    viewer_token = jwt.encode(
        {
            "sub": "u1",
            "tenant_id": "tenant_a",
            "role": "viewer",
            "exp": datetime.now(timezone.utc) + timedelta(minutes=10),
        },
        settings.JWT_SECRET_KEY,
        algorithm="HS256",
    )
    ok_read = client.get("/api/v1/connections", headers={"Authorization": f"Bearer {viewer_token}"})
    assert ok_read.status_code == 200

    forbidden_create = client.post(
        "/api/v1/connections",
        json={"name": "test", "connection_url": "sqlite+aiosqlite:///./x.db"},
        headers={"Authorization": f"Bearer {viewer_token}"},
    )
    assert forbidden_create.status_code == 403


@pytest.mark.asyncio
async def test_connection_manager_tenant_isolation_and_encryption(monkeypatch, tmp_path):
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
    from app.models.base import Base
    from app.services import connection_manager as cm_module
    from app.services.connection_manager import ConnectionManager
    from app.tools.postgres import build_async_engine

    monkeypatch.setattr(settings, "CONNECTION_ENCRYPTION_KEY", "tenant-test-encryption-key")
    monkeypatch.setattr(settings, "ALLOW_SQLITE_CONNECTIONS", True)

    meta_db = build_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'meta.db'}")
    target_db = f"sqlite+aiosqlite:///{tmp_path / 'target.db'}"

    async with meta_db.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    test_session_maker = async_sessionmaker(meta_db, class_=AsyncSession, expire_on_commit=False)
    monkeypatch.setattr(cm_module, "AsyncSessionLocal", test_session_maker)

    mgr = ConnectionManager()
    created = await mgr.create_connection(
        name="Tenant A DB",
        connection_url=target_db,
        read_only=True,
        tenant_id="tenant_a",
    )
    cid = created["id"]

    # Tenant A sees the connection and can resolve its engine
    assert any(c["id"] == cid for c in await mgr.list_connections(tenant_id="tenant_a"))
    eng = await mgr.get_engine(cid, tenant_id="tenant_a")
    assert eng is not None

    # Tenant B cannot list, access, or delete Tenant A's connection
    assert all(c["id"] != cid for c in await mgr.list_connections(tenant_id="tenant_b"))
    with pytest.raises(ValueError, match="not found or access denied"):
        await mgr.get_engine(cid, tenant_id="tenant_b")
    assert await mgr.delete_connection(cid, tenant_id="tenant_b") is False

    await mgr.dispose_all()
    await meta_db.dispose()

