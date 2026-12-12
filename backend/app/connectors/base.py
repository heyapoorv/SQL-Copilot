from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional


class BaseConnector(ABC):
    """Unified interface for SQL and NoSQL database engines."""

    dialect: str = "postgresql"

    @abstractmethod
    async def test_connection(self) -> Dict[str, Any]:
        """Verify database reachability."""

    @abstractmethod
    async def inspect_schema(
        self,
        schema: Optional[str] = None,
        include_samples: bool = True,
    ) -> Dict[str, Any]:
        """Return normalized table/collection metadata with optional column value samples."""

    @abstractmethod
    def validate(
        self,
        query: str,
        valid_schema: Optional[Dict[str, List[str]]] = None,
        strict_mode: bool = True,
        allow_writes: bool = False,
    ) -> Dict[str, Any]:
        """Deterministically validate query safety for the target engine."""

    @abstractmethod
    async def execute(
        self,
        query: str,
        timeout: int = 15,
        max_rows: int = 100,
    ) -> Dict[str, Any]:
        """Execute a validated read-only query and return {columns, rows, metadata}."""

    @abstractmethod
    async def get_sample_data(
        self,
        table_name: str,
        limit: int = 50,
        schema_name: Optional[str] = None,
        timeout: int = 15,
    ) -> Dict[str, Any]:
        """Return a bounded sample of rows from the specified table or collection."""

    async def preview_write(self, query: str, timeout: int = 15) -> Dict[str, Any]:
        """Estimate affected rows and metadata for a proposed HITL write query."""
        return {"estimated_rows": None, "target_table": None, "operation_type": "WRITE", "missing_where": False}

    async def execute_write(
        self,
        query: str,
        timeout: int = 15,
        capture_backup: bool = True,
    ) -> Dict[str, Any]:
        """Execute an approved write query inside a transaction with pre-write backup."""
        raise NotImplementedError("Write operations are not implemented for this connector.")

    async def rollback_write(
        self,
        operation_type: str,
        target_table: str,
        backup_rows: List[Dict[str, Any]],
        primary_keys: List[str],
        timeout: int = 15,
    ) -> Dict[str, Any]:
        """Restore rows modified or deleted by a previously executed write action."""
        raise NotImplementedError("Rollback is not implemented for this connector.")
