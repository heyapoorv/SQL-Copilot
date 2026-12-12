"""pending write actions for human-in-the-loop CRUD

Revision ID: 0003_pending_writes
Revises: 0002_users_rules
Create Date: 2026-12-12 00:02:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0003_pending_writes"
down_revision: Union[str, Sequence[str], None] = "0002_users_rules"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "pending_write_actions",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("tenant_id", sa.String(length=128), nullable=False),
        sa.Column("user_id", sa.String(length=128), nullable=False),
        sa.Column("session_id", sa.String(length=128), nullable=False),
        sa.Column("connection_id", sa.String(length=64), nullable=False),
        sa.Column("dialect", sa.String(length=32), nullable=False),
        sa.Column("operation_type", sa.String(length=32), nullable=False),
        sa.Column("target_table", sa.String(length=255), nullable=True),
        sa.Column("query_text", sa.Text(), nullable=False),
        sa.Column("estimated_rows", sa.Integer(), nullable=True),
        sa.Column("affected_rows", sa.Integer(), nullable=True),
        sa.Column("primary_keys_json", sa.JSON(), nullable=True),
        sa.Column("backup_rows_json", sa.JSON(), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("decided_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_pending_write_actions_tenant_id", "pending_write_actions", ["tenant_id"], unique=False)
    op.create_index("ix_pending_write_actions_session_id", "pending_write_actions", ["session_id"], unique=False)
    op.create_index("ix_pending_write_actions_status", "pending_write_actions", ["status"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_pending_write_actions_status", table_name="pending_write_actions")
    op.drop_index("ix_pending_write_actions_session_id", table_name="pending_write_actions")
    op.drop_index("ix_pending_write_actions_tenant_id", table_name="pending_write_actions")
    op.drop_table("pending_write_actions")
