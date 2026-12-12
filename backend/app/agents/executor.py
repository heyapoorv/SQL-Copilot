import logging
from typing import Any, Dict
from app.services.query_executor import QueryExecutorService
from app.graph.state import AgentState

logger = logging.getLogger("copilot.agents.executor")


class ExecutorAgent:
    """Agent that wraps QueryExecutorService with strict SAFE verification."""

    def __init__(self):
        self.executor_service = QueryExecutorService()

    async def run_execution(self, state: AgentState) -> Dict[str, Any]:
        logger.info("Starting Executor Agent")

        if state.get("validation_result") != "SAFE":
            error_msg = "Blocked execution: Validation status is not SAFE."
            logger.error(error_msg)
            return {"execution_result": None, "error": error_msg}

        sql = state.get("generated_sql")
        if not sql:
            return {"execution_result": None, "error": "No SQL provided for execution."}

        connection_id = state.get("connection_id") or state.get("metadata", {}).get("connection_id")
        tenant_id = state.get("tenant_id") or state.get("metadata", {}).get("tenant_id") or "default"
        dialect = state.get("dialect") or state.get("metadata", {}).get("dialect")

        try:
            result = await self.executor_service.execute_query(
                sql,
                connection_id=connection_id,
                dialect=dialect,
                validate_safety=True,
                tenant_id=tenant_id,
            )
            return {"execution_result": result, "error": None}
        except Exception as e:
            logger.error(f"Execution agent caught error: {e}")
            return {"execution_result": None, "error": str(e)}
