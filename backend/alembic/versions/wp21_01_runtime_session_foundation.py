"""WP21 A-16: RuntimeSession schema foundation."""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "wp21_01"
down_revision: str | Sequence[str] | None = "wp18_01"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "runtime_sessions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("task_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("agent_definition_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_runtime_sessions")),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_runtime_sessions_workspace_id_workspaces"),
        ),
        sa.ForeignKeyConstraint(
            ["task_id"], ["tasks.id"], name=op.f("fk_runtime_sessions_task_id_tasks")
        ),
        sa.ForeignKeyConstraint(
            ["agent_definition_id"],
            ["agent_definitions.id"],
            name=op.f("fk_runtime_sessions_agent_definition_id_agent_definitions"),
        ),
    )
    op.create_index("ix_runtime_sessions_workspace_id", "runtime_sessions", ["workspace_id"])


def downgrade() -> None:
    # Serialize the emptiness check and drop in Alembic's PostgreSQL transaction.
    op.execute("LOCK TABLE runtime_sessions IN ACCESS EXCLUSIVE MODE")
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM runtime_sessions) THEN
                RAISE EXCEPTION 'WP21 downgrade requires an empty RuntimeSession table';
            END IF;
        END
        $$;
    """)
    op.drop_table("runtime_sessions")
