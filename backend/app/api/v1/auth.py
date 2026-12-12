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
    verify_password,
)
from app.models.entities import User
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

            user = User(
                id=uid,
                email=email,
                full_name=request.full_name.strip(),
                password_hash=hash_password(request.password),
                tenant_id=tenant_id,
                role=role,
            )
            session.add(user)
            await session.flush()
            workspaces = await ensure_user_default_workspace(session, user)

    token = create_access_token(user_id=uid, tenant_id=tenant_id, role=role, email=email)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "id": uid,
            "email": email,
            "full_name": request.full_name.strip(),
            "tenant_id": tenant_id,
            "role": role,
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
            workspaces = await ensure_user_default_workspace(session, user)

    token = create_access_token(
        user_id=user.id,
        tenant_id=user.tenant_id,
        role=user.role,
        email=user.email,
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
        },
        "workspaces": workspaces,
    }


@router.get("/me")
async def get_me(auth: AuthContext = Depends(get_current_auth)):
    async with AsyncSessionLocal() as session:
        async with session.begin():
            user = (await session.execute(select(User).where(User.id == auth.user_id))).scalar_one_or_none()
            if user:
                workspaces = await ensure_user_default_workspace(session, user)
                return {
                    "user_id": user.id,
                    "email": user.email,
                    "full_name": user.full_name,
                    "tenant_id": auth.tenant_id,
                    "role": auth.role,
                    "auth_type": auth.auth_type,
                    "workspaces": workspaces,
                }
    return {
        "user_id": auth.user_id,
        "email": auth.email,
        "full_name": auth.user_id,
        "tenant_id": auth.tenant_id,
        "role": auth.role,
        "auth_type": auth.auth_type,
        "workspaces": [
            {"id": auth.tenant_id, "name": "Workspace", "role": auth.role, "is_active": True, "member_count": 1}
        ],
    }
