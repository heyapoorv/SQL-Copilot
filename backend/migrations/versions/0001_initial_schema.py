"""initial schema

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-12 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0001_initial"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "customers",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("revenue", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "orders",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("customer_id", sa.Integer(), nullable=False),
        sa.Column("amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.ForeignKeyConstraint(["customer_id"], ["customers.id"]),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "workflow_logs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("tenant_id", sa.String(length=128), nullable=False),
        sa.Column("session_id", sa.String(length=128), nullable=False),
        sa.Column("intent", sa.String(length=64), nullable=True),
        sa.Column("node_name", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_workflow_logs_tenant_id", "workflow_logs", ["tenant_id"], unique=False)
    op.create_index("ix_workflow_logs_session_id", "workflow_logs", ["session_id"], unique=False)
    op.create_index("ix_workflow_logs_created_at", "workflow_logs", ["created_at"], unique=False)

    op.create_table(
        "query_history",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("tenant_id", sa.String(length=128), nullable=False),
        sa.Column("session_id", sa.String(length=128), nullable=False),
        sa.Column("connection_id", sa.String(length=64), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("intent", sa.String(length=64), nullable=True),
        sa.Column("generated_sql", sa.Text(), nullable=True),
        sa.Column("tables_used", sa.JSON(), nullable=True),
        sa.Column("validation_status", sa.String(length=32), nullable=True),
        sa.Column("repair_attempts", sa.Integer(), nullable=False),
        sa.Column("row_count", sa.Integer(), nullable=False),
        sa.Column("execution_time_ms", sa.Float(), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=False),
        sa.Column("output_tokens", sa.Integer(), nullable=False),
        sa.Column("success", sa.Boolean(), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("assistant_message", sa.Text(), nullable=True),
        sa.Column("insights", sa.JSON(), nullable=True),
        sa.Column("visualization", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_query_history_tenant_id", "query_history", ["tenant_id"], unique=False)
    op.create_index("ix_query_history_session_id", "query_history", ["session_id"], unique=False)
    op.create_index("ix_query_history_created_at", "query_history", ["created_at"], unique=False)

    op.create_table(
        "schema_snapshots",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("tenant_id", sa.String(length=128), nullable=False),
        sa.Column("connection_id", sa.String(length=64), nullable=False),
        sa.Column("table_name", sa.String(length=255), nullable=False),
        sa.Column("schema_name", sa.String(length=128), nullable=False),
        sa.Column("hash_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("columns_json", sa.JSON(), nullable=False),
        sa.Column("semantic_summary", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_schema_snapshots_tenant_id", "schema_snapshots", ["tenant_id"], unique=False)
    op.create_index("ix_schema_snapshots_connection_id", "schema_snapshots", ["connection_id"], unique=False)

    op.create_table(
        "db_connections",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("tenant_id", sa.String(length=128), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("dialect", sa.String(length=32), nullable=False),
        sa.Column("connection_url", sa.Text(), nullable=False),
        sa.Column("read_only", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_db_connections_tenant_id", "db_connections", ["tenant_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_db_connections_tenant_id", table_name="db_connections")
    op.drop_table("db_connections")
    op.drop_index("ix_schema_snapshots_connection_id", table_name="schema_snapshots")
    op.drop_index("ix_schema_snapshots_tenant_id", table_name="schema_snapshots")
    op.drop_table("schema_snapshots")
    op.drop_index("ix_query_history_created_at", table_name="query_history")
    op.drop_index("ix_query_history_session_id", table_name="query_history")
    op.drop_index("ix_query_history_tenant_id", table_name="query_history")
    op.drop_table("query_history")
    op.drop_index("ix_workflow_logs_created_at", table_name="workflow_logs")
    op.drop_index("ix_workflow_logs_session_id", table_name="workflow_logs")
    op.drop_index("ix_workflow_logs_tenant_id", table_name="workflow_logs")
    op.drop_table("workflow_logs")
    op.drop_table("orders")
    op.drop_table("customers")
