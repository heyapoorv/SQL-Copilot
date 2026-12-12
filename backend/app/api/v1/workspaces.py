from typing import Any, Dict, List
import uuid
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from app.core.security import ALLOWED_ROLES, AuthContext, create_access_token, get_current_auth
from app.models.entities import User, Workspace, WorkspaceMember
from app.tools.postgres import AsyncSessionLocal

router = APIRouter()


class WorkspaceCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)


class WorkspaceUpdateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)


class WorkspaceInviteRequest(BaseModel):
    email: str
    role: str = "analyst"


async def ensure_user_default_workspace(session, user: User) -> List[Dict[str, Any]]:
    """Ensures the user has at least their primary workspace & membership record, returning all workspaces."""
    ws_id = user.tenant_id or "default"
    ws = (await session.execute(select(Workspace).where(Workspace.id == ws_id))).scalar_one_or_none()
    if not ws:
        ws = Workspace(
            id=ws_id,
            name="Default Workspace" if ws_id == "default" else f"{user.full_name}'s Workspace",
            owner_user_id=user.id,
        )
        session.add(ws)
        await session.flush()

    member = (
        await session.execute(
            select(WorkspaceMember).where(
                WorkspaceMember.workspace_id == ws_id,
                WorkspaceMember.user_id == user.id,
            )
        )
    ).scalar_one_or_none()
    if not member:
        session.add(
            WorkspaceMember(
                workspace_id=ws_id,
                user_id=user.id,
                role=user.role or "admin",
            )
        )
        await session.flush()

    return await fetch_user_workspaces(session, user.id, active_workspace_id=ws_id)


async def fetch_user_workspaces(
    session, user_id: str, active_workspace_id: str
) -> List[Dict[str, Any]]:
    rows = (
        await session.execute(
            select(Workspace, WorkspaceMember.role)
            .join(WorkspaceMember, Workspace.id == WorkspaceMember.workspace_id)
            .where(WorkspaceMember.user_id == user_id)
            .order_by(Workspace.created_at.asc())
        )
    ).all()

    items: List[Dict[str, Any]] = []
    for ws, role in rows:
        cnt = (
            await session.execute(
                select(func.count(WorkspaceMember.id)).where(WorkspaceMember.workspace_id == ws.id)
            )
        ).scalar() or 1
        items.append(
            {
                "id": ws.id,
                "name": ws.name,
                "role": role,
                "is_active": ws.id == active_workspace_id,
                "member_count": int(cnt),
                "created_at": ws.created_at.isoformat() if ws.created_at else None,
            }
        )
    return items


@router.get("")
async def list_workspaces(auth: AuthContext = Depends(get_current_auth)):
    async with AsyncSessionLocal() as session:
        async with session.begin():
            user = (await session.execute(select(User).where(User.id == auth.user_id))).scalar_one_or_none()
            if user:
                workspaces = await ensure_user_default_workspace(session, user)
            else:
                workspaces = [
                    {
                        "id": auth.tenant_id,
                        "name": "Service Workspace" if auth.tenant_id == "default" else auth.tenant_id,
                        "role": auth.role,
                        "is_active": True,
                        "member_count": 1,
                    }
                ]
    return {"workspaces": workspaces, "active_workspace_id": auth.tenant_id}


@router.post("")
async def create_workspace(
    request: WorkspaceCreateRequest,
    auth: AuthContext = Depends(get_current_auth),
):
    if auth.auth_type != "jwt":
        raise HTTPException(status_code=400, detail="Sign in with a user account to create workspaces.")

    ws_id = f"ws_{uuid.uuid4().hex[:10]}"
    clean_name = request.name.strip()
    async with AsyncSessionLocal() as session:
        async with session.begin():
            ws = Workspace(id=ws_id, name=clean_name, owner_user_id=auth.user_id)
            session.add(ws)
            await session.flush()
            session.add(WorkspaceMember(workspace_id=ws_id, user_id=auth.user_id, role="admin"))
            workspaces = await fetch_user_workspaces(session, auth.user_id, active_workspace_id=auth.tenant_id)

    return {
        "success": True,
        "workspace": {"id": ws_id, "name": clean_name, "role": "admin"},
        "workspaces": workspaces,
    }


