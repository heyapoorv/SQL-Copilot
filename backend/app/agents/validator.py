import json
import logging
from typing import Any, Dict, List
from app.graph.state import AgentState
from app.services.connection_manager import connection_manager
from app.tools.postgres_inspector import PostgresInspector
from app.tools.sql_validator import SQLValidator

logger = logging.getLogger("copilot.agents.validator")


class ValidatorAgent:
    """Validates generated SQL or MongoDB MQL JSON using the active connection's connector."""

    def __init__(self):
        self.validator = SQLValidator(dialect="postgres")
        self.inspector = PostgresInspector()

    async def _build_valid_schema(self, state: AgentState) -> Dict[str, List[str]]:
        valid_schema: Dict[str, List[str]] = {}

        raw_schema_ctx = state.get("schema_context")
        if raw_schema_ctx:
            try:
                parsed = json.loads(raw_schema_ctx)
                if isinstance(parsed, dict):
                    for table_name, meta in parsed.items():
                        cols = meta.get("columns", [])
                        valid_schema[table_name] = [
                            c["name"] if isinstance(c, dict) else str(c) for c in cols
                        ]
            except Exception as e:
                logger.warning(f"Could not parse schema_context: {e}")

        if not valid_schema and state.get("retrieved_context"):
            try:
                parsed_retrieved = json.loads(state["retrieved_context"])
                if isinstance(parsed_retrieved, list):
                    for s in parsed_retrieved:
                        table_name = s.get("table")
                        cols = s.get("columns")
                        if table_name and isinstance(cols, list) and cols:
                            valid_schema[table_name] = [
                                c["name"] if isinstance(c, dict) else str(c) for c in cols
                            ]
            except Exception as e:
                logger.warning(f"Could not parse retrieved_context: {e}")

        if not valid_schema:
            try:
                connection_id = state.get("connection_id") or state.get("metadata", {}).get("connection_id")
                tenant_id = state.get("tenant_id") or state.get("metadata", {}).get("tenant_id") or "default"
                raw_meta = await self.inspector.inspect_schema(
                    connection_id=connection_id, tenant_id=tenant_id
                )
                for table_name, meta in raw_meta.items():
                    valid_schema[table_name] = [c["name"] for c in meta.get("columns", [])]
            except Exception as e:
                logger.warning(f"Live schema inspection fallback failed: {e}")

        return valid_schema

    async def validate_query(self, state: AgentState) -> Dict[str, Any]:
        sql = state.get("generated_sql")
        if not sql:
            return {
                "valid": False,
                "status": "UNSAFE",
                "errors": ["No query generated to validate."],
                "warnings": [],
                "tables_used": [],
                "columns_used": [],
            }

        valid_schema = await self._build_valid_schema(state)
        connection_id = state.get("connection_id") or state.get("metadata", {}).get("connection_id")
        tenant_id = state.get("tenant_id") or state.get("metadata", {}).get("tenant_id") or "default"
        dialect = state.get("dialect") or state.get("metadata", {}).get("dialect", "postgresql")
        strict_mode = state.get("strict_mode", True)
        allow_writes = state.get("intent") == "crud_write"

        try:
            connector = await connection_manager.get_connector(connection_id, tenant_id=tenant_id)
            result = connector.validate(
                sql,
                valid_schema=valid_schema if valid_schema else None,
                strict_mode=strict_mode,
                allow_writes=allow_writes,
            )
        except Exception:
            result = self.validator.validate(
                sql,
                valid_schema=valid_schema if valid_schema else None,
                strict_mode=strict_mode,
                dialect=dialect,
                allow_writes=allow_writes,
            )

        logger.info(
            f"Validation Result ({dialect}): {result['status']}. Errors: {result['errors']}."
        )
        return result
