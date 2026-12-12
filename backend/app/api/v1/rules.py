from typing import Optional
import uuid
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from app.core.security import AuthContext, get_current_auth, require_roles
from app.models.entities import BusinessRule
from app.tools.postgres import AsyncSessionLocal

router = APIRouter()


class BusinessRuleCreateRequest(BaseModel):
    connection_id: Optional[str] = "default"
    title: str = Field(..., min_length=1, max_length=255)
    rule_text: str = Field(..., min_length=1)


@router.get("")
async def list_rules(
    connection_id: Optional[str] = Query(default=None),
    auth: AuthContext = Depends(get_current_auth),
):
    async with AsyncSessionLocal() as session:
        stmt = select(BusinessRule).where(BusinessRule.tenant_id == auth.tenant_id)
        if connection_id:
            stmt = stmt.where(BusinessRule.connection_id == connection_id)
        rows = (await session.execute(stmt.order_by(BusinessRule.created_at.desc()))).scalars().all()
    return {
        "rules": [
            {
                "id": r.id,
                "connection_id": r.connection_id,
                "title": r.title,
                "rule_text": r.rule_text,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ]
    }


@router.post("")
async def create_rule(
    request: BusinessRuleCreateRequest,
    auth: AuthContext = Depends(require_roles("admin", "analyst")),
):
    rid = f"rule_{uuid.uuid4().hex[:10]}"
    cid = request.connection_id or "default"
    async with AsyncSessionLocal() as session:
        async with session.begin():
            row = BusinessRule(
                id=rid,
                tenant_id=auth.tenant_id,
                connection_id=cid,
                title=request.title.strip(),
                rule_text=request.rule_text.strip(),
            )
            session.add(row)
    return {
        "success": True,
        "rule": {
            "id": rid,
            "connection_id": cid,
            "title": request.title.strip(),
            "rule_text": request.rule_text.strip(),
        },
    }


@router.delete("/{rule_id}")
async def delete_rule(
    rule_id: str,
    auth: AuthContext = Depends(require_roles("admin", "analyst")),
):
    async with AsyncSessionLocal() as session:
        async with session.begin():
            row = (
                await session.execute(
                    select(BusinessRule).where(
                        BusinessRule.id == rule_id,
                        BusinessRule.tenant_id == auth.tenant_id,
                    )
                )
            ).scalar_one_or_none()
            if not row:
                raise HTTPException(status_code=404, detail="Business rule not found.")
            await session.delete(row)
    return {"deleted": True, "id": rule_id}
