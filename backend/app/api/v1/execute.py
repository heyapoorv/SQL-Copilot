from datetime import datetime, timezone
from typing import Optional
import uuid
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import desc, select
from app.core.config import settings
from app.core.security import AuthContext, get_current_auth, require_roles, sanitize_connection_error
from app.models.entities import PendingWriteAction
from app.services.audit_service import record_audit_event
from app.services.chart_selector import ChartSelectorService
from app.services.connection_manager import connection_manager
from app.services.query_executor import QueryExecutorService
from app.tools.postgres import AsyncSessionLocal
from app.tools.sql_validator import SQLValidator

router = APIRouter()
executor = QueryExecutorService()
chart_selector = ChartSelectorService()
validator = SQLValidator()


class ExecuteRequest(BaseModel):
    sql: str
    connection_id: Optional[str] = "default"
    dialect: Optional[str] = None
    auto_visualize: bool = True
    conversation_id: Optional[str] = "manual"


class ConfirmWriteRequest(BaseModel):
    query_override: Optional[str] = None
    confirm_unfiltered: bool = False


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


@router.post("/execute")
async def execute_query(
    request: ExecuteRequest,
    auth: AuthContext = Depends(require_roles("admin", "analyst")),
):
    """Validate and execute a read-only SQL or MongoDB MQL query for the authenticated tenant."""
    try:
        result = await executor.execute_query(
            request.sql,
            connection_id=request.connection_id,
            dialect=request.dialect,
            validate_safety=True,
            tenant_id=auth.tenant_id,
        )
        visualization = (
            chart_selector.determine_chart(result.get("columns", []), result.get("rows", []))
            if request.auto_visualize
            else {"type": "table"}
        )
        await record_audit_event(
            action="query.execute",
            auth=auth,
            resource_type="connection",
            resource_id=request.connection_id or "default",
            details={"dialect": result.get("dialect"), "row_count": result.get("row_count")},
        )
        return {"success": True, "data": result, "visualization": visualization}
    except Exception as e:
        return {"success": False, "error": sanitize_connection_error(e)}


@router.post("/validate")
async def validate_query(
    request: ExecuteRequest,
    auth: AuthContext = Depends(get_current_auth),
):
    """Deterministically validate SQL or MongoDB MQL without executing it."""
    try:
        connector = await connection_manager.get_connector(
            request.connection_id, tenant_id=auth.tenant_id
        )
        return connector.validate(request.sql, valid_schema=None, strict_mode=False)
    except Exception:
        return validator.validate(
            request.sql,
            valid_schema=None,
            strict_mode=False,
            dialect=request.dialect,
        )


