import logging
import uuid
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from app.connectors.base import BaseConnector
from app.connectors.factory import create_connector
from app.core.config import settings
from app.core.security import (
    decrypt_secret,
    encrypt_secret,
    validate_connection_url,
)
from app.tools.postgres import AsyncSessionLocal, build_async_engine, engine, get_dialect_from_url

logger = logging.getLogger("copilot.services.connections")


def mask_connection_url(url: str) -> str:
    try:
        if (url or "").lower().startswith("duckdb://"):
            return url
        parsed = urlparse(url)
        if parsed.password:
            netloc = parsed.netloc.replace(f":{parsed.password}@", ":****@")
            return parsed._replace(netloc=netloc).geturl()
        return url
    except Exception:
        return "***"


class ConnectionManager:
    """Manages tenant-scoped SQL/DuckDB/MongoDB connections with encrypted URLs and SSRF validation."""

    def __init__(self):
        self._engines: Dict[str, AsyncEngine] = {"default": engine}
        self._urls: Dict[str, str] = {"default": settings.DATABASE_URL}

    @staticmethod
    def _cache_key(connection_id: str, tenant_id: str = "default") -> str:
        if connection_id == "default":
            return "default"
        return f"{tenant_id}:{connection_id}"

    async def get_connection_url(
        self, connection_id: Optional[str] = None, tenant_id: str = "default"
    ) -> str:
        cid = connection_id or "default"
        if cid == "default":
            return self._urls["default"]

        cache_key = self._cache_key(cid, tenant_id)
        if cache_key in self._urls:
            return self._urls[cache_key]

        from app.models.entities import DatabaseConnection

        async with AsyncSessionLocal() as session:
            stmt = select(DatabaseConnection).where(
                DatabaseConnection.id == cid,
                DatabaseConnection.tenant_id == tenant_id,
            )
            row = (await session.execute(stmt)).scalar_one_or_none()
            if not row:
                raise ValueError("Database connection not found or access denied.")

            decrypted_url = decrypt_secret(row.connection_url)
            validate_connection_url(decrypted_url)
            self._urls[cache_key] = decrypted_url
            return decrypted_url

    async def get_engine(
        self, connection_id: Optional[str] = None, tenant_id: str = "default"
    ) -> AsyncEngine:
        cid = connection_id or "default"
        if cid == "default":
            return self._engines["default"]

        cache_key = self._cache_key(cid, tenant_id)
        if cache_key in self._engines:
            return self._engines[cache_key]

        url = await self.get_connection_url(cid, tenant_id=tenant_id)
        dialect = get_dialect_from_url(url)
        if dialect in ("mongodb", "duckdb"):
            raise ValueError(f"Connection uses '{dialect}' connector rather than a SQLAlchemy engine.")

        eng = build_async_engine(url)
        self._engines[cache_key] = eng
        return eng

    async def get_connector(
        self, connection_id: Optional[str] = None, tenant_id: str = "default"
    ) -> BaseConnector:
        cid = connection_id or "default"
        url = await self.get_connection_url(cid, tenant_id=tenant_id)
        dialect = get_dialect_from_url(url)
        if dialect in ("mongodb", "duckdb"):
            return create_connector(url)

        eng = await self.get_engine(cid, tenant_id=tenant_id)
        return create_connector(url, fixed_engine=eng)

    async def get_dialect(
        self, connection_id: Optional[str] = None, tenant_id: str = "default"
    ) -> str:
        url = await self.get_connection_url(connection_id, tenant_id=tenant_id)
        return get_dialect_from_url(url)

    async def is_read_only(
        self, connection_id: Optional[str] = None, tenant_id: str = "default"
    ) -> bool:
        cid = connection_id or "default"
        if cid == "default":
            return not (settings.ALLOW_DEFAULT_DB_WRITES and not settings.is_production)

        from app.models.entities import DatabaseConnection

        async with AsyncSessionLocal() as session:
            row = (
                await session.execute(
                    select(DatabaseConnection).where(
                        DatabaseConnection.id == cid,
                        DatabaseConnection.tenant_id == tenant_id,
                    )
                )
            ).scalar_one_or_none()
            if not row:
                raise ValueError("Database connection not found or access denied.")
            return bool(row.read_only)

    async def update_connection(
        self,
        connection_id: str,
        tenant_id: str = "default",
        read_only: Optional[bool] = None,
        name: Optional[str] = None,
    ) -> Dict[str, Any]:
        if connection_id == "default":
            raise ValueError("Cannot modify the default workspace connection settings here.")
        from app.models.entities import DatabaseConnection

        async with AsyncSessionLocal() as session:
            async with session.begin():
                row = (
                    await session.execute(
                        select(DatabaseConnection).where(
                            DatabaseConnection.id == connection_id,
                            DatabaseConnection.tenant_id == tenant_id,
                        )
                    )
                ).scalar_one_or_none()
                if not row:
                    raise ValueError("Database connection not found or access denied.")
                if read_only is not None:
                    row.read_only = bool(read_only)
                if name is not None and name.strip():
                    row.name = name.strip()
                plain_url = decrypt_secret(row.connection_url)
                return {
                    "id": row.id,
                    "name": row.name,
                    "dialect": row.dialect,
                    "masked_url": mask_connection_url(plain_url),
                    "is_default": False,
                    "read_only": row.read_only,
                }

    async def get_session_maker(
        self, connection_id: Optional[str] = None, tenant_id: str = "default"
    ) -> async_sessionmaker:
        eng = await self.get_engine(connection_id, tenant_id=tenant_id)
        return async_sessionmaker(eng, class_=AsyncSession, expire_on_commit=False)

    async def test_connection(self, connection_url: str) -> Dict[str, Any]:
        try:
            validated_url = validate_connection_url(connection_url)
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}

        connector = create_connector(validated_url)
        try:
            return await connector.test_connection()
        finally:
            if hasattr(connector, "dispose"):
                await connector.dispose()

    async def list_connections(self, tenant_id: str = "default") -> List[Dict[str, Any]]:
        items: List[Dict[str, Any]] = [
            {
                "id": "default",
                "name": "Primary Workspace DB",
                "dialect": get_dialect_from_url(settings.DATABASE_URL),
                "masked_url": mask_connection_url(settings.DATABASE_URL),
                "is_default": True,
                "read_only": True,
            }
        ]
        try:
            from app.models.entities import DatabaseConnection

            async with AsyncSessionLocal() as session:
                rows = (
                    await session.execute(
                        select(DatabaseConnection).where(DatabaseConnection.tenant_id == tenant_id)
                    )
                ).scalars().all()
                for row in rows:
                    try:
                        plain_url = decrypt_secret(row.connection_url)
                        masked = mask_connection_url(plain_url)
                    except Exception:
                        masked = "***"
                    items.append(
                        {
                            "id": row.id,
                            "name": row.name,
                            "dialect": row.dialect,
                            "masked_url": masked,
                            "is_default": False,
                            "read_only": row.read_only,
                            "created_at": row.created_at.isoformat() if row.created_at else None,
                        }
                    )
        except Exception as e:
            logger.debug(f"Could not list stored connections: {e}")
        return items

    async def create_connection(
        self,
        name: str,
        connection_url: str,
        read_only: bool = True,
        tenant_id: str = "default",
        skip_test: bool = False,
    ) -> Dict[str, Any]:
        validated_url = validate_connection_url(connection_url)
        if not skip_test:
            test_res = await self.test_connection(validated_url)
            if not test_res["ok"]:
                raise ValueError(f"Connection test failed: {test_res['error']}")
            dialect = test_res["dialect"]
        else:
            dialect = get_dialect_from_url(validated_url)

        cid = f"conn_{uuid.uuid4().hex[:10]}"
        encrypted_url = encrypt_secret(validated_url)

        from app.models.entities import DatabaseConnection

        async with AsyncSessionLocal() as session:
            async with session.begin():
                record = DatabaseConnection(
                    id=cid,
                    tenant_id=tenant_id,
                    name=name,
                    dialect=dialect,
                    connection_url=encrypted_url,
                    read_only=read_only,
                )
                session.add(record)

        cache_key = self._cache_key(cid, tenant_id)
        self._urls[cache_key] = validated_url
        if dialect not in ("mongodb", "duckdb"):
            self._engines[cache_key] = build_async_engine(validated_url)

        return {
            "id": cid,
            "name": name,
            "dialect": dialect,
            "masked_url": mask_connection_url(validated_url),
            "is_default": False,
            "read_only": read_only,
        }

    async def delete_connection(self, connection_id: str, tenant_id: str = "default") -> bool:
        if connection_id == "default":
            raise ValueError("Cannot delete the default connection.")
        from pathlib import Path
        from app.models.entities import DatabaseConnection

        plain_url = None
        async with AsyncSessionLocal() as session:
            async with session.begin():
                row = (
                    await session.execute(
                        select(DatabaseConnection).where(
                            DatabaseConnection.id == connection_id,
                            DatabaseConnection.tenant_id == tenant_id,
                        )
                    )
                ).scalar_one_or_none()
                if not row:
                    return False
                try:
                    plain_url = decrypt_secret(row.connection_url)
                except Exception:
                    plain_url = None
                await session.delete(row)

        cache_key = self._cache_key(connection_id, tenant_id)
        eng = self._engines.pop(cache_key, None)
        self._urls.pop(cache_key, None)
        if eng:
            await eng.dispose()

        if plain_url and plain_url.lower().startswith("duckdb:///"):
            try:
                db_path = Path(plain_url[len("duckdb:///") :]).resolve()
                upload_root = Path(settings.UPLOAD_DIR).resolve()
                if upload_root in db_path.parents and db_path.exists():
                    db_path.unlink(missing_ok=True)
            except Exception as exc:
                logger.debug(f"DuckDB file cleanup skipped: {exc}")
        return True

    async def dispose_all(self):
        for _, eng in list(self._engines.items()):
            await eng.dispose()
        self._engines.clear()


connection_manager = ConnectionManager()
