import datetime
import decimal
import json
import logging
import time
from typing import AsyncGenerator, Optional
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from langchain_core.runnables import RunnableConfig
from pydantic import BaseModel
from sqlalchemy import select
from app.agents.memory import MemoryAgent
from app.core.config import settings
from app.core.security import AuthContext, require_roles
from app.services.audit_service import record_audit_event
from app.graph.graph import app_graph
from app.models.entities import BusinessRule, QueryHistoryRecord, WorkflowLog
from app.services.connection_manager import connection_manager
from app.tools.postgres import AsyncSessionLocal

logger = logging.getLogger("copilot.api.chat")


class CustomJSONEncoder(json.JSONEncoder):
    def default(self, obj):
        if isinstance(obj, decimal.Decimal):
            return float(obj)
        if isinstance(obj, (datetime.datetime, datetime.date, datetime.time)):
            return obj.isoformat()
        return super().default(obj)


router = APIRouter()
memory_agent = MemoryAgent()


class ChatRequest(BaseModel):
    question: str
    conversation_id: str
    connection_id: Optional[str] = "default"
    dialect: Optional[str] = None
    strict_mode: bool = True
    auto_visualize: bool = True


async def _log_workflow_step(
    tenant_id: str, session_id: str, intent: str, node: str, status: str, duration: int
):
    try:
        async with AsyncSessionLocal() as session:
            async with session.begin():
                session.add(
                    WorkflowLog(
                        tenant_id=tenant_id,
                        session_id=session_id,
                        intent=intent or "chat",
                        node_name=node,
                        status=status,
                        duration_ms=max(0, duration),
                    )
                )
    except Exception as e:
        logger.debug(f"Could not persist workflow log: {e}")


async def _save_query_history(
    tenant_id: str,
    conversation_id: str,
    connection_id: str,
    question: str,
    payload: dict,
):
    meta = payload.get("metadata") or {}
    validation = payload.get("validation") or {}
    token_usage = meta.get("token_usage") or {}
    try:
        async with AsyncSessionLocal() as session:
            async with session.begin():
                session.add(
                    QueryHistoryRecord(
                        tenant_id=tenant_id,
                        session_id=conversation_id,
                        connection_id=connection_id or "default",
                        question=question,
                        intent=meta.get("intent", ""),
                        generated_sql=payload.get("sql", ""),
                        tables_used=meta.get("tables_used", []),
                        validation_status=validation.get("status"),
                        repair_attempts=int(meta.get("repair_attempts", 0)),
                        row_count=int(meta.get("row_count", 0)),
                        execution_time_ms=float(meta.get("total_processing_time", 0.0)) * 1000.0,
                        input_tokens=int(token_usage.get("input_tokens", 0)),
                        output_tokens=int(token_usage.get("output_tokens", 0)),
                        success=bool(payload.get("success", True)),
                        error=meta.get("error"),
                        assistant_message=payload.get("assistant_message", ""),
                        insights=payload.get("insights"),
                        visualization=payload.get("visualization"),
                    )
                )
    except Exception as e:
        logger.debug(f"Could not persist query history record: {e}")


async def _load_business_rules(tenant_id: str, connection_id: str) -> str:
    try:
        async with AsyncSessionLocal() as session:
            rows = (
                await session.execute(
                    select(BusinessRule).where(
                        BusinessRule.tenant_id == tenant_id,
                        BusinessRule.connection_id.in_([connection_id or "default", "default"]),
                    )
                )
            ).scalars().all()
            if rows:
                return "\n".join(f"- {r.title}: {r.rule_text}" for r in rows)
    except Exception as e:
        logger.debug(f"Could not load business rules: {e}")
    return "None"