@router.post("/execute/propose")
async def propose_write_action(
    request: ExecuteRequest,
    auth: AuthContext = Depends(require_roles("admin", "analyst")),
):
    """Validates a manual CRUD write query and creates a HITL PendingWriteAction."""
    cid = request.connection_id or "default"
    try:
        connector = await connection_manager.get_connector(cid, tenant_id=auth.tenant_id)
        is_ro = await connection_manager.is_read_only(cid, tenant_id=auth.tenant_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    check = connector.validate(request.sql, valid_schema=None, strict_mode=False, allow_writes=True)
    if not check["valid"]:
        raise HTTPException(status_code=400, detail="; ".join(check["errors"]) or "Unsafe query.")
    if not check.get("requires_confirmation"):
        raise HTTPException(status_code=400, detail="Read-only queries do not require HITL approval; use /execute.")

    preview = await connector.preview_write(request.sql, timeout=settings.QUERY_TIMEOUT_SECONDS)
    action_id = f"act_{uuid.uuid4().hex[:10]}"
    warnings = list(check.get("warnings") or [])
    if is_ro:
        warnings.append("This connection is marked read-only. Enable write-with-approval in Settings to execute.")

    async with AsyncSessionLocal() as session:
        async with session.begin():
            session.add(
                PendingWriteAction(
                    id=action_id,
                    tenant_id=auth.tenant_id,
                    user_id=auth.user_id,
                    proposed_by_email=auth.email,
                    session_id=request.conversation_id or "manual",
                    connection_id=cid,
                    dialect=connector.dialect,
                    operation_type=preview["operation_type"],
                    target_table=preview.get("target_table") or "",
                    query_text=request.sql,
                    estimated_rows=preview.get("estimated_rows"),
                    status="pending",
                )
            )
            await record_audit_event(
                action="hitl.propose",
                auth=auth,
                resource_type="pending_write",
                resource_id=action_id,
                details={
                    "operation_type": preview["operation_type"],
                    "target_table": preview.get("target_table") or "",
                    "estimated_rows": preview.get("estimated_rows"),
                },
                session=session,
            )

    return {
        "pending_action": {
            "action_id": action_id,
            "operation_type": preview["operation_type"],
            "target_table": preview.get("target_table") or "",
            "query": request.sql,
            "dialect": connector.dialect,
            "connection_id": cid,
            "estimated_rows": preview.get("estimated_rows"),
            "missing_where": bool(preview.get("missing_where") or check.get("missing_where")),
            "read_only_connection": is_ro,
            "warnings": warnings,
            "status": "pending",
        }
    }


@router.get("/execute/pending")
async def list_pending_actions(auth: AuthContext = Depends(get_current_auth)):
    """Lists recent HITL write actions for the authenticated tenant."""
    async with AsyncSessionLocal() as session:
        rows = (
            await session.execute(
                select(PendingWriteAction)
                .where(PendingWriteAction.tenant_id == auth.tenant_id)
                .order_by(desc(PendingWriteAction.created_at))
                .limit(25)
            )
        ).scalars().all()
    return {
        "actions": [
            {
                "action_id": r.id,
                "connection_id": r.connection_id,
                "dialect": r.dialect,
                "operation_type": r.operation_type,
                "target_table": r.target_table,
                "query": r.query_text,
                "estimated_rows": r.estimated_rows,
                "affected_rows": r.affected_rows,
                "status": r.status,
                "proposed_by_email": r.proposed_by_email or r.user_id,
                "decided_by_email": r.decided_by_email,
                "error": r.error,
                "rollback_available": bool(r.status == "executed" and r.backup_rows_json),
                "created_at": r.created_at.isoformat() if r.created_at else None,
                "decided_at": r.decided_at.isoformat() if r.decided_at else None,
            }
            for r in rows
        ]
    }


@router.post("/execute/confirm/{action_id}")
async def confirm_write_action(
    action_id: str,
    body: Optional[ConfirmWriteRequest] = None,
    auth: AuthContext = Depends(require_roles("admin")),
):
    """Human-in-the-Loop approval endpoint: captures pre-write backup and executes atomically."""
    req = body or ConfirmWriteRequest()

    async with AsyncSessionLocal() as session:
        action = (
            await session.execute(
                select(PendingWriteAction).where(
                    PendingWriteAction.id == action_id,
                    PendingWriteAction.tenant_id == auth.tenant_id,
                )
            )
        ).scalar_one_or_none()

    if not action:
        raise HTTPException(status_code=404, detail="Pending write action not found.")
    if action.status != "pending":
        raise HTTPException(status_code=409, detail=f"Action is already '{action.status}'.")

    try:
        is_ro = await connection_manager.is_read_only(action.connection_id, tenant_id=auth.tenant_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    if is_ro:
        raise HTTPException(
            status_code=403,
            detail="Target connection is read-only. Enable write-with-approval in Settings before confirming.",
        )

    final_query = (req.query_override or action.query_text).strip()
    connector = await connection_manager.get_connector(action.connection_id, tenant_id=auth.tenant_id)
    check = connector.validate(final_query, valid_schema=None, strict_mode=False, allow_writes=True)
    if not check["valid"]:
        raise HTTPException(status_code=400, detail="; ".join(check["errors"]) or "Unsafe write query.")
    if check.get("missing_where") and not req.confirm_unfiltered:
        raise HTTPException(
            status_code=400,
            detail="Unfiltered UPDATE/DELETE without WHERE requires explicit 'confirm_unfiltered: true'.",
        )

    try:
        exec_res = await connector.execute_write(
            final_query, timeout=settings.QUERY_TIMEOUT_SECONDS, capture_backup=True
        )
    except Exception as exc:
        async with AsyncSessionLocal() as session:
            async with session.begin():
                row = (
                    await session.execute(select(PendingWriteAction).where(PendingWriteAction.id == action_id))
                ).scalar_one()
                row.status = "failed"
                row.error = sanitize_connection_error(exc)
                row.decided_by_user_id = auth.user_id
                row.decided_by_email = auth.email
                row.decided_at = _utc_now_naive()
                await record_audit_event(
                    action="hitl.approve_failed",
                    auth=auth,
                    resource_type="pending_write",
                    resource_id=action_id,
                    status="failed",
                    details={"error": row.error},
                    session=session,
                )
        raise HTTPException(status_code=400, detail=sanitize_connection_error(exc))

    backup_rows = exec_res.get("backup_rows") or []
    primary_keys = exec_res.get("primary_keys") or []
    rollback_available = bool(
        backup_rows
        and (
            exec_res["operation_type"] in ("DELETE", "MONGO_DELETE", "MONGO_UPDATE", "MONGO_INSERT")
            or (exec_res["operation_type"] in ("UPDATE", "INSERT") and primary_keys)
        )
    )

    async with AsyncSessionLocal() as session:
        async with session.begin():
            row = (
                await session.execute(select(PendingWriteAction).where(PendingWriteAction.id == action_id))
            ).scalar_one()
            row.query_text = final_query
            row.operation_type = exec_res["operation_type"]
            row.target_table = exec_res["target_table"]
            row.affected_rows = exec_res["affected_rows"]
            row.primary_keys_json = primary_keys
            row.backup_rows_json = backup_rows
            row.status = "executed"
            row.decided_by_user_id = auth.user_id
            row.decided_by_email = auth.email
            row.decided_at = _utc_now_naive()
            await record_audit_event(
                action="hitl.approve_execute",
                auth=auth,
                resource_type="pending_write",
                resource_id=action_id,
                details={
                    "operation_type": exec_res["operation_type"],
                    "target_table": exec_res["target_table"],
                    "affected_rows": exec_res["affected_rows"],
                },
                session=session,
            )

    return {
        "success": True,
        "action_id": action_id,
        "status": "executed",
        "operation_type": exec_res["operation_type"],
        "target_table": exec_res["target_table"],
        "affected_rows": exec_res["affected_rows"],
        "execution_time_seconds": exec_res["execution_time_seconds"],
        "rollback_available": rollback_available,
    }


@router.post("/execute/reject/{action_id}")
async def reject_write_action(
    action_id: str,
    auth: AuthContext = Depends(require_roles("admin", "analyst")),
):
    """Rejects and cancels a pending HITL write action."""
    async with AsyncSessionLocal() as session:
        async with session.begin():
            row = (
                await session.execute(
                    select(PendingWriteAction).where(
                        PendingWriteAction.id == action_id,
                        PendingWriteAction.tenant_id == auth.tenant_id,
                    )
                )
            ).scalar_one_or_none()
            if not row:
                raise HTTPException(status_code=404, detail="Pending write action not found.")
            if row.status != "pending":
                raise HTTPException(status_code=409, detail=f"Action is already '{row.status}'.")
            row.status = "rejected"
            row.decided_by_user_id = auth.user_id
            row.decided_by_email = auth.email
            row.decided_at = _utc_now_naive()
            await record_audit_event(
                action="hitl.reject",
                auth=auth,
                resource_type="pending_write",
                resource_id=action_id,
                details={
                    "operation_type": row.operation_type,
                    "target_table": row.target_table,
                },
                session=session,
            )

    return {"success": True, "action_id": action_id, "status": "rejected"}


@router.post("/execute/rollback/{action_id}")
async def rollback_write_action(
    action_id: str,
    auth: AuthContext = Depends(require_roles("admin")),
):
    """Restores pre-write backed-up rows/documents for an executed HITL action."""
    async with AsyncSessionLocal() as session:
        row = (
            await session.execute(
                select(PendingWriteAction).where(
                    PendingWriteAction.id == action_id,
                    PendingWriteAction.tenant_id == auth.tenant_id,
                )
            )
        ).scalar_one_or_none()

    if not row:
        raise HTTPException(status_code=404, detail="Write action not found.")
    if row.status != "executed":
        raise HTTPException(status_code=409, detail=f"Cannot roll back action with status '{row.status}'.")

    connector = await connection_manager.get_connector(row.connection_id, tenant_id=auth.tenant_id)
    try:
        rb_res = await connector.rollback_write(
            operation_type=row.operation_type,
            target_table=row.target_table or "",
            backup_rows=row.backup_rows_json or [],
            primary_keys=row.primary_keys_json or [],
            timeout=settings.QUERY_TIMEOUT_SECONDS,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=sanitize_connection_error(exc))

    async with AsyncSessionLocal() as session:
        async with session.begin():
            fresh = (
                await session.execute(select(PendingWriteAction).where(PendingWriteAction.id == action_id))
            ).scalar_one()
            fresh.status = "rolled_back"
            fresh.decided_by_user_id = auth.user_id
            fresh.decided_by_email = auth.email
            fresh.decided_at = _utc_now_naive()
            await record_audit_event(
                action="hitl.rollback",
                auth=auth,
                resource_type="pending_write",
                resource_id=action_id,
                details={
                    "operation_type": row.operation_type,
                    "target_table": row.target_table,
                    "restored_rows": rb_res["restored_rows"],
                },
                session=session,
            )

    return {
        "success": True,
        "action_id": action_id,
        "status": "rolled_back",
        "restored_rows": rb_res["restored_rows"],
    }
