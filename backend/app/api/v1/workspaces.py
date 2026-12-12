from typing import Any, Dict, List, Optional
import uuid
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import desc, func, select
from app.core.security import ALLOWED_ROLES, AuthContext, create_access_token, get_current_auth, is_super_admin_email
from app.models.entities import User, Workspace, WorkspaceInvite, WorkspaceMember
from app.services.audit_service import record_audit_event
from app.tools.postgres import AsyncSessionLocal

router = APIRouter()


class WorkspaceCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)


class WorkspaceUpdateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)


class WorkspaceInviteRequest(BaseModel):
    email: str
    role: str = "analyst"


class WorkspaceMemberRoleRequest(BaseModel):
    role: str


async def ensure_user_default_workspace(
    session,
    user: User,
    active_workspace_id: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Ensures the user's primary workspace & membership record exist, returning their workspaces."""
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

    return await fetch_user_workspaces(
        session, user.id, active_workspace_id=active_workspace_id or ws_id
    )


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
                workspaces = await ensure_user_default_workspace(
                    session, user, active_workspace_id=auth.tenant_id
                )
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
            await record_audit_event(
                action="workspace.create",
                auth=auth,
                tenant_id=ws_id,
                resource_type="workspace",
                resource_id=ws_id,
                details={"name": clean_name},
                session=session,
            )
            workspaces = await fetch_user_workspaces(session, auth.user_id, active_workspace_id=auth.tenant_id)

    return {
        "success": True,
        "workspace": {"id": ws_id, "name": clean_name, "role": "admin"},
        "workspaces": workspaces,
    }


@router.get("/invites/mine")
async def list_my_pending_invites(auth: AuthContext = Depends(get_current_auth)):
    """Returns pending workspace invitations addressed to the currently signed-in user's email."""
    if auth.auth_type != "jwt":
        return {"invites": []}

    async with AsyncSessionLocal() as session:
        user = (await session.execute(select(User).where(User.id == auth.user_id))).scalar_one_or_none()
        target_email = (user.email if user else auth.email or "").strip().lower()
        if not target_email:
            return {"invites": []}

        rows = (
            await session.execute(
                select(WorkspaceInvite, Workspace.name)
                .join(Workspace, WorkspaceInvite.workspace_id == Workspace.id)
                .where(
                    WorkspaceInvite.email == target_email,
                    WorkspaceInvite.status == "pending",
                )
                .order_by(desc(WorkspaceInvite.created_at))
            )
        ).all()

    return {
        "invites": [
            {
                "id": inv.id,
                "workspace_id": inv.workspace_id,
                "workspace_name": ws_name,
                "email": inv.email,
                "role": inv.role,
                "invited_by_email": inv.invited_by_email,
                "status": inv.status,
                "created_at": inv.created_at.isoformat() if inv.created_at else None,
            }
            for inv, ws_name in rows
        ]
    }


@router.post("/invites/{invite_id}/accept")
async def accept_workspace_invite(
    invite_id: str,
    auth: AuthContext = Depends(get_current_auth),
):
    """Allows the invited recipient to explicitly accept a pending workspace invitation."""
    if auth.auth_type != "jwt":
        raise HTTPException(status_code=400, detail="Sign in with a user account to accept invites.")

    async with AsyncSessionLocal() as session:
        async with session.begin():
            user = (await session.execute(select(User).where(User.id == auth.user_id))).scalar_one_or_none()
            if not user:
                raise HTTPException(status_code=404, detail="User not found.")

            inv = (
                await session.execute(select(WorkspaceInvite).where(WorkspaceInvite.id == invite_id))
            ).scalar_one_or_none()
            if not inv or inv.email.strip().lower() != user.email.strip().lower():
                raise HTTPException(status_code=404, detail="Invitation not found.")
            if inv.status != "pending":
                raise HTTPException(status_code=409, detail=f"Invitation is already '{inv.status}'.")

            existing = (
                await session.execute(
                    select(WorkspaceMember).where(
                        WorkspaceMember.workspace_id == inv.workspace_id,
                        WorkspaceMember.user_id == user.id,
                    )
                )
            ).scalar_one_or_none()
            assigned_role = inv.role if inv.role in ALLOWED_ROLES else "analyst"
            if existing:
                existing.role = assigned_role
            else:
                session.add(
                    WorkspaceMember(
                        workspace_id=inv.workspace_id,
                        user_id=user.id,
                        role=assigned_role,
                    )
                )
            inv.status = "accepted"

            ws = (
                await session.execute(select(Workspace).where(Workspace.id == inv.workspace_id))
            ).scalar_one_or_none()
            await record_audit_event(
                action="workspace.invite_accept",
                auth=auth,
                tenant_id=inv.workspace_id,
                user_email=user.email,
                user_role=assigned_role,
                resource_type="workspace_invite",
                resource_id=inv.id,
                details={"workspace_name": ws.name if ws else inv.workspace_id},
                session=session,
            )
            workspaces = await fetch_user_workspaces(
                session, user.id, active_workspace_id=auth.tenant_id
            )

    return {
        "success": True,
        "workspace_id": inv.workspace_id,
        "workspace_name": ws.name if ws else inv.workspace_id,
        "role": assigned_role,
        "workspaces": workspaces,
    }


@router.post("/invites/{invite_id}/decline")
async def decline_workspace_invite(
    invite_id: str,
    auth: AuthContext = Depends(get_current_auth),
):
    """Allows the invited recipient to decline a pending workspace invitation."""
    if auth.auth_type != "jwt":
        raise HTTPException(status_code=400, detail="Sign in with a user account to decline invites.")

    async with AsyncSessionLocal() as session:
        async with session.begin():
            user = (await session.execute(select(User).where(User.id == auth.user_id))).scalar_one_or_none()
            if not user:
                raise HTTPException(status_code=404, detail="User not found.")

            inv = (
                await session.execute(select(WorkspaceInvite).where(WorkspaceInvite.id == invite_id))
            ).scalar_one_or_none()
            if not inv or inv.email.strip().lower() != user.email.strip().lower():
                raise HTTPException(status_code=404, detail="Invitation not found.")
            if inv.status != "pending":
                raise HTTPException(status_code=409, detail=f"Invitation is already '{inv.status}'.")

            inv.status = "declined"
            await record_audit_event(
                action="workspace.invite_decline",
                auth=auth,
                tenant_id=inv.workspace_id,
                user_email=user.email,
                resource_type="workspace_invite",
                resource_id=inv.id,
                session=session,
            )

    return {"success": True, "declined_invite_id": invite_id}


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
            await record_audit_event(
                action="workspace.rename",
                auth=auth,
                tenant_id=workspace_id,
                resource_type="workspace",
                resource_id=workspace_id,
                details={"name": ws.name},
                session=session,
            )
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
            if not user.is_active:
                raise HTTPException(status_code=403, detail="Your account is disabled by an administrator.")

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

            is_super = is_super_admin_email(user.email)
            user.is_superuser = is_super
            user.tenant_id = workspace_id
            user.role = member.role
            await record_audit_event(
                action="workspace.switch",
                auth=auth,
                tenant_id=workspace_id,
                user_email=user.email,
                user_role=member.role,
                resource_type="workspace",
                resource_id=workspace_id,
                session=session,
            )
            workspaces = await fetch_user_workspaces(session, user.id, active_workspace_id=workspace_id)

    new_token = create_access_token(
        user_id=user.id,
        tenant_id=workspace_id,
        role=member.role,
        email=user.email,
        is_superuser=is_super,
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
            "is_superuser": is_super,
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
                select(User.id, User.email, User.full_name, WorkspaceMember.role, User.is_active)
                .join(WorkspaceMember, User.id == WorkspaceMember.user_id)
                .where(WorkspaceMember.workspace_id == workspace_id)
                .order_by(WorkspaceMember.created_at.asc())
            )
        ).all()

        invites = (
            await session.execute(
                select(WorkspaceInvite)
                .where(
                    WorkspaceInvite.workspace_id == workspace_id,
                    WorkspaceInvite.status == "pending",
                )
                .order_by(desc(WorkspaceInvite.created_at))
            )
        ).scalars().all()

    return {
        "members": [
            {
                "user_id": uid,
                "email": email,
                "full_name": name,
                "role": role,
                "is_active": bool(is_active),
            }
            for uid, email, name, role, is_active in rows
        ],
        "pending_invites": [
            {
                "id": inv.id,
                "email": inv.email,
                "role": inv.role,
                "invited_by_email": inv.invited_by_email,
                "status": inv.status,
                "created_at": inv.created_at.isoformat() if inv.created_at else None,
            }
            for inv in invites
        ],
    }


