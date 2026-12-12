import json
import logging
import time
import uuid
from app.agents.memory import MemoryAgent
from app.agents.planner import PlannerAgent
from app.agents.retriever import RetrieverAgent
from app.graph.state import AgentState
from app.models.entities import PendingWriteAction
from app.services.connection_manager import connection_manager
from app.services.response_formatter import ResponseFormatterService
from app.tools.postgres import AsyncSessionLocal
from app.tools.postgres_inspector import PostgresInspector

logger = logging.getLogger("copilot.graph.nodes")


def _accumulate_tokens(state: AgentState, usage: dict) -> dict:
    existing = dict(state.get("token_usage") or {"input_tokens": 0, "output_tokens": 0})
    if usage:
        existing["input_tokens"] = existing.get("input_tokens", 0) + int(usage.get("input_tokens", 0))
        existing["output_tokens"] = existing.get("output_tokens", 0) + int(usage.get("output_tokens", 0))
    return existing


class BaseNode:
    def __init__(self, name: str):
        self.name = name

    async def run(self, state: AgentState) -> AgentState:
        start_time = time.time()
        logger.info(f"Node [{self.name}] - Start")
        try:
            updated_state = await self.execute(state)
        except Exception as e:
            logger.exception(f"Node [{self.name}] - Error: {e}")
            state["error"] = str(e)
            updated_state = state

        exec_time = time.time() - start_time
        logger.info(f"Node [{self.name}] - End (Time: {exec_time:.4f}s)")
        updated_state["execution_time"] = updated_state.get("execution_time", 0.0) + exec_time
        return updated_state

    async def execute(self, state: AgentState) -> AgentState:
        raise NotImplementedError()


class PlannerNode(BaseNode):
    def __init__(self):
        super().__init__("Planner")
        self.agent = PlannerAgent()

    async def execute(self, state: AgentState) -> AgentState:
        state.setdefault("original_question", state["question"])
        result = await self.agent.determine_intent(state["question"])
        state["intent"] = result["intent"]
        meta = dict(state.get("metadata") or {})
        meta["planner_confidence"] = result["confidence"]
        state["metadata"] = meta
        return state


class SchemaAgentNode(BaseNode):
    def __init__(self):
        super().__init__("SchemaAgent")
        self.inspector = PostgresInspector()

    async def execute(self, state: AgentState) -> AgentState:
        connection_id = state.get("connection_id") or state.get("metadata", {}).get("connection_id")
        tenant_id = state.get("tenant_id") or state.get("metadata", {}).get("tenant_id") or "default"
        try:
            raw_meta = await self.inspector.inspect_schema(connection_id=connection_id, tenant_id=tenant_id)
            state["schema_context"] = json.dumps(raw_meta)
        except Exception as e:
            logger.warning(f"SchemaAgent inspection failed: {e}")
            state["schema_context"] = "{}"
        return state


class RetrieverNode(BaseNode):
    def __init__(self):
        super().__init__("Retriever")
        self.agent = RetrieverAgent()

    async def execute(self, state: AgentState) -> AgentState:
        connection_id = state.get("connection_id") or state.get("metadata", {}).get("connection_id") or "default"
        tenant_id = state.get("tenant_id") or state.get("metadata", {}).get("tenant_id") or "default"
        namespace = f"tenant_{tenant_id}__conn_{connection_id}"
        schemas = await self.agent.retrieve_schema(
            state["question"],
            namespace=namespace,
            schema_context=state.get("schema_context"),
        )
        state["retrieved_context"] = json.dumps(schemas)
        return state


class MemoryNode(BaseNode):
    def __init__(self):
        super().__init__("Memory")
        self.agent = MemoryAgent()

    async def execute(self, state: AgentState) -> AgentState:
        session_id = state.get("metadata", {}).get("session_id", "default")
        tenant_id = state.get("tenant_id") or state.get("metadata", {}).get("tenant_id") or "default"
        history = await self.agent.load_context(session_id, tenant_id=tenant_id)

        if history and state.get("intent") == "analytics":
            state["question"] = await self.agent.reconstruct_query(state["question"], history)

        state["chat_history"] = history
        return state


class SQLGeneratorNode(BaseNode):
    def __init__(self):
        super().__init__("SQL Generator")
        from app.agents.sql_generator import SQLGeneratorAgent

        self.agent = SQLGeneratorAgent()

    async def execute(self, state: AgentState) -> AgentState:
        intent = state.get("intent")
        if intent in ("analytics", "crud_write", "optimize_sql", "explain_sql"):
            result = await self.agent.generate_sql(state)
            state["generated_sql"] = result.get("generated_sql", "")
            state["token_usage"] = _accumulate_tokens(state, result.get("token_usage", {}))
            if intent in ("explain_sql", "optimize_sql"):
                state["assistant_message"] = result.get("explanation") or result.get("metadata", {}).get("reasoning", "")
            meta = dict(state.get("metadata") or {})
            meta["sql_confidence"] = result.get("confidence", 0.0)
            meta["sql_reasoning"] = result.get("metadata", {}).get("reasoning", "")
            meta["tables_used"] = result.get("metadata", {}).get("tables_used", [])
            meta["assumptions"] = result.get("metadata", {}).get("assumptions", [])
            state["metadata"] = meta
        return state


