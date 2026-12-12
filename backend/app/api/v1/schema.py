import asyncio
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select, text
from app.core.config import settings
from app.core.security import AuthContext, get_current_auth, require_roles
from app.schemas.indexing_response import IndexingStatus
from app.services.connection_manager import connection_manager
from app.services.indexing_service import IndexingService
from app.tools.postgres import AsyncSessionLocal
from app.tools.postgres_inspector import PostgresInspector
from app.tools.result_formatter import ResultFormatter

router = APIRouter()


def get_indexing_service() -> IndexingService:
    return IndexingService()


@router.post("/index-schema", response_model=IndexingStatus)
async def index_schema(
    connection_id: Optional[str] = Query(default="default"),
    service: IndexingService = Depends(get_indexing_service),
    auth: AuthContext = Depends(require_roles("admin", "analyst")),
):
    return await service.run_indexing_pipeline(connection_id=connection_id, tenant_id=auth.tenant_id)


@router.get("/index-status")
async def index_status(
    connection_id: Optional[str] = Query(default="default"),
    auth: AuthContext = Depends(get_current_auth),
):
    try:
        from app.models.entities import SchemaSnapshot

        async with AsyncSessionLocal() as session:
            count = (
                await session.execute(
                    select(func.count(SchemaSnapshot.id)).where(
                        SchemaSnapshot.tenant_id == auth.tenant_id,
                        SchemaSnapshot.connection_id == (connection_id or "default"),
                    )
                )
            ).scalar() or 0
        return {"status": "ready" if count > 0 else "not_indexed", "indexed_tables": count}
    except Exception:
        return {"status": "unavailable", "indexed_tables": 0}


@router.post("/reindex", response_model=IndexingStatus)
async def reindex(
    connection_id: Optional[str] = Query(default="default"),
    service: IndexingService = Depends(get_indexing_service),
    auth: AuthContext = Depends(require_roles("admin", "analyst")),
):
    return await service.run_indexing_pipeline(connection_id=connection_id, tenant_id=auth.tenant_id)


@router.post("/schema/search")
async def search_schema(
    query: str,
    connection_id: Optional[str] = Query(default="default"),
    top_k: int = Query(default=5, ge=1, le=25),
    service: IndexingService = Depends(get_indexing_service),
    auth: AuthContext = Depends(get_current_auth),
):
    results = await service.search_schema(
        query=query, connection_id=connection_id, top_k=top_k, tenant_id=auth.tenant_id
    )
    return {"query": query, "results": results}


@router.get("/schema/tables")
async def get_tables(
    connection_id: Optional[str] = Query(default="default"),
    auth: AuthContext = Depends(get_current_auth),
):
    """Returns all tables, columns, primary keys, and foreign keys for the active connection."""
    inspector = PostgresInspector()
    try:
        raw_metadata = await inspector.inspect_schema(
            connection_id=connection_id, tenant_id=auth.tenant_id
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return [
        {
            "name": table_name,
            "schema": meta.get("schema", "public"),
            "columns": meta.get("columns", []),
            "primary_keys": meta.get("primary_keys", []),
            "foreign_keys": meta.get("foreign_keys", []),
        }
        for table_name, meta in raw_metadata.items()
    ]


@router.get("/schema/data/{table_name}")
async def get_table_data(
    table_name: str,
    limit: int = Query(default=50, ge=1, le=500),
    connection_id: Optional[str] = Query(default="default"),
    auth: AuthContext = Depends(get_current_auth),
):
    """Returns a read-only, timeout-bounded sample of data from any supported connector."""
    inspector = PostgresInspector()
    try:
        raw_metadata = await inspector.inspect_schema(
            connection_id=connection_id, tenant_id=auth.tenant_id, include_samples=False
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    if table_name not in raw_metadata:
        raise HTTPException(status_code=404, detail="Table or collection not found")

    connector = await connection_manager.get_connector(connection_id, tenant_id=auth.tenant_id)
    schema_name = raw_metadata[table_name].get("schema")
    formatted = await connector.get_sample_data(
        table_name=table_name,
        limit=limit,
        schema_name=schema_name,
        timeout=settings.QUERY_TIMEOUT_SECONDS,
    )
    return {"columns": formatted["columns"], "rows": formatted["rows"]}
