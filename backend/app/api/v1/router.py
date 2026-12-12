from fastapi import APIRouter
from app.api.v1 import (
    admin,
    analytics,
    auth,
    chat,
    connections,
    execute,
    health,
    history,
    rules,
    schema,
    workspaces,
)

api_router = APIRouter()

api_router.include_router(health.router)
api_router.include_router(auth.router, prefix="/auth", tags=["auth"])
api_router.include_router(workspaces.router, prefix="/workspaces", tags=["workspaces"])
api_router.include_router(admin.router, prefix="/admin", tags=["admin"])
api_router.include_router(schema.router)
api_router.include_router(chat.router)
api_router.include_router(execute.router)
api_router.include_router(history.router, prefix="/history", tags=["history"])
api_router.include_router(analytics.router, prefix="/analytics", tags=["analytics"])
api_router.include_router(connections.router, prefix="/connections", tags=["connections"])
api_router.include_router(rules.router, prefix="/rules", tags=["rules"])