class ValidatorNode(BaseNode):
    def __init__(self):
        super().__init__("Validator")
        from app.agents.validator import ValidatorAgent

        self.agent = ValidatorAgent()

    async def execute(self, state: AgentState) -> AgentState:
        result = await self.agent.validate_query(state)
        state["validation_result"] = result["status"]
        if result["status"] == "SAFE":
            state["validated_sql"] = state.get("generated_sql")
        meta = dict(state.get("metadata") or {})
        meta["validation_details"] = result
        state["metadata"] = meta
        return state


class RepairNode(BaseNode):
    def __init__(self):
        super().__init__("Repair")
        from app.agents.repair_agent import RepairAgent

        self.agent = RepairAgent()

    async def execute(self, state: AgentState) -> AgentState:
        attempt = state.get("repair_attempt", 0) + 1
        state["repair_attempt"] = attempt

        result = await self.agent.repair_sql(state)
        state["token_usage"] = _accumulate_tokens(state, result.get("token_usage", {}))

        history = list(state.get("repair_history") or [])
        history.append(
            {
                "attempt": attempt,
                "original": state.get("generated_sql"),
                "repaired": result["repaired_sql"],
                "changes": result["changes"],
            }
        )

        state["repair_history"] = history
        state["generated_sql"] = result["repaired_sql"]
        meta = dict(state.get("metadata") or {})
        meta["repair_confidence"] = result["confidence"]
        state["metadata"] = meta
        return state


class ConfirmationNode(BaseNode):
    """Creates a Human-in-the-Loop PendingWriteAction without executing the write."""

    def __init__(self):
        super().__init__("Confirmation")

    async def execute(self, state: AgentState) -> AgentState:
        sql = state.get("validated_sql") or state.get("generated_sql") or ""
        connection_id = state.get("connection_id") or state.get("metadata", {}).get("connection_id") or "default"
        tenant_id = state.get("tenant_id") or state.get("metadata", {}).get("tenant_id") or "default"
        user_id = state.get("user_id") or state.get("metadata", {}).get("user_id") or "local-dev"
        user_email = state.get("metadata", {}).get("user_email")
        session_id = state.get("metadata", {}).get("session_id", "default")
        dialect = state.get("dialect") or "postgresql"

        connector = await connection_manager.get_connector(connection_id, tenant_id=tenant_id)
        preview = await connector.preview_write(sql)
        is_ro = await connection_manager.is_read_only(connection_id, tenant_id=tenant_id)

        val_details = state.get("metadata", {}).get("validation_details", {})
        warnings = list(val_details.get("warnings") or [])
        if is_ro:
            warnings.append("This connection is marked read-only. Enable write-with-approval in Settings to execute.")

        action_id = f"act_{uuid.uuid4().hex[:10]}"
        op_type = preview.get("operation_type") or val_details.get("query_type") or "WRITE"
        target_table = preview.get("target_table") or val_details.get("target_table") or ""
        estimated_rows = preview.get("estimated_rows")
        missing_where = bool(preview.get("missing_where") or val_details.get("missing_where"))

        try:
            async with AsyncSessionLocal() as session:
                async with session.begin():
                    session.add(
                        PendingWriteAction(
                            id=action_id,
                            tenant_id=tenant_id,
                            user_id=user_id,
                            proposed_by_email=user_email,
                            session_id=session_id,
                            connection_id=connection_id,
                            dialect=dialect,
                            operation_type=op_type,
                            target_table=target_table,
                            query_text=sql,
                            estimated_rows=estimated_rows,
                            status="pending",
                        )
                    )
        except Exception as exc:
            logger.warning(f"Could not persist pending write action: {exc}")

        state["pending_action"] = {
            "action_id": action_id,
            "operation_type": op_type,
            "target_table": target_table,
            "query": sql,
            "dialect": dialect,
            "connection_id": connection_id,
            "estimated_rows": estimated_rows,
            "missing_where": missing_where,
            "read_only_connection": is_ro,
            "warnings": warnings,
            "status": "pending",
        }
        return state


