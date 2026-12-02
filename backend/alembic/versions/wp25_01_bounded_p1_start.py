"""bounded P1 start

Revision ID: wp25_01
Revises: wp23_01
Create Date: 2026-12-02 12:54:08.654077

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "wp25_01"
down_revision: str | Sequence[str] | None = "wp23_01"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Apply the bounded schema without reclassifying any foundation row."""
    op.execute("LOCK TABLE runtime_sessions IN ACCESS EXCLUSIVE MODE")
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM runtime_sessions) THEN
                RAISE EXCEPTION 'WP25 upgrade requires empty RuntimeSession foundation';
            END IF;
        END
        $$;
    """)
    op.create_table(
        "providers",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("key", sa.String(length=128), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.CheckConstraint("kind = 'synthetic_no_call'", name=op.f("ck_providers_no_call")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_providers")),
        sa.UniqueConstraint("key", name=op.f("uq_providers_key")),
    )
    op.create_table(
        "models",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("provider_id", sa.Uuid(), nullable=False),
        sa.Column("key", sa.String(length=128), nullable=False),
        sa.Column("release", sa.String(length=128), nullable=False),
        sa.ForeignKeyConstraint(
            ["provider_id"], ["providers.id"], name=op.f("fk_models_provider_id_providers")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_models")),
    )
    op.create_table(
        "context_packages",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.UUID(), nullable=False),
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("format_version", sa.String(length=32), nullable=False),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_context_packages_workspace_id_workspaces"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_context_packages")),
    )
    op.create_index(
        op.f("ix_context_packages_workspace_id"), "context_packages", ["workspace_id"], unique=False
    )
    op.create_table(
        "workspace_provider_configurations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.UUID(), nullable=False),
        sa.Column("provider_id", sa.Uuid(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("credentials_reference", sa.String(length=128), nullable=True),
        sa.CheckConstraint(
            "credentials_reference IS NULL",
            name=op.f("ck_workspace_provider_configurations_no_credentials"),
        ),
        sa.ForeignKeyConstraint(
            ["provider_id"],
            ["providers.id"],
            name=op.f("fk_workspace_provider_configurations_provider_id_providers"),
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_workspace_provider_configurations_workspace_id_workspaces"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_workspace_provider_configurations")),
    )
    op.create_index(
        op.f("ix_workspace_provider_configurations_workspace_id"),
        "workspace_provider_configurations",
        ["workspace_id"],
        unique=False,
    )
    op.create_table(
        "agent_configurations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.UUID(), nullable=False),
        sa.Column("agent_definition_id", sa.UUID(), nullable=False),
        sa.Column("model_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["agent_definition_id"],
            ["agent_definitions.id"],
            name=op.f("fk_agent_configurations_agent_definition_id_agent_definitions"),
        ),
        sa.ForeignKeyConstraint(
            ["model_id"], ["models.id"], name=op.f("fk_agent_configurations_model_id_models")
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_agent_configurations_workspace_id_workspaces"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agent_configurations")),
    )
    op.create_index(
        op.f("ix_agent_configurations_workspace_id"),
        "agent_configurations",
        ["workspace_id"],
        unique=False,
    )
    op.create_table(
        "runtime_start_idempotency",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.UUID(), nullable=False),
        sa.Column("requester_id", sa.Uuid(), nullable=False),
        sa.Column("membership_id", sa.Uuid(), nullable=False),
        sa.Column("authority_basis", sa.String(length=40), nullable=False),
        sa.Column("request_key", sa.String(length=256), nullable=False),
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("operation", sa.String(length=40), nullable=False),
        sa.Column("effect_version", sa.String(length=40), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("material_evidence", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("session_id", sa.UUID(), nullable=False),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["runtime_sessions.id"],
            name=op.f("fk_runtime_start_idempotency_session_id_runtime_sessions"),
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_runtime_start_idempotency_workspace_id_workspaces"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_runtime_start_idempotency")),
        sa.UniqueConstraint("session_id", name=op.f("uq_runtime_start_idempotency_session_id")),
        sa.UniqueConstraint(
            "workspace_id",
            "requester_id",
            "request_key",
            name="uq_runtime_start_idempotency_scope_key",
        ),
    )
    op.create_index(
        op.f("ix_runtime_start_idempotency_workspace_id"),
        "runtime_start_idempotency",
        ["workspace_id"],
        unique=False,
    )
    op.create_table(
        "runtime_start_transitions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.UUID(), nullable=False),
        sa.Column("session_id", sa.UUID(), nullable=False),
        sa.Column("package_id", sa.Uuid(), nullable=False),
        sa.Column("from_phase", sa.String(length=16), nullable=True),
        sa.Column("to_phase", sa.String(length=16), nullable=False),
        sa.Column("disposition", sa.String(length=16), nullable=True),
        sa.Column("reason", sa.String(length=40), nullable=False),
        sa.Column("request_id", sa.String(length=128), nullable=False),
        sa.Column("authority_basis", sa.String(length=40), nullable=False),
        sa.Column("requester_id", sa.Uuid(), nullable=False),
        sa.Column("effective_actor_id", sa.Uuid(), nullable=False),
        sa.Column("state_version", sa.Integer(), nullable=False),
        sa.Column("e1_pin", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.ForeignKeyConstraint(
            ["package_id"],
            ["context_packages.id"],
            name=op.f("fk_runtime_start_transitions_package_id_context_packages"),
        ),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["runtime_sessions.id"],
            name=op.f("fk_runtime_start_transitions_session_id_runtime_sessions"),
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_runtime_start_transitions_workspace_id_workspaces"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_runtime_start_transitions")),
        sa.UniqueConstraint("package_id", name=op.f("uq_runtime_start_transitions_package_id")),
        sa.UniqueConstraint("session_id", name=op.f("uq_runtime_start_transitions_session_id")),
    )
    op.create_index(
        op.f("ix_runtime_start_transitions_workspace_id"),
        "runtime_start_transitions",
        ["workspace_id"],
        unique=False,
    )
    op.add_column(
        "audit_records", sa.Column("subject_context_package_id", sa.UUID(), nullable=True)
    )
    set_audit_check((*OLD_SUBJECTS, "context_package"))
    op.add_column("runtime_sessions", sa.Column("phase", sa.String(length=16), nullable=True))
    op.add_column("runtime_sessions", sa.Column("state_version", sa.Integer(), nullable=True))
    op.create_index(
        "uq_runtime_sessions_running_task",
        "runtime_sessions",
        ["task_id"],
        unique=True,
        postgresql_where=sa.text("phase = 'running'"),
    )
    op.create_check_constraint(
        op.f("ck_runtime_sessions_valid_lifecycle"),
        "runtime_sessions",
        "(phase IS NULL AND state_version IS NULL) OR "
        "(phase IS NOT NULL AND phase IN ('running', 'concluded') "
        "AND state_version IS NOT NULL AND state_version > 0)",
    )
    op.create_check_constraint(
        op.f("ck_runtime_sessions_running_task"),
        "runtime_sessions",
        "phase <> 'running' OR task_id IS NOT NULL",
    )


OLD_SUBJECTS = (
    "workspace",
    "enterprise_object",
    "user",
    "workspace_membership",
    "task",
    "agent_definition",
    "runtime_session",
)

NEW_TABLES = (
    "context_packages",
    "runtime_start_transitions",
    "runtime_start_idempotency",
    "providers",
    "models",
    "workspace_provider_configurations",
    "agent_configurations",
)


def set_audit_check(subjects: tuple[str, ...]) -> None:
    name = op.f("ck_audit_records_exactly_one_subject_reference")
    op.drop_constraint(name, "audit_records", type_="check")
    terms = " + ".join(f"CAST(subject_{kind}_id IS NOT NULL AS INTEGER)" for kind in subjects)
    op.create_check_constraint(name, "audit_records", f"({terms}) = 1")


def downgrade() -> None:
    """Refuse before DDL if any evidence or new lifecycle state would be lost."""
    op.execute(
        "LOCK TABLE "
        + ", ".join(("audit_records", "runtime_sessions", *NEW_TABLES))
        + " IN ACCESS EXCLUSIVE MODE"
    )
    occupied = " OR ".join(f"EXISTS (SELECT 1 FROM {table})" for table in NEW_TABLES)
    op.execute(f"""
        DO $$
        BEGIN
            IF {occupied}
                OR EXISTS (SELECT 1 FROM runtime_sessions WHERE phase IS NOT NULL)
                OR EXISTS (
                    SELECT 1 FROM audit_records
                    WHERE subject_context_package_id IS NOT NULL
                        OR action IN ('context_package.created', 'runtime_session.started')
                )
            THEN
                RAISE EXCEPTION 'WP25 downgrade would discard slice state';
            END IF;
        END
        $$;
    """)
    set_audit_check(OLD_SUBJECTS)
    op.drop_column("audit_records", "subject_context_package_id")
    op.drop_index("uq_runtime_sessions_running_task", table_name="runtime_sessions")
    op.drop_constraint(op.f("ck_runtime_sessions_running_task"), "runtime_sessions", type_="check")
    op.drop_constraint(
        op.f("ck_runtime_sessions_valid_lifecycle"), "runtime_sessions", type_="check"
    )
    op.drop_column("runtime_sessions", "state_version")
    op.drop_column("runtime_sessions", "phase")
    for table in (
        "runtime_start_idempotency",
        "runtime_start_transitions",
        "context_packages",
        "agent_configurations",
        "workspace_provider_configurations",
        "models",
        "providers",
    ):
        op.drop_table(table)
