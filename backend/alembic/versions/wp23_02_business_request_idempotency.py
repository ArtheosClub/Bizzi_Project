"""Add the durable V2 intake request-key fact."""

import sqlalchemy as sa

from alembic import op

revision = "wp23_02"
down_revision = "wp31_01"
branch_labels = None
depends_on = None

_TABLE = "business_request_idempotency"


def upgrade() -> None:
    op.create_table(
        _TABLE,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("requester_id", sa.Uuid(), nullable=False),
        sa.Column("membership_id", sa.Uuid(), nullable=False),
        sa.Column("request_key", sa.String(128, collation="C"), nullable=False),
        sa.Column("material_sha256", sa.CHAR(64), nullable=False),
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("enterprise_object_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_business_request_idempotency")),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_business_request_idempotency_workspace_id_workspaces"),
            onupdate="RESTRICT",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["task_id"],
            ["tasks.id"],
            name=op.f("fk_business_request_idempotency_task_id_tasks"),
            onupdate="RESTRICT",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["enterprise_object_id"],
            ["enterprise_objects.id"],
            name=op.f("fk_business_request_idempotency_eo_id_enterprise_objects"),
            onupdate="RESTRICT",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "workspace_id",
            "requester_id",
            "request_key",
            name="uq_business_request_idempotency_scope_key",
        ),
        sa.UniqueConstraint("task_id", name=op.f("uq_business_request_idempotency_task_id")),
        sa.UniqueConstraint(
            "enterprise_object_id",
            name=op.f("uq_business_request_idempotency_enterprise_object_id"),
        ),
        sa.CheckConstraint(
            "request_key COLLATE \"C\" ~ '^[!-~]{1,128}$'",
            name=op.f("ck_business_request_idempotency_request_key"),
        ),
        sa.CheckConstraint(
            "material_sha256 COLLATE \"C\" ~ '^[0-9a-f]{64}$'",
            name=op.f("ck_business_request_idempotency_material_sha256"),
        ),
    )


def downgrade() -> None:
    if op.get_context().as_sql:
        raise RuntimeError("wp23_02 downgrade requires an online transaction")
    bind = op.get_bind()
    if not bind.in_transaction() or bind.scalar(
        sa.text("SHOW transaction_isolation")
    ) != "read committed":
        raise RuntimeError("wp23_02 downgrade requires READ COMMITTED")
    op.execute("SET LOCAL lock_timeout = '2s'")
    op.execute(f"LOCK TABLE {_TABLE} IN ACCESS EXCLUSIVE MODE")
    if bind.scalar(sa.text(f"SELECT EXISTS (SELECT 1 FROM {_TABLE})")):
        raise RuntimeError("wp23_02 downgrade would discard request-key facts")
    op.drop_table(_TABLE)
