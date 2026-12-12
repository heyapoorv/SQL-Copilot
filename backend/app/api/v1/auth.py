import uuid
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from app.api.v1.workspaces import ensure_user_default_workspace
from app.core.security import (
    AuthContext,
    create_access_token,
    get_current_auth,
    hash_password,
    is_super_admin_email,
    verify_password,
)
from app.models.entities import User
from app.services.audit_service import record_audit_event
from app.tools.postgres import AsyncSessionLocal

router = APIRouter()


class RegisterRequest(BaseModel):
    email: str
    password: str = Field(..., min_length=6)
    full_name: str = Field(..., min_length=1)


class LoginRequest(BaseModel):
    email: str
    password: str


@router.post("/register")
async def register(request: RegisterRequest):
    email = request.email.strip().lower()
    if "@" not in email:
        raise HTTPException(status_code=400, detail="Valid email address is required.")

    async with AsyncSessionLocal() as session:
        async with session.begin():
            existing = (await session.execute(select(User).where(User.email == email))).scalar_one_or_none()
            if existing:
                raise HTTPException(status_code=409, detail="An account with this email already exists.")

            user_count = (await session.execute(select(func.count(User.id)))).scalar() or 0
            uid = f"usr_{uuid.uuid4().hex[:12]}"
            tenant_id = "default" if user_count == 0 else f"ws_{uid}"
            role = "admin"
            is_superuser = is_super_admin_email(email)

            user = User(
                id=uid,
                email=email,
                full_name=request.full_name.strip(),
                password_hash=hash_password(request.password),
                tenant_id=tenant_id,
                role=role,
                is_superuser=is_superuser,
                is_active=True,
            )
            session.add(user)
            await session.flush()
            workspaces = await ensure_user_default_workspace(session, user)
            await record_audit_event(
                action="auth.register",
                tenant_id=tenant_id,
                user_id=uid,
                user_email=email,
                user_role=role,
                resource_type="user",
                resource_id=uid,
                details={"is_superuser": is_superuser},
                session=session,
            )

    token = create_access_token(
        user_id=uid,
        tenant_id=tenant_id,
        role=role,
        email=email,
        is_superuser=is_superuser,
    )
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "id": uid,
            "email": email,
            "full_name": request.full_name.strip(),
            "tenant_id": tenant_id,
            "role": role,
            "is_superuser": is_superuser,
        },
        "workspaces": workspaces,
    }


@router.post("/login")
async def login(request: LoginRequest):
    email = request.email.strip().lower()
    async with AsyncSessionLocal() as session:
        async with session.begin():
            user = (await session.execute(select(User).where(User.email == email))).scalar_one_or_none()
            if not user or not verify_password(request.password, user.password_hash):
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Invalid email or password.",
                )
            if not user.is_active:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Account is disabled by an administrator.",
                )
            is_super = is_super_admin_email(user.email)
            if bool(user.is_superuser) != is_super:
                user.is_superuser = is_super
            workspaces = await ensure_user_default_workspace(session, user)
            await record_audit_event(
                action="auth.login",
                tenant_id=user.tenant_id,
                user_id=user.id,
                user_email=user.email,
                user_role=user.role,
                resource_type="user",
                resource_id=user.id,
                session=session,
            )

    token = create_access_token(
        user_id=user.id,
        tenant_id=user.tenant_id,
        role=user.role,
        email=user.email,
        is_superuser=is_super,
    )
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "id": user.id,
            "email": user.email,
            "full_name": user.full_name,
            "tenant_id": user.tenant_id,
            "role": user.role,
            "is_superuser": is_super,
        },
        "workspaces": workspaces,
    }


@router.get("/me")
async def get_me(auth: AuthContext = Depends(get_current_auth)):
    async with AsyncSessionLocal() as session:
        async with session.begin():
            user = (await session.execute(select(User).where(User.id == auth.user_id))).scalar_one_or_none()
            if user:
                if not user.is_active:
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail="Account is disabled by an administrator.",
                    )
                is_super = is_super_admin_email(user.email)
                if bool(user.is_superuser) != is_super:
                    user.is_superuser = is_super
                workspaces = await ensure_user_default_workspace(
                    session, user, active_workspace_id=auth.tenant_id
                )
                return {
                    "user_id": user.id,
                    "email": user.email,
                    "full_name": user.full_name,
                    "tenant_id": auth.tenant_id,
                    "role": auth.role,
                    "is_superuser": is_super,
                    "auth_type": auth.auth_type,
                    "workspaces": workspaces,
                }
    return {
        "user_id": auth.user_id,
        "email": auth.email,
        "full_name": auth.user_id,
        "tenant_id": auth.tenant_id,
        "role": auth.role,
        "is_superuser": bool(auth.is_superuser),
        "auth_type": auth.auth_type,
        "workspaces": [
            {"id": auth.tenant_id, "name": "Workspace", "role": auth.role, "is_active": True, "member_count": 1}
        ],
    }