@router.post("/{workspace_id}/members")
async def invite_workspace_member(
    workspace_id: str,
    request: WorkspaceInviteRequest,
    auth: AuthContext = Depends(get_current_auth),
):
    """Send an explicit pending invitation (or update role if already a member)."""
    role = request.role.strip().lower()
    if role not in ALLOWED_ROLES:
        raise HTTPException(status_code=400, detail=f"Invalid role. Allowed: {sorted(ALLOWED_ROLES)}")

    target_email = request.email.strip().lower()
    if "@" not in target_email:
        raise HTTPException(status_code=400, detail="Valid email address is required.")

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
                raise HTTPException(status_code=403, detail="Only workspace admins can send invites.")

            target_user = (
                await session.execute(select(User).where(User.email == target_email))
            ).scalar_one_or_none()

            if target_user:
                existing_member = (
                    await session.execute(
                        select(WorkspaceMember).where(
                            WorkspaceMember.workspace_id == workspace_id,
                            WorkspaceMember.user_id == target_user.id,
                        )
                    )
                ).scalar_one_or_none()
                if existing_member:
                    existing_member.role = role
                    if target_user.tenant_id == workspace_id:
                        target_user.role = role
                    await record_audit_event(
                        action="workspace.member_role_update",
                        auth=auth,
                        tenant_id=workspace_id,
                        resource_type="workspace_member",
                        resource_id=target_user.id,
                        details={"email": target_user.email, "role": role},
                        session=session,
                    )
                    return {
                        "success": True,
                        "status": "updated_member",
                        "member": {
                            "user_id": target_user.id,
                            "email": target_user.email,
                            "full_name": target_user.full_name,
                            "role": role,
                        },
                    }

            existing_inv = (
                await session.execute(
                    select(WorkspaceInvite).where(
                        WorkspaceInvite.workspace_id == workspace_id,
                        WorkspaceInvite.email == target_email,
                        WorkspaceInvite.status == "pending",
                    )
                )
            ).scalar_one_or_none()
            if existing_inv:
                existing_inv.role = role
                existing_inv.invited_by_email = auth.email
                inv_id = existing_inv.id
            else:
                inv_id = f"inv_{uuid.uuid4().hex[:10]}"
                session.add(
                    WorkspaceInvite(
                        id=inv_id,
                        workspace_id=workspace_id,
                        email=target_email,
                        role=role,
                        invited_by_email=auth.email,
                        status="pending",
                    )
                )

            await record_audit_event(
                action="workspace.invite_sent",
                auth=auth,
                tenant_id=workspace_id,
                resource_type="workspace_invite",
                resource_id=inv_id,
                details={"email": target_email, "role": role},
                session=session,
            )

    return {
        "success": True,
        "status": "invited",
        "invite": {
            "id": inv_id,
            "workspace_id": workspace_id,
            "email": target_email,
            "role": role,
            "status": "pending",
        },
    }


