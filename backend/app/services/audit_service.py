import logging
from typing import Any, Dict, Optional
import uuid

from app.core.security import AuthContext
from app.models.entities import AuditLog
from app.tools.postgres import AsyncSessionLocal

logger = logging.getLogger("copilot.services.audit")


async def record_audit_event(
    *,
    action: str,
    auth: Optional[AuthContext] = None,
    tenant_id: Optional[str] = None,
    user_id: Optional[str] = None,
    user_email: Optional[str] = None,
    user_role: Optional[str] = None,
    resource_type: Optional[str] = None,
    resource_id: Optional[str] = None,
    status: str = "success",
    details: Optional[Dict[str, Any]] = None,
    session=None,
) -> None:
    """Persist an audit log record safely without breaking primary requests on isolated test DBs."""
    entry = AuditLog(
        id=f"aud_{uuid.uuid4().hex[:12]}",
        tenant_id=tenant_id or (auth.tenant_id if auth else "default"),
        user_id=user_id or (auth.user_id if auth else "system"),
        user_email=user_email or (auth.email if auth else None),
        user_role=user_role or (auth.role if auth else "system"),
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        status=status,
        details_json=details or {},
    )
    if session is not None:
        session.add(entry)
        return

    try:
        async with AsyncSessionLocal() as db_session:
            async with db_session.begin():
                db_session.add(entry)
    except Exception as exc:
        logger.debug(f"Skipped audit log persistence for {action}: {exc}")