async def generate_sse_events(
    request: ChatRequest,
    tenant_id: str,
    user_id: str = "local-dev",
    user_email: Optional[str] = None,
    user_role: str = "admin",
) -> AsyncGenerator[str, None]:
    """Generates Server Sent Events based on tenant-scoped LangGraph node execution."""
    resolved_dialect = request.dialect or await connection_manager.get_dialect(
        request.connection_id, tenant_id=tenant_id
    )
    rules_text = await _load_business_rules(tenant_id, request.connection_id or "default")
    initial_state = {
        "question": request.question,
        "original_question": request.question,
        "dialect": resolved_dialect,
        "tenant_id": tenant_id,
        "user_id": user_id,
        "connection_id": request.connection_id or "default",
        "business_rules": rules_text,
        "strict_mode": request.strict_mode,
        "auto_visualize": request.auto_visualize,
        "metadata": {
            "session_id": request.conversation_id,
            "tenant_id": tenant_id,
            "user_id": user_id,
            "user_email": user_email,
            "connection_id": request.connection_id or "default",
            "dialect": resolved_dialect,
        },
        "chat_history": [],
        "intent": None,
        "schema_context": None,
        "retrieved_context": None,
        "generated_sql": None,
        "validated_sql": None,
        "validation_result": None,
        "execution_result": None,
        "visualization": None,
        "business_insights": None,
        "insights": None,
        "assistant_message": None,
        "pending_action": None,
        "formatted_response": None,
        "execution_time": 0.0,
        "token_usage": {"input_tokens": 0, "output_tokens": 0},
        "repair_attempt": 0,
        "repair_history": [],
        "error": None,
    }

    config = RunnableConfig(configurable={"thread_id": f"{tenant_id}:{request.conversation_id}"})
    last_node_time = int(time.time() * 1000)
    emitted_completed = False
    current_intent = "chat"

    try:
        async for output in app_graph.astream(initial_state, config=config, stream_mode="updates"):
            for node_name, state_update in output.items():
                current_time = int(time.time() * 1000)
                duration = current_time - last_node_time
                last_node_time = current_time

                if state_update.get("intent"):
                    current_intent = state_update["intent"]

                node_status = "Failed" if state_update.get("error") else "Completed"
                await _log_workflow_step(
                    tenant_id, request.conversation_id, current_intent, node_name, node_status, duration
                )

                event_name = f"{node_name}_completed"
                event_data = {
                    "node": node_name,
                    "status": "ok" if not state_update.get("error") else "error",
                    "duration_ms": duration,
                }
                yield f"event: {event_name}\ndata: {json.dumps(event_data, cls=CustomJSONEncoder)}\n\n"

                if node_name == "responder":
                    final_payload = state_update.get("formatted_response", {})
                    emitted_completed = True

                    await memory_agent.save_context(
                        request.conversation_id,
                        {
                            "question": request.question,
                            "answer": final_payload.get("assistant_message")
                            or (final_payload.get("insights") or {}).get("summary", ""),
                            "sql": final_payload.get("sql", ""),
                            "intent": current_intent,
                        },
                        tenant_id=tenant_id,
                    )
                    await _save_query_history(
                        tenant_id,
                        request.conversation_id,
                        request.connection_id or "default",
                        request.question,
                        final_payload,
                    )
                    await record_audit_event(
                        action="chat.query",
                        tenant_id=tenant_id,
                        user_id=user_id,
                        user_email=user_email,
                        user_role=user_role,
                        resource_type="session",
                        resource_id=request.conversation_id,
                        status="success" if final_payload.get("success", True) else "failed",
                        details={
                            "intent": current_intent,
                            "connection_id": request.connection_id or "default",
                            "has_pending_write": bool(final_payload.get("pending_action")),
                        },
                    )

                    yield f"event: completed\ndata: {json.dumps(final_payload, cls=CustomJSONEncoder)}\n\n"

        if not emitted_completed:
            fallback_payload = {
                "success": False,
                "assistant_message": "Workflow finished without a final response.",
                "sql": "",
                "data": [],
                "visualization": {"type": "table"},
                "metadata": {"error": "No final responder payload produced."},
            }
            yield f"event: completed\ndata: {json.dumps(fallback_payload, cls=CustomJSONEncoder)}\n\n"

    except Exception as e:
        logger.exception("Error during graph streaming execution.")
        err_msg = "Workflow execution failed." if settings.is_production else str(e)
        yield f"event: error\ndata: {json.dumps({'error': err_msg}, cls=CustomJSONEncoder)}\n\n"


@router.post("/chat")
async def chat_endpoint(
    request: ChatRequest,
    auth: AuthContext = Depends(require_roles("admin", "analyst")),
):
    """Main AI workflow endpoint. Returns a StreamingResponse formatted as SSE."""
    try:
        # Pre-validate tenant access to non-default connection before starting stream
        await connection_manager.get_connector(request.connection_id, tenant_id=auth.tenant_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    return StreamingResponse(
        generate_sse_events(
            request,
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            user_email=auth.email,
            user_role=auth.role,
        ),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
