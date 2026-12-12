from fastapi import APIRouter, Depends
from sqlalchemy import delete
from app.agents.memory import MemoryAgent
from app.core.security import AuthContext, get_current_auth, require_roles
from app.models.entities import QueryHistoryRecord
from app.tools.postgres import AsyncSessionLocal

router = APIRouter()
memory_agent = MemoryAgent()


@router.get("/all")
async def get_all_history(auth: AuthContext = Depends(get_current_auth)):
    """Retrieves all chat sessions for the authenticated tenant."""
    sessions = await memory_agent.get_all_sessions(tenant_id=auth.tenant_id)
    return {"sessions": sessions}


@router.get("/{conversation_id}")
async def get_history(
    conversation_id: str,
    auth: AuthContext = Depends(get_current_auth),
):
    """Retrieves conversation history for a specific tenant session."""
    history = await memory_agent.load_context(conversation_id, tenant_id=auth.tenant_id)
    return {"conversation_id": conversation_id, "history": history}


@router.delete("/{conversation_id}")
async def delete_history(
    conversation_id: str,
    auth: AuthContext = Depends(require_roles("admin", "analyst")),
):
    """Deletes a tenant conversation's history."""
    await memory_agent.delete_context(conversation_id, tenant_id=auth.tenant_id)
    try:
        async with AsyncSessionLocal() as session:
            async with session.begin():
                await session.execute(
                    delete(QueryHistoryRecord).where(
                        QueryHistoryRecord.tenant_id == auth.tenant_id,
                        QueryHistoryRecord.session_id == conversation_id,
                    )
                )
    except Exception:
        pass
    return {"deleted": True, "conversation_id": conversation_id}