@router.patch("/{workspace_id}/members/{member_user_id}")
async def update_workspace_member_role(
    workspace_id: str,
    member_user_id: str,
    request: WorkspaceMemberRoleRequest,
    auth: AuthContext = Depends(get_current_auth),
):
    role = request.role.strip().lower()
    if role not in ALLOWED_ROLES:
        raise HTTPException(status_code=400, detail=f"Invalid role. Allowed: {sorted(ALLOWED_ROLES)}")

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
                raise HTTPException(status_code=403, detail="Only workspace admins can update roles.")

            target = (
                await session.execute(
                    select(WorkspaceMember).where(
                        WorkspaceMember.workspace_id == workspace_id,
                        WorkspaceMember.user_id == member_user_id,
                    )
                )
            ).scalar_one_or_none()
            if not target:
                raise HTTPException(status_code=404, detail="Workspace member not found.")

            if target.role == "admin" and role != "admin":
                admin_count = (
                    await session.execute(
                        select(func.count(WorkspaceMember.id)).where(
                            WorkspaceMember.workspace_id == workspace_id,
                            WorkspaceMember.role == "admin",
                        )
                    )
                ).scalar() or 0
                if admin_count <= 1:
                    raise HTTPException(
                        status_code=400,
                        detail="Cannot demote the last admin in this workspace.",
                    )

            target.role = role
            target_user = (
                await session.execute(select(User).where(User.id == member_user_id))
            ).scalar_one_or_none()
            if target_user and target_user.tenant_id == workspace_id:
                target_user.role = role

            await record_audit_event(
                action="workspace.member_role_update",
                auth=auth,
                tenant_id=workspace_id,
                resource_type="workspace_member",
                resource_id=member_user_id,
                details={"email": target_user.email if target_user else member_user_id, "role": role},
                session=session,
            )

    return {"success": True, "user_id": member_user_id, "role": role}


