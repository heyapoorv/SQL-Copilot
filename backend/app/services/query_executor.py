import logging
from typing import Any, Dict, Optional
from app.core.config import settings
from app.services.connection_manager import connection_manager

logger = logging.getLogger("copilot.services.executor")


class QueryExecutorService:
    """Executes validated read-only queries across PostgreSQL, MySQL, SQLite, DuckDB, and MongoDB."""

    def __init__(self):
        self.timeout = getattr(settings, "QUERY_TIMEOUT_SECONDS", 15)
        self.max_rows = getattr(settings, "MAX_ROWS", 100)

    async def execute_query(
        self,
        sql: str,
        connection_id: Optional[str] = None,
        dialect: Optional[str] = None,
        validate_safety: bool = True,
        tenant_id: str = "default",
    ) -> Dict[str, Any]:
        connector = await connection_manager.get_connector(connection_id, tenant_id=tenant_id)

        if validate_safety:
            check = connector.validate(sql, valid_schema=None, strict_mode=False)
            if not check["valid"]:
                raise ValueError("; ".join(check["errors"]) or "Unsafe query rejected.")

        logger.info(
            f"Executing query (dialect={connector.dialect}, timeout={self.timeout}s, max_rows={self.max_rows})."
        )
        return await connector.execute(sql, timeout=self.timeout, max_rows=self.max_rows)
