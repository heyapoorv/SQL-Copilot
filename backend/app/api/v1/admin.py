from typing import Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc, func, select

from app.core.security import AuthContext, is_super_admin_email, require_roles, require_superuser
from app.models.entities import (
    AuditLog,
    DatabaseConnection,
    PendingWriteAction,
    User,
    Workspace,
    WorkspaceMember,
)
from app.tools.postgres import AsyncSessionLocal

router = APIRouter()


def _serialize_audit_row(r: AuditLog) -> dict:
    return {
        "id": r.id,
        "tenant_id": r.tenant_id,
        "user_id": r.user_id,
        "user_email": r.user_email,
        "user_role": r.user_role,
        "action": r.action,
        "resource_type": r.resource_type,
        "resource_id": r.resource_id,
        "status": r.status,
        "details": r.details_json or {},
        "created_at": r.created_at.isoformat() if r.created_at else None,
    }


@router.get("/audit")
async def list_workspace_audit_logs(
    action: Optional[str] = Query(default=None),
    user_email: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    auth: AuthContext = Depends(require_roles("admin")),
):
    """Returns audit log entries scoped to the active workspace for workspace admins."""
    async with AsyncSessionLocal() as session:
        stmt = select(AuditLog).where(AuditLog.tenant_id == auth.tenant_id)
        if action and action.strip():
            stmt = stmt.where(AuditLog.action.ilike(f"%{action.strip()}%"))
        if user_email and user_email.strip():
            stmt = stmt.where(AuditLog.user_email.ilike(f"%{user_email.strip()}%"))
        rows = (
            await session.execute(stmt.order_by(desc(AuditLog.created_at)).limit(limit))
        ).scalars().all()

    return {"logs": [_serialize_audit_row(r) for r in rows], "workspace_id": auth.tenant_id}


@router.get("/overview")
async def platform_overview(auth: AuthContext = Depends(require_superuser())):
    """Read-only platform-wide monitoring overview (Super-Admin monitor only)."""
    async with AsyncSessionLocal() as session:
        total_users = (await session.execute(select(func.count(User.id)))).scalar() or 0
        active_users = (
            await session.execute(select(func.count(User.id)).where(User.is_active.is_(True)))
        ).scalar() or 0
        total_workspaces = (await session.execute(select(func.count(Workspace.id)))).scalar() or 0
        total_connections = (
            await session.execute(select(func.count(DatabaseConnection.id)))
        ).scalar() or 0
        pending_writes = (
            await session.execute(
                select(func.count(PendingWriteAction.id)).where(PendingWriteAction.status == "pending")
            )
        ).scalar() or 0
        total_audit_events = (await session.execute(select(func.count(AuditLog.id)))).scalar() or 0

        ws_rows = (
            await session.execute(select(Workspace).order_by(Workspace.created_at.asc()))
        ).scalars().all()
        workspaces = []
        for ws in ws_rows:
            m_cnt = (
                await session.execute(
                    select(func.count(WorkspaceMember.id)).where(WorkspaceMember.workspace_id == ws.id)
                )
            ).scalar() or 0
            c_cnt = (
                await session.execute(
                    select(func.count(DatabaseConnection.id)).where(
                        DatabaseConnection.tenant_id == ws.id
                    )
                )
            ).scalar() or 0
            workspaces.append(
                {
                    "id": ws.id,
                    "name": ws.name,
                    "owner_user_id": ws.owner_user_id,
                    "member_count": int(m_cnt),
                    "connection_count": int(c_cnt),
                    "created_at": ws.created_at.isoformat() if ws.created_at else None,
                }
            )

    return {
        "metrics": {
            "total_users": int(total_users),
            "active_users": int(active_users),
            "total_workspaces": int(total_workspaces),
            "total_connections": int(total_connections),
            "pending_writes": int(pending_writes),
            "total_audit_events": int(total_audit_events),
        },
        "workspaces": workspaces,
    }


@router.get("/users")
async def list_platform_users(auth: AuthContext = Depends(require_superuser())):
    """Read-only list of all platform users (Super-Admin monitor only)."""
    async with AsyncSessionLocal() as session:
        users = (await session.execute(select(User).order_by(User.created_at.asc()))).scalars().all()
        items = []
        for u in users:
            ws_cnt = (
                await session.execute(
                    select(func.count(WorkspaceMember.id)).where(WorkspaceMember.user_id == u.id)
                )
            ).scalar() or 0
            items.append(
                {
                    "id": u.id,
                    "email": u.email,
                    "full_name": u.full_name,
                    "active_workspace_id": u.tenant_id,
                    "role": u.role,
                    "is_superuser": is_super_admin_email(u.email) or bool(u.is_superuser),
                    "is_active": bool(u.is_active),
                    "workspace_count": int(ws_cnt),
                    "created_at": u.created_at.isoformat() if u.created_at else None,
                }
            )
    return {"users": items}


@router.get("/audit/global")
async def list_global_audit_logs(
    action: Optional[str] = Query(default=None),
    user_email: Optional[str] = Query(default=None),
    limit: int = Query(default=150, ge=1, le=500),
    auth: AuthContext = Depends(require_superuser()),
):
    """Read-only cross-workspace audit stream (Super-Admin monitor only)."""
    async with AsyncSessionLocal() as session:
        stmt = select(AuditLog)
        if action and action.strip():
            stmt = stmt.where(AuditLog.action.ilike(f"%{action.strip()}%"))
        if user_email and user_email.strip():
            stmt = stmt.where(AuditLog.user_email.ilike(f"%{user_email.strip()}%"))
        rows = (
            await session.execute(stmt.order_by(desc(AuditLog.created_at)).limit(limit))
        ).scalars().all()

    return {"logs": [_serialize_audit_row(r) for r in rows]}