class ExecutorNode(BaseNode):
    def __init__(self):
        super().__init__("Executor")
        from app.agents.executor import ExecutorAgent

        self.agent = ExecutorAgent()

    async def execute(self, state: AgentState) -> AgentState:
        result = await self.agent.run_execution(state)
        state["execution_result"] = result.get("execution_result")
        if result.get("error"):
            state["error"] = result["error"]
        return state


class VisualizationNode(BaseNode):
    def __init__(self):
        super().__init__("Visualization")
        from app.agents.visualization import VisualizationAgent

        self.agent = VisualizationAgent()

    async def execute(self, state: AgentState) -> AgentState:
        if state.get("intent") == "analytics" and not state.get("error"):
            result = await self.agent.generate_visualization(state)
            state["visualization"] = result.get("visualization")
            state["formatted_response"] = result.get("formatted_response")
        return state


class InsightNode(BaseNode):
    def __init__(self):
        super().__init__("Insight")
        from app.agents.insight_agent import InsightAgent

        self.agent = InsightAgent()

    async def execute(self, state: AgentState) -> AgentState:
        if state.get("intent") == "analytics" and not state.get("error"):
            insights = await self.agent.generate_insights(state)
            state["token_usage"] = _accumulate_tokens(state, insights.pop("token_usage", {}))
            state["insights"] = insights
            state["business_insights"] = insights.get("summary", "")
        return state


class ResponderNode(BaseNode):
    """Unifies final formatted_response across all intents and failure modes."""

    def __init__(self):
        super().__init__("Responder")
        self.formatter = ResponseFormatterService()

    async def execute(self, state: AgentState) -> AgentState:
        intent = state.get("intent", "unknown")

        if intent == "greetings":
            state["assistant_message"] = (
                "Hello! I'm your AI SQL Copilot. Ask me to analyze your data, inspect database tables, "
                "or explain/optimize a SQL query."
            )
        elif intent == "help":
            state["assistant_message"] = (
                "I can help you:\n"
                "1. Generate, validate, and run read-only SQL queries from natural language.\n"
                "2. Inspect your database tables, columns, and relationships.\n"
                "3. Explain or optimize existing SQL queries.\n"
                "4. Visualize results and summarize key business insights."
            )
        elif intent == "schema_lookup":
            try:
                schema_map = json.loads(state.get("schema_context") or "{}")
            except Exception:
                schema_map = {}
            if schema_map:
                lines = ["Here are the tables in your active database:"]
                for t_name, meta in schema_map.items():
                    cols = ", ".join(c["name"] for c in meta.get("columns", []))
                    lines.append(f"- **{t_name}**: {cols}")
                state["assistant_message"] = "\n".join(lines)
                state["execution_result"] = {
                    "columns": ["table_name", "columns"],
                    "rows": [
                        {"table_name": t, "columns": ", ".join(c["name"] for c in m.get("columns", []))}
                        for t, m in schema_map.items()
                    ],
                    "metadata": {"execution_time_seconds": 0.0, "row_count": len(schema_map), "truncated": False},
                }
            else:
                state["assistant_message"] = "No tables were found in the connected database."
        elif intent == "unknown" and not state.get("assistant_message"):
            state["assistant_message"] = (
                "I'm not sure how to turn that into a database query. Try asking about your tables, "
                "metrics (e.g., 'Show top 5 customers by revenue'), or paste a SQL query to explain or optimize."
            )
        elif intent == "crud_write":
            if state.get("validation_result") != "SAFE" and not state.get("error"):
                errors = state.get("metadata", {}).get("validation_details", {}).get("errors", [])
                state["error"] = "; ".join(errors) if errors else "Generated write query failed safety validation."
            if state.get("error"):
                state["assistant_message"] = f"I could not prepare a safe write operation: {state['error']}"
            elif state.get("pending_action"):
                pa = state["pending_action"]
                est = pa.get("estimated_rows")
                est_text = f" (estimated rows affected: {est})" if est is not None else ""
                state["assistant_message"] = (
                    f"Prepared **{pa['operation_type']}** on `{pa.get('target_table') or 'target'}`{est_text}. "
                    "Please review and click **Approve & Execute** or **Reject**."
                )
        elif intent == "analytics":
            if state.get("validation_result") != "SAFE" and not state.get("error"):
                errors = state.get("metadata", {}).get("validation_details", {}).get("errors", [])
                state["error"] = "; ".join(errors) if errors else "Generated SQL failed safety validation after 3 repair attempts."
            if state.get("error"):
                state["assistant_message"] = f"I could not safely execute that query: {state['error']}"
            elif not state.get("assistant_message"):
                summary = (state.get("insights") or {}).get("summary")
                reasoning = state.get("metadata", {}).get("sql_reasoning")
                state["assistant_message"] = summary or reasoning or "Here is your generated SQL analysis and results."

        state["formatted_response"] = self.formatter.format_response(state)
        return state
