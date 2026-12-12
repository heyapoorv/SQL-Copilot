from datetime import datetime, timezone
from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Integer, JSON, Numeric, String, Text
from app.tools.postgres import Base


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Customer(Base):
    __tablename__ = "customers"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(255), nullable=False)
    revenue = Column(Numeric(12, 2), nullable=False, default=0)


class Order(Base):
    __tablename__ = "orders"

    id = Column(Integer, primary_key=True, autoincrement=True)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=False)
    amount = Column(Numeric(12, 2), nullable=False, default=0)


class WorkflowLog(Base):
    __tablename__ = "workflow_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    tenant_id = Column(String(128), nullable=False, default="default", index=True)
    session_id = Column(String(128), nullable=False, index=True)
    intent = Column(String(64), nullable=True, default="chat")
    node_name = Column(String(64), nullable=False)
    status = Column(String(32), nullable=False)
    duration_ms = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, default=_utc_now_naive, nullable=False, index=True)


class QueryHistoryRecord(Base):
    __tablename__ = "query_history"

    id = Column(Integer, primary_key=True, autoincrement=True)
    tenant_id = Column(String(128), nullable=False, default="default", index=True)
    session_id = Column(String(128), nullable=False, index=True)
    connection_id = Column(String(64), nullable=False, default="default")
    question = Column(Text, nullable=False)
    intent = Column(String(64), nullable=True)
    generated_sql = Column(Text, nullable=True)
    tables_used = Column(JSON, nullable=True)
    validation_status = Column(String(32), nullable=True)
    repair_attempts = Column(Integer, nullable=False, default=0)
    row_count = Column(Integer, nullable=False, default=0)
    execution_time_ms = Column(Float, nullable=False, default=0.0)
    input_tokens = Column(Integer, nullable=False, default=0)
    output_tokens = Column(Integer, nullable=False, default=0)
    success = Column(Boolean, nullable=False, default=True)
    error = Column(Text, nullable=True)
    assistant_message = Column(Text, nullable=True)
    insights = Column(JSON, nullable=True)
    visualization = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=_utc_now_naive, nullable=False, index=True)


class SchemaSnapshot(Base):
    __tablename__ = "schema_snapshots"

    id = Column(Integer, primary_key=True, autoincrement=True)
    tenant_id = Column(String(128), nullable=False, default="default", index=True)
    connection_id = Column(String(64), nullable=False, default="default", index=True)
    table_name = Column(String(255), nullable=False)
    schema_name = Column(String(128), nullable=False, default="public")
    hash_fingerprint = Column(String(64), nullable=False)
    columns_json = Column(JSON, nullable=False)
    semantic_summary = Column(Text, nullable=False)
    updated_at = Column(DateTime, default=_utc_now_naive, onupdate=_utc_now_naive, nullable=False)


class DatabaseConnection(Base):
    __tablename__ = "db_connections"

    id = Column(String(64), primary_key=True)
    tenant_id = Column(String(128), nullable=False, default="default", index=True)
    name = Column(String(255), nullable=False)
    dialect = Column(String(32), nullable=False, default="postgresql")
    connection_url = Column(Text, nullable=False)
    read_only = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, default=_utc_now_naive, nullable=False)


class User(Base):
    __tablename__ = "users"

    id = Column(String(64), primary_key=True)
    email = Column(String(255), nullable=False, unique=True, index=True)
    full_name = Column(String(255), nullable=False)
    password_hash = Column(Text, nullable=False)
    tenant_id = Column(String(128), nullable=False, default="default", index=True)
    role = Column(String(32), nullable=False, default="admin")
    is_superuser = Column(Boolean, nullable=False, default=False)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, default=_utc_now_naive, nullable=False)


class Workspace(Base):
    __tablename__ = "workspaces"

    id = Column(String(64), primary_key=True)
    name = Column(String(255), nullable=False)
    owner_user_id = Column(String(64), ForeignKey("users.id"), nullable=False, index=True)
    created_at = Column(DateTime, default=_utc_now_naive, nullable=False)


class WorkspaceMember(Base):
    __tablename__ = "workspace_members"

    id = Column(Integer, primary_key=True, autoincrement=True)
    workspace_id = Column(String(64), ForeignKey("workspaces.id"), nullable=False, index=True)
    user_id = Column(String(64), ForeignKey("users.id"), nullable=False, index=True)
    role = Column(String(32), nullable=False, default="analyst")
    created_at = Column(DateTime, default=_utc_now_naive, nullable=False)


class BusinessRule(Base):
    __tablename__ = "business_rules"

    id = Column(String(64), primary_key=True)
    tenant_id = Column(String(128), nullable=False, default="default", index=True)
    connection_id = Column(String(64), nullable=False, default="default", index=True)
    title = Column(String(255), nullable=False)
    rule_text = Column(Text, nullable=False)
    created_at = Column(DateTime, default=_utc_now_naive, nullable=False)


class PendingWriteAction(Base):
    __tablename__ = "pending_write_actions"

    id = Column(String(64), primary_key=True)
    tenant_id = Column(String(128), nullable=False, default="default", index=True)
    user_id = Column(String(128), nullable=False, default="local-dev")
    proposed_by_email = Column(String(255), nullable=True)
    session_id = Column(String(128), nullable=False, index=True)
    connection_id = Column(String(64), nullable=False, default="default")
    dialect = Column(String(32), nullable=False, default="postgresql")
    operation_type = Column(String(32), nullable=False)
    target_table = Column(String(255), nullable=True)
    query_text = Column(Text, nullable=False)
    estimated_rows = Column(Integer, nullable=True)
    affected_rows = Column(Integer, nullable=True)
    primary_keys_json = Column(JSON, nullable=True)
    backup_rows_json = Column(JSON, nullable=True)
    status = Column(String(32), nullable=False, default="pending", index=True)
    decided_by_user_id = Column(String(64), nullable=True)
    decided_by_email = Column(String(255), nullable=True)
    error = Column(Text, nullable=True)
    created_at = Column(DateTime, default=_utc_now_naive, nullable=False)
    decided_at = Column(DateTime, nullable=True)


class WorkspaceInvite(Base):
    __tablename__ = "workspace_invites"

    id = Column(String(64), primary_key=True)
    workspace_id = Column(String(64), ForeignKey("workspaces.id"), nullable=False, index=True)
    email = Column(String(255), nullable=False, index=True)
    role = Column(String(32), nullable=False, default="analyst")
    invited_by_email = Column(String(255), nullable=True)
    status = Column(String(32), nullable=False, default="pending", index=True)
    created_at = Column(DateTime, default=_utc_now_naive, nullable=False)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(String(64), primary_key=True)
    tenant_id = Column(String(128), nullable=False, default="default", index=True)
    user_id = Column(String(64), nullable=False, default="local-dev", index=True)
    user_email = Column(String(255), nullable=True)
    user_role = Column(String(32), nullable=False, default="admin")
    action = Column(String(64), nullable=False, index=True)
    resource_type = Column(String(64), nullable=True)
    resource_id = Column(String(128), nullable=True)
    status = Column(String(32), nullable=False, default="success")
    details_json = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=_utc_now_naive, nullable=False, index=True)