@router.delete("/{workspace_id}/members/{member_user_id}")
async def remove_workspace_member(
    workspace_id: str,
    member_user_id: str,
    auth: AuthContext = Depends(get_current_auth),
):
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
                raise HTTPException(status_code=403, detail="Only workspace admins can remove members.")

            target = (
                await session.execute(
                    select(WorkspaceMember).where(
                        WorkspaceMember.workspace_id == workspace_id,
                        WorkspaceMember.user_id == member_user_id,
                    )
                )
            ).scalar_one_or_none()
            if not target:
                raise HTTPException(status_code=404, detail="Workspace member not found.")

            if target.role == "admin":
                admin_count = (
                    await session.execute(
                        select(func.count(WorkspaceMember.id)).where(
                            WorkspaceMember.workspace_id == workspace_id,
                            WorkspaceMember.role == "admin",
                        )
                    )
                ).scalar() or 0
                if admin_count <= 1:
                    raise HTTPException(
                        status_code=400,
                        detail="Cannot remove the last admin from this workspace.",
                    )

            target_user = (
                await session.execute(select(User).where(User.id == member_user_id))
            ).scalar_one_or_none()
            await session.delete(target)
            await record_audit_event(
                action="workspace.member_remove",
                auth=auth,
                tenant_id=workspace_id,
                resource_type="workspace_member",
                resource_id=member_user_id,
                details={"email": target_user.email if target_user else member_user_id},
                session=session,
            )

    return {"success": True, "removed_user_id": member_user_id}


@router.delete("/{workspace_id}/invites/{invite_id}")
async def revoke_workspace_invite(
    workspace_id: str,
    invite_id: str,
    auth: AuthContext = Depends(get_current_auth),
):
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
                raise HTTPException(status_code=403, detail="Only workspace admins can revoke invites.")

            inv = (
                await session.execute(
                    select(WorkspaceInvite).where(
                        WorkspaceInvite.id == invite_id,
                        WorkspaceInvite.workspace_id == workspace_id,
                    )
                )
            ).scalar_one_or_none()
            if not inv:
                raise HTTPException(status_code=404, detail="Pending invite not found.")
            await session.delete(inv)
            await record_audit_event(
                action="workspace.invite_revoke",
                auth=auth,
                tenant_id=workspace_id,
                resource_type="workspace_invite",
                resource_id=invite_id,
                details={"email": inv.email},
                session=session,
            )

    return {"success": True, "revoked_invite_id": invite_id}