@router.patch("/{workspace_id}")
async def rename_workspace(
    workspace_id: str,
    request: WorkspaceUpdateRequest,
    auth: AuthContext = Depends(get_current_auth),
):
    async with AsyncSessionLocal() as session:
        async with session.begin():
            member = (
                await session.execute(
                    select(WorkspaceMember).where(
                        WorkspaceMember.workspace_id == workspace_id,
                        WorkspaceMember.user_id == auth.user_id,
                    )
                )
            ).scalar_one_or_none()
            if not member or member.role != "admin":
                raise HTTPException(status_code=403, detail="Only workspace admins can rename a workspace.")
            ws = (await session.execute(select(Workspace).where(Workspace.id == workspace_id))).scalar_one_or_none()
            if not ws:
                raise HTTPException(status_code=404, detail="Workspace not found.")
            ws.name = request.name.strip()
    return {"success": True, "workspace": {"id": workspace_id, "name": request.name.strip()}}


@router.post("/{workspace_id}/switch")
async def switch_workspace(
    workspace_id: str,
    auth: AuthContext = Depends(get_current_auth),
):
    if auth.auth_type != "jwt":
        raise HTTPException(status_code=400, detail="Sign in with a user account to switch workspaces.")

    async with AsyncSessionLocal() as session:
        async with session.begin():
            user = (await session.execute(select(User).where(User.id == auth.user_id))).scalar_one_or_none()
            if not user:
                raise HTTPException(status_code=404, detail="User not found.")

            member = (
                await session.execute(
                    select(WorkspaceMember).where(
                        WorkspaceMember.workspace_id == workspace_id,
                        WorkspaceMember.user_id == auth.user_id,
                    )
                )
            ).scalar_one_or_none()
            if not member:
                raise HTTPException(status_code=403, detail="You are not a member of this workspace.")

            user.tenant_id = workspace_id
            user.role = member.role
            workspaces = await fetch_user_workspaces(session, user.id, active_workspace_id=workspace_id)

    new_token = create_access_token(
        user_id=user.id,
        tenant_id=workspace_id,
        role=member.role,
        email=user.email,
    )
    return {
        "access_token": new_token,
        "token_type": "bearer",
        "user": {
            "id": user.id,
            "email": user.email,
            "full_name": user.full_name,
            "tenant_id": workspace_id,
            "role": member.role,
        },
        "workspaces": workspaces,
    }


@router.get("/{workspace_id}/members")
async def list_workspace_members(
    workspace_id: str,
    auth: AuthContext = Depends(get_current_auth),
):
    async with AsyncSessionLocal() as session:
        membership = (
            await session.execute(
                select(WorkspaceMember).where(
                    WorkspaceMember.workspace_id == workspace_id,
                    WorkspaceMember.user_id == auth.user_id,
                )
            )
        ).scalar_one_or_none()
        if not membership:
            raise HTTPException(status_code=403, detail="Access denied to this workspace.")

        rows = (
            await session.execute(
                select(User.id, User.email, User.full_name, WorkspaceMember.role)
                .join(WorkspaceMember, User.id == WorkspaceMember.user_id)
                .where(WorkspaceMember.workspace_id == workspace_id)
            )
        ).all()

    return {
        "members": [
            {"user_id": uid, "email": email, "full_name": name, "role": role}
            for uid, email, name, role in rows
        ]
    }


@router.post("/{workspace_id}/members")
async def invite_workspace_member(
    workspace_id: str,
    request: WorkspaceInviteRequest,
    auth: AuthContext = Depends(get_current_auth),
):
    role = request.role.strip().lower()
    if role not in ALLOWED_ROLES:
        raise HTTPException(status_code=400, detail=f"Invalid role. Allowed: {sorted(ALLOWED_ROLES)}")

    target_email = request.email.strip().lower()
    async with AsyncSessionLocal() as session:
        async with session.begin():
            actor = (
                await session.execute(
                    select(WorkspaceMember).where(
                        WorkspaceMember.workspace_id == workspace_id,
                        WorkspaceMember.user_id == auth.user_id,
                    )
                )
            ).scalar_one_or_none()
            if not actor or actor.role != "admin":
                raise HTTPException(status_code=403, detail="Only workspace admins can add members.")

            target_user = (
                await session.execute(select(User).where(User.email == target_email))
            ).scalar_one_or_none()
            if not target_user:
                raise HTTPException(status_code=404, detail="No registered user found with that email.")

            existing = (
                await session.execute(
                    select(WorkspaceMember).where(
                        WorkspaceMember.workspace_id == workspace_id,
                        WorkspaceMember.user_id == target_user.id,
                    )
                )
            ).scalar_one_or_none()
            if existing:
                existing.role = role
            else:
                session.add(
                    WorkspaceMember(workspace_id=workspace_id, user_id=target_user.id, role=role)
                )

    return {
        "success": True,
        "member": {
            "user_id": target_user.id,
            "email": target_user.email,
            "full_name": target_user.full_name,
            "role": role,
        },
    }
