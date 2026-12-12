import logging
from typing import Any, Dict, Optional
from sqlalchemy.ext.asyncio import AsyncEngine
from app.connectors.sql_connector import SQLAlchemyConnector
from app.services.connection_manager import connection_manager

logger = logging.getLogger("copilot.tools.inspector")


class PostgresInspector:
    """Inspects database schema across SQL (Postgres/MySQL/SQLite/DuckDB) and MongoDB connectors."""

    def __init__(self, db_engine: Optional[AsyncEngine] = None):
        self._fixed_engine = db_engine

    async def inspect_schema(
        self,
        schema: Optional[str] = None,
        connection_id: Optional[str] = None,
        tenant_id: str = "default",
        include_samples: bool = True,
    ) -> Dict[str, Any]:
        if self._fixed_engine is not None:
            connector = SQLAlchemyConnector(
                str(self._fixed_engine.url), fixed_engine=self._fixed_engine
            )
            return await connector.inspect_schema(schema=schema, include_samples=include_samples)

        connector = await connection_manager.get_connector(connection_id, tenant_id=tenant_id)
        return await connector.inspect_schema(schema=schema, include_samples=include_samples)
