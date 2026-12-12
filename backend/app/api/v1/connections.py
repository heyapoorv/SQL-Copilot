from pathlib import Path
from typing import Optional
import uuid
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel
from app.connectors.duckdb_connector import load_uploaded_file_to_duckdb, sanitize_table_name
from app.core.config import settings
from app.core.security import AuthContext, get_current_auth, require_roles
from app.services.audit_service import record_audit_event
from app.services.connection_manager import connection_manager

router = APIRouter()

ALLOWED_UPLOAD_EXTS = {".csv", ".xlsx", ".xls", ".parquet"}
MAX_UPLOAD_BYTES = 25 * 1024 * 1024  # 25 MB


class ConnectionCreateRequest(BaseModel):
    name: str
    connection_url: str
    read_only: bool = True


class ConnectionTestRequest(BaseModel):
    connection_url: str


class ConnectionUpdateRequest(BaseModel):
    read_only: Optional[bool] = None
    name: Optional[str] = None


@router.get("")
async def list_connections(auth: AuthContext = Depends(get_current_auth)):
    return {"connections": await connection_manager.list_connections(tenant_id=auth.tenant_id)}


@router.post("/test")
async def test_connection(
    request: ConnectionTestRequest,
    auth: AuthContext = Depends(require_roles("admin", "analyst")),
):
    return await connection_manager.test_connection(request.connection_url)


@router.post("")
async def create_connection(
    request: ConnectionCreateRequest,
    auth: AuthContext = Depends(require_roles("admin")),
):
    try:
        conn = await connection_manager.create_connection(
            name=request.name,
            connection_url=request.connection_url,
            read_only=request.read_only,
            tenant_id=auth.tenant_id,
        )
        await record_audit_event(
            action="connection.create",
            auth=auth,
            resource_type="connection",
            resource_id=conn["id"],
            details={"name": conn["name"], "dialect": conn["dialect"], "read_only": conn["read_only"]},
        )
        return {"success": True, "connection": conn}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/upload")
async def upload_dataset_connection(
    file: UploadFile = File(...),
    name: Optional[str] = Form(default=None),
    auth: AuthContext = Depends(require_roles("admin", "analyst")),
):
    """Uploads a CSV, Excel, or Parquet file into a managed DuckDB database connection."""
    filename = file.filename or "dataset.csv"
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_UPLOAD_EXTS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file format '{ext}'. Allowed: .csv, .xlsx, .xls, .parquet",
        )

    raw_bytes = await file.read()
    if len(raw_bytes) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Uploaded file exceeds 25 MB limit.")
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    tenant_dir = Path(settings.UPLOAD_DIR) / auth.tenant_id
    tenant_dir.mkdir(parents=True, exist_ok=True)
    upload_id = uuid.uuid4().hex[:10]
    temp_file = tenant_dir / f"raw_{upload_id}{ext}"
    duckdb_file = tenant_dir / f"ds_{upload_id}.duckdb"

    try:
        temp_file.write_bytes(raw_bytes)
        table_name = sanitize_table_name(filename)
        ingest_info = load_uploaded_file_to_duckdb(temp_file, table_name, duckdb_file)
    except Exception as exc:
        if duckdb_file.exists():
            duckdb_file.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=f"Failed to ingest dataset: {exc}")
    finally:
        temp_file.unlink(missing_ok=True)

    conn_name = (name or "").strip() or Path(filename).stem
    duckdb_url = f"duckdb:///{duckdb_file.resolve().as_posix()}"
    conn = await connection_manager.create_connection(
        name=conn_name,
        connection_url=duckdb_url,
        read_only=True,
        tenant_id=auth.tenant_id,
        skip_test=True,
    )
    await record_audit_event(
        action="connection.upload_dataset",
        auth=auth,
        resource_type="connection",
        resource_id=conn["id"],
        details={"table_name": ingest_info["table_name"], "row_count": ingest_info["row_count"]},
    )
    return {
        "success": True,
        "connection": conn,
        "table_name": ingest_info["table_name"],
        "row_count": ingest_info["row_count"],
        "columns": ingest_info["columns"],
    }


@router.patch("/{connection_id}")
async def update_connection(
    connection_id: str,
    request: ConnectionUpdateRequest,
    auth: AuthContext = Depends(require_roles("admin")),
):
    try:
        updated = await connection_manager.update_connection(
            connection_id=connection_id,
            tenant_id=auth.tenant_id,
            read_only=request.read_only,
            name=request.name,
        )
        await record_audit_event(
            action="connection.update",
            auth=auth,
            resource_type="connection",
            resource_id=connection_id,
            details={"read_only": updated.get("read_only"), "name": updated.get("name")},
        )
        return {"success": True, "connection": updated}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.delete("/{connection_id}")
async def delete_connection(
    connection_id: str,
    auth: AuthContext = Depends(require_roles("admin")),
):
    try:
        deleted = await connection_manager.delete_connection(
            connection_id, tenant_id=auth.tenant_id
        )
        if not deleted:
            raise HTTPException(status_code=404, detail="Connection not found")
        await record_audit_event(
            action="connection.delete",
            auth=auth,
            resource_type="connection",
            resource_id=connection_id,
        )
        return {"success": True, "deleted_id": connection_id}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
